"""Independent B6 arithmetic audit after the primary canonical evidence checks.

Use absolute wall intercepts and endpoint difference inequalities. This
checker imports no observer, acquisition, estimator or reporting module.
"""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import json
import logging
from math import ceil, floor
from pathlib import Path
import sys

from verification.verify_cost import (
    MS,
    NS,
    FS,
    check,
    digest,
    ratio,
    intervals,
    _rank,
    _validate_calls,
)


def _canonical(value: object) -> bytes:
    # JSON distinguishes 0, 0.0 and false. Python's equality does not.
    return (
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def _best(row: dict) -> list[int]:
    return min(row["reads"][:7], key=lambda p: p[1] - p[0])


def _mid(row: dict) -> F:
    return F(sum(_best(row)[:2]), 2)


def _usable(q: dict) -> bool:
    return ratio(q) is not None and 0 <= q["available"] - q["begin"] <= 5 * MS


def _rate(q: dict) -> F:
    f = ratio(q)
    if f is None:
        raise AssertionError("missing rate")
    return f


def _band(row: dict, size: int) -> tuple[F, F]:
    """At QPC zero. Do not project to a wall read midpoint."""
    f = _rate(row)
    data = row["reads"][:size]
    return max(w - y * f for _, y, w in data), min(w - x * f for x, _, w in data)


def _epochs(rows: list[dict]) -> list[int]:
    """Rebuild v1 breaks on the seven estimation reads without stored points."""
    old = None
    states = []
    epoch = 0
    for row in rows:
        x, y, w = _best(row)
        if (
            ratio(row) is None
            or y - x > 250000
            or row["available"] - x >= NS
            or row["power"] != "ac"
        ):
            states.append(0)
            old = None
            continue
        if old is not None:
            a, _, v = _best(old)
            dq = _mid(row) - _mid(old)
            awake = row["unbiased"] - old["unbiased"]
            if (
                x <= a
                or row["available"] <= old["available"]
                or old["available"] >= row["reads"][0][0]
                or awake < 0
                or abs(dq - awake) > 100 * MS
                or y - a > NS
                or row["slot"] != old["slot"] + 1
                or w <= v
                or abs(w - v - dq * _rate(old)) > 5 * MS + _rate(old) * (y - x) / 2
            ):
                old = None
        if old is None:
            epoch += 1
        states.append(epoch)
        old = row
    return states


class Recording:
    """Raw call order with an independent reconstruction of wall epochs and waits."""

    def __init__(self, path: Path, receipt: dict):
        folder = path / "local"
        done = (folder / "complete.json").read_bytes()
        native = (folder / "observations.jsonl").read_bytes()
        timing = (path / "timing.json").read_bytes()
        check(
            digest(done) == receipt["native_sha256"]
            and digest(timing) == receipt["timing_sha256"]
            and digest(native) == json.loads(done)["observations_sha256"]
            and digest((folder / "plan.json").read_bytes())
            == json.loads(done)["plan_sha256"],
            "native binding",
        )
        self.rows = [json.loads(line)["observation"] for line in native.splitlines()]
        self.states = _epochs(self.rows)
        self.index = {row["slot"]: i for i, row in enumerate(self.rows)}
        data = json.loads(timing)
        events: list[dict] = []
        posts: list[int] = []
        for q in data["queries"]:
            events.append(q)
            if q["guard"] is not None:
                row = self.rows[len(posts)]
                check(
                    q["guard"] == row["slot"] and len(row["reads"]) == 8,
                    "wrong guard or read count",
                )
                posts.append(len(events))
                events.append(row)
        check(len(posts) == len(self.rows), "missing guard")
        steps = intervals(events, "adaptive")
        _validate_calls(events, steps, data["waits"], "adaptive")
        self.events = events
        self.posts = posts
        self.waits = len(data["waits"])
        self.late = [
            q["available"] - p["available"] > step + 15 * MS
            for p, q, step in zip(events, events[1:], steps)
        ]

    def screen(self, i: int, j: int) -> str:
        if 0 in self.states[i : j + 1] or self.states[i] != self.states[j]:
            return "discontinuity"
        if (
            j == i + 4
            and not 950 * MS <= _mid(self.rows[j]) - _mid(self.rows[i]) <= 1050 * MS
        ):
            return "horizon"
        a, b = self.posts[i] - 1, self.posts[j]
        if any(not _usable(x) for x in self.events[a : b + 1]):
            return "invalid_query"
        if any(
            ratio(self.events[k - 1]) != ratio(self.events[k])
            for k in self.posts[i : j + 1]
        ):
            return "guard_disagreement"
        if any(self.late[a:b]):
            return "late_return"
        return ""

    def switches(self, i: int, j: int) -> tuple[F, F, F, bool]:
        """Total intercept change with point, earliest and latest return constraints."""
        adjustment = low = high = F(0)
        exceeded = False
        a, b = self.posts[i], self.posts[j]
        for prev, cur in zip(
            self.events[a : b - 1], self.events[a + 1 : b], strict=True
        ):
            coeff = _rate(prev) - _rate(cur)
            if coeff:
                x = coeff * prev["begin"]
                y = coeff * cur["available"]
                adjustment += y
                low += min(x, y)
                high += max(x, y)
                exceeded |= abs(coeff) > F(1, 10000)
        return adjustment, low, high, exceeded

    def values(self, i: int, j: int) -> dict:
        a, b = self.rows[i], self.rows[j]
        fx, fy = _rate(a), _rate(b)
        s = _best(a)[2] - fx * _mid(a)
        u = _best(b)[2] - fy * _mid(b)
        lower, h = _band(a, 7)
        m, n = _band(b, 7)
        if max(lower - h, m - n) > 200:
            return dict(reason="placement")
        x, y, w = b["reads"][-1]
        if y - x > 250000:
            return dict(reason="witness_stall")
        change = self.switches(i, j)[0]
        left = s + change
        right = (lower + h) / 2 + change
        observed = w - F(x + y, 2) * fy
        v = (m + n) / 2
        values = [
            u - left,
            u - right,
            v - left,
            v - right,
            observed - left,
            observed - right,
        ]
        keys = ("SS", "IS", "SI", "II", "S8", "I8")
        error = {
            key: round(value * FS) for key, value in zip(keys, values, strict=True)
        }
        low, high = w - 100 - fy * y, w + 100 - fy * x
        diffs = [abs(o - left) - abs(o - right) for o in (low, high)]
        resolved = "unresolved"
        if left == right:
            resolved = "equal"
        elif min(diffs) > 0:
            resolved = "win"
        elif max(diffs) < 0:
            resolved = "loss"
        spans = {
            k: [floor((low - p) * FS), ceil((high - p) * FS)]
            for k, p in (("S8", left), ("I8", right))
        }
        changed = len(set(map(_rate, self.rows[i : j + 1]))) > 1
        return dict(
            reason="",
            changed=changed,
            error_fs=error,
            interval_fs=spans,
            resolved=resolved,
        )

    def seconds(self) -> list[dict]:
        items = []
        for k in range(120):
            slots = range(4 * k, 4 * k + 5)
            reason = "missing_slot"
            if all(s in self.index for s in slots):
                i = self.index[4 * k]
                reason = self.screen(i, i + 4)
                item = dict(reason=reason) if reason else self.values(i, i + 4)
            else:
                item = dict(reason=reason)
            items.append(dict(second=k, **item))
        return items

    def constraints(self) -> dict:
        # Independently enforce every pairwise lower-minus-upper difference.
        # Prefix extrema reduce the quadratic list of pairs to linear work.
        groups = []
        paths: list[dict] = []
        previous = -2
        prefix_low = prefix_high = maximum = minimum = worst = F(0)
        for i, row in enumerate(self.rows):
            a, b, _ = row["reads"][-1]
            if self.screen(i, i) or b - a > 250000:
                continue
            lower, h = _band(row, 7)
            x, y = _band(row, 8)
            groups.append(
                dict(
                    slot=row["slot"],
                    seven_fs=ceil(max(F(0), lower - h) * FS / 2),
                    eight_fs=ceil(max(F(0), x - y) * FS / 2),
                )
            )
            start = (
                previous != i - 1
                or row["slot"] != self.rows[i - 1]["slot"] + 1
                or bool(self.screen(i - 1, i))
            )
            if not start:
                _, lower, upper, start = self.switches(i - 1, i)
                prefix_low += lower
                prefix_high += upper
            if start:
                prefix_low = prefix_high = worst = F(0)
                minimum = y
                maximum = x
                paths.append(dict(first=row["slot"], count=0))
            maximum = max(maximum, x - prefix_low)
            minimum = min(minimum, y - prefix_high)
            worst = max(worst, x - prefix_high - minimum, maximum + prefix_low - y)
            paths[-1]["count"] += 1
            paths[-1]["minimum_fs"] = ceil(worst * FS / 2)
            previous = i
        return dict(
            groups=groups,
            segments=paths,
            scheduled=481,
            rejected_edges=480 - sum(d["count"] - 1 for d in paths),
        )

    def timing(self) -> dict:
        durations = [r["available"] - r["begin"] for r in self.events]
        witness = [r["reads"][7][1] - r["reads"][7][0] for r in self.rows]
        gaps = []
        changes = []
        for a, b in zip(self.events, self.events[1:]):
            gaps.append(b["available"] - a["available"])
            if _usable(a) and _usable(b):
                changes.append(abs(_rate(a) - _rate(b)) * NS)
        return dict(
            queries=len(durations),
            waits=self.waits,
            visible_changes=sum(x != 0 for x in changes),
            visible_breaches=sum(x > 100000 for x in changes),
            peak_change_ppb=ceil(max(changes)) if changes else None,
            p95_query_ns=_rank(durations),
            peak_query_ns=max(durations),
            p95_gap_ns=_rank(gaps),
            peak_gap_ns=max(gaps, default=None),
            p95_witness_ns=_rank(witness),
            peak_witness_ns=max(witness),
        )


def _stats(rows: list[dict]) -> dict:
    accepted = [s for s in rows if s["reason"] == ""]
    result: dict = dict(
        scheduled=len(rows),
        eligible=len(accepted),
        excluded=dict(Counter(r["reason"] for r in rows if r["reason"])),
        resolved=dict(Counter(r["resolved"] for r in accepted)),
    )
    for key in ("SS", "IS", "SI", "II", "S8", "I8"):
        values = [abs(r["error_fs"][key]) for r in accepted]
        result[key] = dict(
            peak_fs=max(values, default=None),
            median_fs=_rank(values, 50),
            p95_fs=_rank(values),
        )
        if key.endswith("8"):
            low = []
            high = []
            for r in accepted:
                a, b = r["interval_fs"][key]
                low.append(0 if a <= 0 <= b else min(abs(a), abs(b)))
                high.append(max(abs(a), abs(b)))
            result[key]["p95_range_fs"] = [_rank(low), _rank(high)]
    result["effects"] = None
    if accepted:
        a, b, c, d = (result[k]["p95_fs"] for k in ("SS", "IS", "SI", "II"))
        total = a - d
        result["effects"] = dict(
            start_twice_fs=total + c - b,
            target_twice_fs=total + b - c,
            interaction_fs=(a - b) - (c - d),
        )
    return result


def _scores(rows: list[dict]) -> dict:
    return dict(
        overall=_stats(rows),
        transition=_stats([v for v in rows if v.get("changed") is True]),
        stable=_stats([v for v in rows if v.get("changed") is False]),
    )


def _consistency(runs: list[dict]) -> dict:
    cells = [r["consistency"] for r in runs]
    singles = [v for c in cells for v in c["groups"]]
    paths = [v for c in cells for v in c["segments"]]
    result: dict = dict(
        scheduled=1443,
        groups=len(singles),
        segments=len(paths),
        rejected_edges=1440 - sum(v["count"] - 1 for v in paths),
    )
    for k, items, key in (
        ("seven", singles, "seven_fs"),
        ("eight", singles, "eight_fs"),
        ("path", paths, "minimum_fs"),
    ):
        xs = [x[key] for x in items]
        result[k] = dict(
            peak_minimum_fs=max(xs, default=None),
            incompatible={
                str(e): len(xs) - sum(x <= e * FS for x in xs)
                for e in (0, 50, 100, 200)
            },
        )
    return result


def _group(runs: list[dict], group: dict) -> dict:
    values = [v["scores"]["overall"] for v in runs]
    stats = _scores([i for r in runs for i in r["seconds"]])
    improved = sum(
        bool(s["eligible"]) and s["S8"]["p95_fs"] > s["I8"]["p95_fs"] for s in values
    )
    smallest = min(s["eligible"] for s in values)
    check(
        _canonical(group)
        == _canonical(
            dict(
                scores=stats,
                minimum_eligible=smallest,
                improved_runs=improved,
                consistency=_consistency(runs),
            )
        ),
        "group summary",
    )
    enough = smallest >= 114 and all(
        stats[k]["eligible"] >= 30 for k in ("stable", "transition")
    )
    old, new = (stats["overall"][key] for key in ("S8", "I8"))
    present = bool(stats["overall"]["eligible"])
    strong = (
        present
        and bool(old["p95_fs"])
        and F(new["p95_fs"], old["p95_fs"]) <= F(95, 100)
        and improved >= 2
        and old["median_fs"] >= new["median_fs"]
    )
    separate = present and old["p95_range_fs"][0] > new["p95_range_fs"][1]
    return dict(coverage=enough, local_signal=strong, separated=separate)


def audit_run(path: Path, receipt: dict, run: dict) -> None:
    stream = Recording(path, receipt)
    items = stream.seconds()
    check(
        _canonical(items) == _canonical(run["seconds"]),
        "eligibility, placement or witness result",
    )
    check(
        _canonical(stream.constraints()) == _canonical(run["consistency"]),
        "minimum uniform allowance",
    )
    check(_canonical(stream.timing()) == _canonical(run["timing"]), "rate timing")
    check(
        _canonical(_scores(items)) == _canonical(run["scores"]),
        "rank or factorial effect",
    )
    check(
        type(run["epochs"]) is int and max(stream.states) == run["epochs"],
        "analysis epochs",
    )
    a, b = receipt["start"], receipt["stop"]
    check(
        _canonical([run["cpu_ns"], run["cycles"]])
        == _canonical([b[1] - a[1], b[2] - a[2]]),
        "accounting",
    )
    w = receipt["worker"]
    check(
        run["worker_cpu_ns"] == (w["cpu_ns"] if w else None)
        and run["worker_elapsed_ns"] == (w["end_ns"] - w["start_ns"] if w else None),
        "worker measures",
    )


def verify(folder: Path, report: dict) -> dict:
    check(
        set(report)
        == {
            "schema",
            "plan_sha256",
            "trial_sha256",
            "analysis_sha256",
            "runs",
            "groups",
            "decision",
            "default_changed",
            "campaign_pass",
            "external_reference",
            "utc_accuracy_ns",
        }
        and set(report["groups"]) == {"idle", "loaded"},
        "report layout",
    )
    design = (folder / "trial.json").read_bytes()
    meta = json.loads(design)
    seal = (folder / "complete.json").read_bytes()
    final = json.loads(seal)
    pkg = Path(__file__).resolve().parents[1]
    spec = pkg / "docs" / "EXPERIMENT-B6.md"
    check(
        final["trial_sha256"] == digest(design)
        and digest(seal) == report["trial_sha256"]
        and digest(spec.read_bytes()) == meta["plan_sha256"] == report["plan_sha256"],
        "trial binding",
    )
    names = (
        "placement.py",
        "placement_evidence.py",
        "placement_report.py",
        "budget_evidence.py",
        "native.py",
        "cost_evidence.py",
        "transition_evidence.py",
        "transitions.py",
    )
    check(
        report["analysis_sha256"]
        == {k: digest((pkg / "clock_observer" / k).read_bytes()) for k in names},
        "analysis source",
    )
    check(
        meta["schema"] == final["schema"] == "wht/placement-trial-v1"
        and report["schema"] == "wht/placement-report-v1"
        and meta["seconds"] == 120
        and meta["reads"] == 8
        and meta["period_ms"] == 250
        and meta["warm_s"] == 5
        and len(report["runs"]) == len(meta["runs"]) == len(final["receipts"]) == 6,
        "trial version or cardinality",
    )
    check(
        report["utc_accuracy_ns"] is None
        and report["campaign_pass"] is False
        and report["external_reference"] == "unavailable"
        and report["default_changed"] is False,
        "claims",
    )
    previous = -1
    for i, run in enumerate(report["runs"], 1):
        check(
            type(run["index"]) is int
            and set(run)
            == {
                "label",
                "index",
                "mode",
                "seconds",
                "scores",
                "timing",
                "epochs",
                "consistency",
                "worker_cpu_ns",
                "worker_elapsed_ns",
                "cycles",
                "cpu_ns",
            },
            "recording layout",
        )
        label = "idle" if i in (1, 4, 5) else "loaded"
        path = folder / f"run-{i:02}"
        raw = (path / "receipt.json").read_bytes()
        receipt = json.loads(raw)
        check(digest(raw) == final["receipts"][i - 1], "receipt digest")
        expected = dict(label=label, index=i, mode="adaptive")
        check(
            expected
            == meta["runs"][i - 1]
            == {k: run[k] for k in expected}
            == {k: receipt[k] for k in expected},
            "order",
        )
        worker = receipt["worker"]
        begin, end = receipt["begin_ns"], receipt["saved"][3]
        check(
            (worker is None) == (label == "idle")
            and receipt["start"][0] >= begin + 5 * NS,
            "workload",
        )
        if worker:
            check(
                worker["start_ns"] <= begin < end <= worker["end_ns"]
                and worker["reason"] == "finished"
                and worker["cpu_ns"] > 0
                and worker["batches"] > 0
                and worker["end_ns"] - worker["start_ns"] <= 135 * NS,
                "worker lifetime",
            )
            begin, end = worker["start_ns"], worker["end_ns"]
        check(begin > previous, "overlap")
        previous = end
        audit_run(path, receipt, run)
    groups = report["groups"]
    facts = {
        w: _group([r for r in report["runs"] if r["label"] == w], groups[w])
        for w in ("idle", "loaded")
    }
    enough = all(v["coverage"] for v in facts.values())
    decision = dict(
        by_workload=facts,
        sufficient=enough,
        further_evaluation=enough and all(v["local_signal"] for v in facts.values()),
    )
    check(_canonical(decision) == _canonical(report["decision"]), "decision")
    n = sum(g["scores"]["overall"]["eligible"] for g in groups.values())
    return dict(
        trial_sha256=digest(seal),
        decision=decision,
        eligible=n,
        errors_checked=6 * n,
        scheduled=720,
        waits=sum(s["timing"]["waits"] for s in report["runs"]),
        rate_calls=sum(s["timing"]["queries"] for s in report["runs"]),
        segments=sum(g["consistency"]["segments"] for g in groups.values()),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        with args.report.open("rb") as stream:
            raw = stream.read(4000001)
        report = json.loads(raw)
        if len(raw) > 4000000 or _canonical(report) != raw:
            raise ValueError("noncanonical or oversized report")
        result = verify(args.trial, report)
        sys.stdout.write(json.dumps(result, sort_keys=True) + "\n")
        return 0 if result["decision"]["sufficient"] else 3
    except AssertionError as exc:
        logging.error("B6 mismatch (%s).", exc)
        return 1
    except (
        ValueError,
        OSError,
        TypeError,
        AttributeError,
        IndexError,
        ArithmeticError,
        KeyError,
        RecursionError,
    ) as exc:
        logging.error("Invalid B6 inputs (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
