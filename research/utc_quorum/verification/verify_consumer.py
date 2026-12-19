"""Independent B9 arithmetic and gate check after common evidence admission."""

from __future__ import annotations

import argparse
from collections import Counter
from clock_observer.power import Reading
from clock_observer.consumer_evidence import Run
from fractions import Fraction
import logging
from pathlib import Path
import sys

from clock_observer.capture import encode
from clock_observer.consumer_evidence import Series, load_trial
from clock_observer.consumer_report import ERRORS, report
from clock_observer.placement_evidence import _bytes


def require(ok: bool) -> None:
    if not ok:
        raise ValueError("independent B9 calculation disagrees")


def oracle(raw: list[list[int]], event: int | None) -> list[int]:
    # Reconstruct signed interval ends before computing the center and radius.
    triples = [
        (a * 100, b * 100, 100 * w - 11644473600000000000) for a, b, w in raw[-7:]
    ]
    _, i = min((b - a, k) for k, (a, b, _) in enumerate(triples))
    a, b, w = triples[i]
    result = [i, triples[0][0], a, b, w]
    if event is not None:
        lower = w - (b - event) - 200
        upper = w - (a - event) + 200
        result.extend([a + b, lower + upper, upper - lower])
    return result


def metric(values: list[int]) -> dict:
    rank = sorted(values)
    size = len(rank)
    if size == 0:
        return dict(n=0, median2=None, p95=None, maximum=None)
    mid, rem = divmod(size, 2)
    return dict(
        n=size,
        median2=rank[mid] + rank[mid - 1 + rem],
        p95=rank[-1 - size // 20],
        maximum=max(values),
    )


def eligibility(
    run: Run, samples: list[Reading], sensitivity: Counter
) -> dict[int, str]:
    """Scan the actual enclosing readings, independently of epoch labels."""
    from bisect import bisect_left, bisect_right

    result = {s: "missing_slot" for s in range(4, 480, 5)}
    native = run.trace.arm.native
    for row, point, group in zip(
        native.rows, native.points, run.trace.arm.before, strict=True
    ):
        if row.slot not in result:
            continue
        guard = group[-1]
        sensitivity["observed"] += 1
        sensitivity["width_over_5ms"] += guard.available - guard.begin > 5_000_000
        stale = row.available - guard.available >= 1_000_000_000
        sensitivity["age_ge_1s"] += stale
        left = bisect_right(samples, guard.begin, key=lambda s: s.battery_end) - 1
        right = bisect_left(samples, row.available, key=lambda s: s.begin)
        span = samples[left : right + 1]
        stable = (
            left >= 0
            and right < len(samples)
            and bool(span)
            and span[0].state() is not None
            and span[0].line == 1
            and guard.begin - span[0].battery_end <= 500_000_000
            and span[-1].begin - row.available <= 500_000_000
            and all(
                b.slot - a.slot == 1
                and b.battery_end - a.battery_end <= 500_000_000
                and a.state() == b.state()
                for a, b in zip(span, span[1:])
            )
        )
        if point.state != "tracking":
            result[row.slot] = point.reason or point.state
        elif (
            stale
            or guard.disabled
            or guard.error
            or not guard.adjusted
            or not guard.nominal
        ):
            result[row.slot] = "bad_guard"
        else:
            result[row.slot] = "eligible" if stable else "power_uncovered"
    return result


def check_ticks(raw: list[list], data: dict) -> None:
    triples = [batch[-7:] for batch in raw]
    winners = [oracle(batch, None)[0] for batch in triples]
    require([winners.count(i) for i in range(7)] == data["positions"])
    require(
        len(raw) == data["calls"]
        and 7 * len(raw) == data["reads"]
        and 6 * len(raw) == data["adjacent"]
    )
    require(data.get("equal_qpc", 0) == sum(a == b for t in triples for a, b, _ in t))
    ties = changed = zeros = 0
    for t, i in zip(triples, winners):
        widths = [b - a for a, b, _ in t]
        zeros += widths[i] == 0
        ties += widths.count(min(widths)) > 1
        changed += len({w for (_, _, w), d in zip(t, widths) if d == min(widths)}) > 1
    require(
        (ties, changed, zeros)
        == tuple(
            data.get(k, 0) for k in ("winner_ties", "tie_wall_changes", "zero_winner")
        )
    )
    adjacent = [(t[j - 1], t[j]) for t in triples for j in range(1, 7)]
    same = [(a, b) for a, b in adjacent if a[1] == b[0]]
    identical = [(a, b) for a, b in same if a[:2] == b[:2]]
    require(
        data.get("shared_boundary", 0) == len(same)
        and data.get("identical_brackets", 0) == len(identical)
    )
    require(
        data.get("identical_brackets_different_wall", 0)
        == sum(a[2] != b[2] for a, b in identical)
    )
    for prefix, pairs in (("", adjacent), ("shared_", same)):
        diff = [b[2] - a[2] for a, b in pairs]
        require(
            (diff.count(0), sum(x > 0 for x in diff), sum(x < 0 for x in diff))
            == tuple(data[prefix + "wall_" + k] for k in ("equal", "up", "down"))
        )


def independent_values(t: dict) -> dict:
    i = oracle(t["raw"], None)[0]
    rows = t["raw"][-7:]
    width = (rows[i][1] - rows[i][0]) * 100
    return dict(
        first=(rows[0][1] - rows[0][0]) * 100,
        best=width,
        age=t["ready"] - 100 * rows[i][1],
        radius=200 + width // 2,
        **{
            k: t[key] - t["begin"]
            for k, key in (
                ("dispatch", "dispatched"),
                ("ready", "ready"),
                ("audit", "audit"),
            )
        },
    )


def check_metrics(calls: list[dict], stats: dict) -> None:
    rows = [independent_values(call) for call in calls]
    for k in ("first", "best", "age", "radius", "dispatch", "ready", "audit"):
        require(metric([r[k] for r in rows]) == stats[k])


def check_loops(loops: list[dict], data: dict) -> None:
    durations = [r["end"] - r["begin"] for r in loops]
    require(
        data["elapsed_ns"] == sum(durations)
        and data["batch_ns"] == metric(durations)
        and data["batch_size"] == 32
        and data["items"] == 32 * len(loops)
        and data["consumer_latency_ns"] is None
    )
    check_ticks([r for batch in loops for r in batch["raw"]], data["quantization"])
    for field, index in (("first", 0), ("last", 31)):
        selected = [oracle(row["raw"][index], None) for row in loops]
        require(
            data[field]["age_ns"]
            == metric([row["end"] - s[3] for row, s in zip(loops, selected)])
        )
        require(data[field]["width_ns"] == metric([s[3] - s[2] for s in selected]))
        require(
            data[field]["first_read_ns"]
            == metric(
                [(b - a) * 100 for row in loops for a, b, _ in [row["raw"][index][-7]]]
            )
        )


def check_difference(diffs: list[int], reported: dict) -> None:
    require(
        reported["wins"] == sum(d < 0 for d in diffs)
        and reported["ties"] == diffs.count(0)
        and reported["difference_ns"] == metric(diffs)
    )


def secondary(series: Series, summary: dict) -> None:
    for path in ("python", "full", "compact"):
        start = summary["startup"][path]
        first = next(t for t in series.runs[0].calls["warmups"] if t["path"] == path)
        require(
            start["first_use_variant"] == first["variant"]
            and start["first_use_ns"] == independent_values(first)
        )
        for variant in ("none", "one"):
            bursts = [
                t["raw"]
                for run in series.runs
                for t in run.calls["targets"]
                if (t["path"], t["variant"]) == (path, variant)
            ]
            check_ticks(bursts, summary["quantization"][path][variant])
            for index, label in enumerate(("first", "repeat")):
                chosen = [
                    t
                    for run in series.runs
                    for t in run.calls["warmups"][6 * index : 6 * (index + 1)]
                    if (t["path"], t["variant"]) == (path, variant)
                ]
                check_metrics(chosen, start[variant][label])
    for label in ("idle", "loaded"):
        group = summary["workloads"][label]
        runs = [r for r in series.runs if r.trace.arm.receipt["label"] == label]
        require(
            Counter(s for r in runs for s in r.reasons.values()) == group["eligibility"]
        )
        for variant in ("none", "one"):
            check_loops(
                [b for r in runs for b in r.calls["loops"] if b["variant"] == variant],
                group["batches"][variant],
            )
        complete = []
        for run in runs:
            for block in range(16):
                pairs = {
                    (t["path"], t["variant"]): independent_values(t)
                    for t in run.calls["targets"]
                    if block == t["slot"] // 30 and run.reasons[t["slot"]] == "eligible"
                }
                if len(pairs) == 6:
                    complete.append(pairs)
        for p, values in group["one_minus_none"].items():
            for k, reported in values.items():
                check_difference(
                    [g[p, "one"][k] - g[p, "none"][k] for g in complete], reported
                )


def audit(series: Series, summary: dict) -> dict:
    singles = items = points = 0
    sensitivity: Counter[str] = Counter()
    cells: dict[tuple[str, str], list[dict]] = {
        (w, v): [] for w in ("idle", "loaded") for v in ("none", "one")
    }
    for run in series.runs:
        require(eligibility(run, series.power, sensitivity) == run.reasons)
        for call in run.calls["targets"] + run.calls["warmups"]:
            require(call["result"] == oracle(call["raw"], call["begin"]))
            singles += 1
        for batch in run.calls["loops"]:
            for raw, pick in zip(batch["raw"], batch["selected"], strict=True):
                require(pick == oracle(raw, None))
                items += 1
        native = run.trace.arm.native
        for row, point in zip(native.rows, native.points, strict=True):
            k = min(range(7), key=lambda i: row.reads[i][1] - row.reads[i][0])
            a, b, _ = row.reads[k]
            require(point.q2 == a + b and point.available_ns == row.available)
            points += 1
        workload = run.trace.arm.receipt["label"]
        targets = {t["slot"]: t for t in run.calls["targets"]}
        for start in range(4, 480, 30):
            for v in ("none", "one"):
                group = {}
                for s in range(start, start + 30, 5):
                    t = targets.get(s)
                    if t and t["variant"] == v and run.reasons[s] == "eligible":
                        group[t["path"]] = t
                if len(group) == 3:
                    cells[workload, v].append(group)
    secondary(series, summary)
    enough = passed = True
    for (workload, v), groups in cells.items():
        result = summary["workloads"][workload]["cells"][v]
        n = len(groups)
        require(n == result["triplets"] and result["coverage"] == (n >= 43))
        enough &= n >= 43
        ok = n >= 43
        for p in ("compact", "full", "python"):
            check_metrics([g[p] for g in groups], result["arms"][p])
            data = [g[p]["ready"] - g[p]["begin"] for g in groups]
            stats = metric(data)
            require(result["arms"][p]["ready"] == stats)
            if p == "compact":
                continue
            fast = [g["compact"]["ready"] - g["compact"]["begin"] for g in groups]
            left = metric(fast)
            diffs = [x - y for x, y in zip(fast, data)]
            wins = sum(x < 0 for x in diffs)
            comp = result["comparisons"][p]
            check_difference(diffs, comp)
            require(
                comp["tests"]
                == dict(
                    wins=bool(n) and Fraction(wins, n) >= Fraction(2, 3),
                    median=bool(n and stats["median2"])
                    and Fraction(left["median2"], stats["median2"]) <= Fraction(4, 5),
                    tail=bool(n) and left["p95"] <= stats["p95"],
                )
            )
            check = bool(
                n
                and stats["median2"]
                and Fraction(left["median2"], stats["median2"]) <= Fraction(4, 5)
                and left["p95"] <= stats["p95"]
                and Fraction(wins, n) >= Fraction(2, 3)
            )
            require(check == result["comparisons"][p]["passed"])
            ok &= check
        require(ok == result["candidate"])
        passed &= ok
    require(
        passed == summary["candidate"]
        and enough == summary["sufficient"]
        and points == summary["model_points"]
    )
    return dict(
        verified=True,
        guards=dict(sensitivity),
        transactions=singles,
        batch_items=items,
        model_points=points,
        candidate=passed,
        sufficient=enough,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    try:
        series = load_trial(args.trial)
        summary = report(series)
        if encode(summary) != _bytes(args.report, 1_000_000):
            logging.error("B9 report differs from replay")
            return 1
        try:
            result = audit(series, summary)
        except ValueError:
            logging.error("B9 arithmetic or gate mismatch")
            return 1
        sys.stdout.write(encode(result).decode())
        return 0 if result["sufficient"] else 3
    except ERRORS as exc:
        logging.error(
            "B9 verification failed (%s). Check source tree and input bundle.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
