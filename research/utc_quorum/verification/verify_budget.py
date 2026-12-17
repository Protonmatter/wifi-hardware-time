"""Independent B5 arithmetic check. No production scheduler, estimator or collector imports.

Use after the primary evidence loader has verified identities, power, native
epoch boundaries and worker receipts. Rebuild intervals in absolute coordinates.
"""

from __future__ import annotations

import argparse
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
    _validate_calls,
    _cost,
    _stats,
    _extremes,
    _rank,
)

POLICIES = ("adaptive", "budget", "ms5")


def band(row: dict, e: int, one: bool = False) -> tuple[F, F] | None:
    rate = ratio(row)
    if rate is None:
        return None
    reads = row["reads"]
    a, b, _ = min(reads, key=lambda s: s[1] - s[0])
    if one:
        reads = [min(reads, key=lambda s: s[1] - s[0])]
    lo = max(w - e - rate * h for _, h, w in reads)
    hi = min(w + e - rate * start for start, _, w in reads)
    m = rate * F(a + b, 2)
    return None if hi < lo else (lo + m, hi + m)


def shadow(
    events: list[dict], points: dict, limit: int, ppm: int
) -> tuple[dict, list[int]]:
    """Sum individual change penalties from a fresh intercept on each group."""
    values = [
        ratio(q) if q["available"] - q["begin"] <= 5 * MS else None for q in events
    ]
    phase = intervals(
        [
            q if value is not None else dict(q, error=1)
            for q, value in zip(events, values)
        ],
        "adaptive",
    )
    first = next(i for i, q in enumerate(events) if "slot" in q)
    duration = events[-1]["available"] - events[first]["available"]
    invalid = over = breaches = clipped = limited = worst = unknown = 0
    origin = None
    charges: list[int] = []
    steps = []
    for i, q in enumerate(events):
        now = q["available"]
        if "slot" in q:
            s = q["slot"]
            geometry = band(q, 100)
            if (
                points[s]["state"] == "invalid"
                or values[i] is None
                or values[i - 1] != values[i]
                or events[i - 1]["guard"] != s
                or geometry is None
            ):
                origin = None
                invalid += 1
            else:
                origin = ceil((geometry[1] - geometry[0]) / 2)
            charges.clear()
        used = None if origin is None else origin + sum(charges)
        remaining = (
            None
            if used is None
            else floor(F((limit - used) * 10**6, ppm)) - (now - q["begin"])
        )
        proposed = 0 if remaining is None else min(phase[i], remaining - MS)
        step = max(5 * MS, proposed)
        steps.append(step)
        if i == len(events) - 1:
            break
        if q.get("guard") is None:
            clipped += int(proposed < 5 * MS)
            limited += int(step < phase[i])
        successor = events[i + 1]
        dt = successor["available"] - now
        a, b = values[i], values[i + 1]
        delta = None if a is None or b is None else abs(a - b)
        breach = delta is not None and delta * 10**6 > ppm
        if i >= first:
            breaches += int(breach)
        if remaining is None or delta is None or breach:
            if i >= first:
                unknown += dt
            origin = None
        else:
            over += min(dt, max(0, dt - remaining))
            age = successor["available"] - q["begin"]
            check(used is not None, "missing anchor")
            if used is not None:
                worst = max(worst, used + ceil(F(age * ppm, 10**6)) - limit)
            if delta:
                charges.append(ceil(delta * age))
        if dt > NS:
            origin = None
    return dict(
        budget_ns=limit,
        rate_ppm=ppm,
        elapsed_ns=duration,
        supported_ns=duration - over - unknown,
        past_deadline_ns=over,
        unavailable_ns=unknown,
        unsupported_ns=over + unknown,
        breaches=breaches,
        invalid_anchors=invalid,
        worst_excess_ns=worst,
        clipped=clipped,
        limited=limited,
    ), steps


def _wall_errors(rows: list[dict], events: list[dict], eps: int) -> dict | None:
    first, last = rows[0], rows[-1]
    slope = ratio(first)
    if slope is None:
        raise AssertionError("no starting rate")
    x = [min(r["reads"], key=lambda v: v[1] - v[0]) for r in (first, last)]
    f = slope
    correction = F(0)
    for q in events:
        if first["available"] < q["available"] <= x[1][0]:
            new = ratio(q)
            if new is None:
                raise AssertionError("invalid slope")
            correction += (new - f) * q["available"]
            f = new
    predicted = f * F(sum(x[1][:2]), 2) - slope * F(sum(x[0][:2]), 2) - correction
    result = {}
    for name in ("single", "intersection"):
        a = band(first, eps, name == "single")
        b = band(last, eps, name == "single")
        if a is None or b is None:
            return None
        lower = (b[0] - a[1] - predicted) * FS
        upper = (b[1] - a[0] - predicted) * FS
        result[name] = dict(
            low_fs=floor(lower), high_fs=ceil(upper), mid_fs=round((lower + upper) / 2)
        )
    return result


def _seconds(
    points: dict, events: list[dict], steps: list[int], items: list[dict]
) -> None:
    locations = {q["slot"]: j for j, q in enumerate(events) if "slot" in q}
    check(len(items) == 60, "wrong second count")
    for k, item in enumerate(items):
        check(item["second"] == k, "changed order")
        grid = range(k * 4, k * 4 + 5)
        if any(s not in locations for s in grid):
            check(item == dict(second=k, reason="missing_slot"), "missing slot")
            continue
        idx = [locations[s] for s in grid]
        rows = [events[j] for j in idx]
        left, right = idx[0] - 1, idx[-1]
        calls = events[left : right + 1]
        reason = ""
        if (
            any(points[s]["state"] == "invalid" for s in grid)
            or len({points[s]["epoch"] for s in grid}) != 1
        ):
            reason = "discontinuity"
        elif (
            not 19 * NS // 10
            <= points[grid[-1]]["q2"] - points[grid[0]]["q2"]
            <= 21 * NS // 10
        ):
            reason = "horizon"
        elif any(
            ratio(q) is None or q["available"] - q["begin"] > 5 * MS for q in calls
        ):
            reason = "invalid_query"
        elif any(ratio(events[j - 1]) != ratio(events[j]) for j in idx):
            reason = "guard_disagreement"
        elif any(
            events[j + 1]["available"] - events[j]["available"] > steps[j] + 15 * MS
            for j in range(left, right)
        ):
            reason = "late_return"
        check(item["reason"] == reason, "eligibility differs")
        if reason:
            check(set(item) == {"reason", "second"}, "declined second has scores")
            continue
        check(item["changed"] == (len(set(map(ratio, rows))) > 1), "transition class")
        _extremes(rows, calls, item)
        for e in (0, 100):
            check(
                item["placement"][str(e)] == _wall_errors(rows, calls, e),
                "read intersection",
            )


def _summaries(items: list[dict], stats: dict) -> None:
    _stats(items, stats["overall"])
    for key, changed in (("transition", True), ("stable", False)):
        _stats([s for s in items if s.get("changed") == changed], stats[key])


def _measure(path: Path, receipt: dict, record: dict) -> dict:
    raw = (path / "local" / "observations.jsonl").read_bytes()
    done = (path / "local" / "complete.json").read_bytes()
    timing = (path / "timing.json").read_bytes()
    check(
        digest(done) == receipt["native_sha256"]
        and digest(raw) == json.loads(done)["observations_sha256"]
        and digest((path / "local" / "plan.json").read_bytes())
        == json.loads(done)["plan_sha256"]
        and digest(timing) == receipt["timing_sha256"],
        "input binding",
    )
    check(record["epochs"] == json.loads(done)["summary"]["epochs"], "epochs")
    data = [json.loads(line) for line in raw.splitlines()]
    rows = [s["observation"] for s in data]
    points = {s["observation"]["slot"]: s["local"] for s in data}
    extra = json.loads(timing)
    waits = extra["waits"]
    # Preserve call order even when adjacent QPC reads have equal ticks.
    events = []
    posts = iter(rows)
    for q in extra["queries"]:
        events.append(q)
        if q["guard"] is not None:
            row = next(posts, None)
            check(
                row is not None and row["slot"] == q["guard"], "unexpected wall guard"
            )
            events.append(row)
    check(
        next(posts, None) is None and len(events) == len(rows) + len(extra["queries"]),
        "missing wall guard",
    )
    mode = record["mode"]
    steps = []
    for ppm in (50, 100):
        for limit in (1000, 5000, 10000):
            result, spacing = shadow(events, points, limit, ppm)
            check(result == record["shadow"][f"{limit}ns-{ppm}ppm"], "budget ledger")
            if (limit, ppm) == (5000, 100):
                check(result == record["exposure"], "primary scenario")
                steps = spacing if mode == "budget" else intervals(events, mode)
    _validate_calls(events, steps, waits, mode)
    _seconds(points, events, steps, record["seconds"])
    _summaries(record["seconds"], record["scores"])
    a, b, c = (receipt[k] for k in ("start", "stop", "saved"))
    reads = [min(r["reads"], key=lambda v: v[1] - v[0]) for r in rows]
    start = json.loads(done)["start_ns"]
    return dict(
        elapsed_twice_ns=(b[0] - a[0]) + (b[3] - a[3]),
        cpu_ns=b[1] - a[1],
        cycles=b[2] - a[2],
        flush_cpu_ns=c[1] - b[1],
        flush_cycles=c[2] - b[2],
        observations=len(rows),
        missed=241 - len(rows),
        extra=len(extra["queries"]),
        waits=len(waits),
        bytes_written=len(timing) + len(raw),
        sidecar_bytes=len(timing),
        read_ns=[y - x for x, y, _ in reads],
        delay_ns=[r["available"] - v[0] for r, v in zip(rows, reads)],
        late_ns=[r["reads"][0][0] - start - r["slot"] * NS // 4 for r in rows],
        overshoot_ns=[max(0, t[2] - t[1]) for t in waits],
        gap_ns=[v["available"] - u["available"] for u, v in zip(events, events[1:])],
    )


def _pool(records: list[dict], costs: list[dict], group: dict) -> None:
    items = [v for arm in records for v in arm["seconds"]]
    _summaries(items, group["scores"])
    _cost(costs, group["cost"])
    for e in ("0", "100"):
        placements = [i["placement"][e] for i in items if not i["reason"]]
        pairs = [s for s in placements if s is not None]
        stats: dict = dict(
            eligible=len(placements),
            matched=len(pairs),
            unavailable=placements.count(None),
        )
        for key in ("intersection", "single"):
            spans = [s[key]["high_fs"] - s[key]["low_fs"] for s in pairs]
            values = [abs(s[key]["mid_fs"]) for s in pairs]
            stats[key] = dict(
                median_width_fs=_rank(spans, 50),
                p95_width_fs=_rank(spans),
                p95_abs_fs=_rank(values),
                peak_abs_fs=max(values, default=None),
                excludes_zero=sum(
                    not s[key]["low_fs"] <= 0 <= s[key]["high_fs"] for s in pairs
                ),
            )
        check(stats == group["placement"][e], "placement summary")
    for key in records[0]["shadow"]:
        parts = [r["shadow"][key] for r in records]
        totals = {
            k: (max if k == "worst_excess_ns" else sum)(v[k] for v in parts)
            for k in parts[0]
            if k not in ("budget_ns", "rate_ppm")
        }
        check(group["shadow"][key] == totals, "pooled exposure")
    check(group["exposure"] == group["shadow"]["5000ns-100ppm"], "primary exposure")
    stats_by_arm = [r["scores"]["overall"] for r in records]
    n = min(s["eligible"] for s in stats_by_arm)
    improvements = sum(
        s["eligible"] > 0 and s["sparse"]["p95_fs"] > s["selected"]["p95_fs"]
        for s in stats_by_arm
    )
    valid = n >= 57 and group["scores"]["transition"]["eligible"] >= 20
    check(
        group["minimum_eligible"] == n
        and group["lower_p95_runs"] == improvements
        and group["covered"] == valid,
        "coverage or improvement count",
    )


def _decision(groups: dict) -> dict:
    labels = ("idle", "loaded")
    has_cost = all(
        groups[w]["ms5"]["cost"][k] > 0 for w in labels for k in ("cycles", "waits")
    )
    covered = all(groups[w][p]["covered"] for w in labels for p in POLICIES)
    result = {}
    for label in labels:
        adaptive, budget, fixed = (groups[label][p] for p in POLICIES)
        x, y = budget["exposure"], adaptive["exposure"]
        over = x["unsupported_ns"]
        ok = (
            x["breaches"] == 0
            and 100 * over <= x["elapsed_ns"]
            and 2 * over * y["elapsed_ns"] <= y["unsupported_ns"] * x["elapsed_ns"]
        )
        all_s = budget["scores"]["overall"]
        tr = budget["scores"]["transition"]
        better = (
            budget["covered"]
            and budget["lower_p95_runs"] > 1
            and all_s["sparse"]["p95_fs"] >= all_s["selected"]["p95_fs"]
            and tr["sparse"]["p95_fs"] > tr["selected"]["p95_fs"]
        )
        a, b = budget["cost"], fixed["cost"]
        cheap = has_cost and a["missed"] <= adaptive["cost"]["missed"]
        for key in ("cycles", "waits"):
            cheap &= (
                5 * a[key] * b["elapsed_twice_ns"] <= 3 * b[key] * a["elapsed_twice_ns"]
            )
        result[label] = dict(exposure_ok=ok, accuracy_ok=better, cost_ok=cheap)
    return dict(
        coverage_ok=covered,
        reference_cost_available=has_cost,
        sufficient=covered and has_cost,
        by_workload=result,
        follow_up=covered
        and has_cost
        and all(all(d.values()) for d in result.values()),
    )


def verify(folder: Path, report: dict) -> dict:
    plan = (folder / "trial.json").read_bytes()
    header = json.loads(plan)
    seal = (folder / "complete.json").read_bytes()
    done = json.loads(seal)
    spec = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B5.md"
    pkg = spec.parents[1] / "clock_observer"
    names = (
        "budget_report.py",
        "budget_evidence.py",
        "cost.py",
        "cost_evidence.py",
        "native.py",
        "transition_evidence.py",
        "transitions.py",
    )
    check(
        report["analysis_sha256"]
        == {name: digest((pkg / name).read_bytes()) for name in names},
        "analysis source",
    )
    check(
        [
            header[k]
            for k in (
                "seconds",
                "period_ms",
                "reads",
                "warm_s",
                "limit_ns",
                "rate_ppm",
                "allowance_ns",
                "reserve_ns",
            )
        ]
        == [60, 250, 7, 5, 5000, 100, 100, MS],
        "trial constants",
    )
    check(
        digest(plan) == done["trial_sha256"]
        and digest(seal) == report["trial_sha256"]
        and digest(spec.read_bytes()) == report["plan_sha256"] == header["plan_sha256"],
        "series hash",
    )
    check(
        done["schema"] == header["schema"] == "wht/budget-trial-v1"
        and report["schema"] == "wht/budget-report-v1"
        and len(done["receipts"]) == len(report["runs"]) == len(header["runs"]) == 18,
        "wrong trial",
    )
    check(
        report["utc_accuracy_ns"] is None
        and report["campaign_pass"] is False
        and report["default_changed"] is False
        and report["external_reference"] == "unavailable",
        "claims",
    )
    costs = []
    seconds = events = waits = 0
    prev = -1
    for i, arm in enumerate(report["runs"]):
        block, pos = divmod(i, 3)
        mode = POLICIES[(block // 2 + (2 - pos if block % 2 else pos)) % 3]
        label = "loaded" if block % 2 else "idle"
        expected = dict(
            mode=mode, label=label, position=pos + 1, block=block + 1, index=i + 1
        )
        check(
            header["runs"][i] == expected == {k: arm[k] for k in expected}, "sequence"
        )
        path = folder / f"run-{i+1:02}"
        raw = (path / "receipt.json").read_bytes()
        receipt = json.loads(raw)
        check(
            digest(raw) == done["receipts"][i]
            and receipt["mode"] == mode
            and receipt["index"] == i + 1,
            "receipt",
        )
        worker = receipt["worker"]
        begin, end = receipt["begin_ns"], receipt["saved"][3]
        check((worker is None) == (label == "idle"), "worker evidence")
        if worker:
            check(
                worker["start_ns"] <= begin < end <= worker["end_ns"]
                and worker["reason"] == "finished"
                and worker["cpu_ns"] > 0
                and worker["batches"] > 0,
                "worker coverage",
            )
            begin, end = worker["start_ns"], worker["end_ns"]
        check(
            arm["worker_cpu_ns"] == (worker["cpu_ns"] if worker else None)
            and arm["worker_elapsed_ns"] == (end - begin if worker else None)
            and begin > prev,
            "lifetime",
        )
        prev = end
        metrics = _measure(path, receipt, arm)
        _cost([metrics], arm["cost"])
        costs.append(metrics)
        seconds += sum(not t["reason"] for t in arm["seconds"])
        events += metrics["observations"] + metrics["extra"]
        waits += metrics["waits"]
    for label in ("idle", "loaded"):
        for mode in POLICIES:
            indexes = [
                i
                for i, t in enumerate(report["runs"])
                if t["mode"] == mode and t["label"] == label
            ]
            _pool(
                [report["runs"][i] for i in indexes],
                [costs[i] for i in indexes],
                report["groups"][label][mode],
            )
    verdict = _decision(report["groups"])
    check(verdict == report["decision"], "decision")
    return dict(
        verified_seconds=seconds,
        endpoint_corners=4 * seconds,
        events=events,
        waits=waits,
        scenarios=6,
        trial_sha256=digest(seal),
        decision=verdict,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.trial, json.loads(args.report.read_bytes()))
        sys.stdout.write(json.dumps(result, sort_keys=True) + "\n")
        return 0 if result["decision"]["sufficient"] else 3
    except AssertionError as exc:
        logging.error("B5 mismatch (%s)", exc)
        return 1
    except (
        ValueError,
        TypeError,
        OSError,
        AttributeError,
        KeyError,
        IndexError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        logging.error("Invalid B5 inputs (%s)", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
