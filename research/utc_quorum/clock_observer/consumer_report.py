"""B9 local consumer results. Replays private files without loading evidence code."""

from __future__ import annotations

import argparse
from collections import Counter
import logging
from pathlib import Path
import sys

from verification import compact as c
from . import power
from .capture import encode, write_once
from .consumer_evidence import Series, load_trial


def stats(values: list[int]) -> dict:
    """Exact twice-median, and observed nearest ranks. Empty cells stay empty."""
    v = sorted(values)
    n = len(v)
    return dict(
        n=n,
        median2=v[n // 2] + v[(n - 1) // 2] if n else None,
        p95=v[(95 * n - 1) // 100] if n else None,
        maximum=v[-1] if n else None,
    )


def pairs(left: list[int], right: list[int]) -> dict:
    delta = [a - b for a, b in zip(left, right, strict=True)]
    return dict(
        wins=sum(x < 0 for x in delta), ties=delta.count(0), difference_ns=stats(delta)
    )


def compare(left: list[int], right: list[int]) -> dict:
    p = pairs(left, right)
    a, b = stats(left), stats(right)
    tests = dict(
        median=bool(right)
        and b["median2"] > 0
        and 5 * a["median2"] <= 4 * b["median2"],
        tail=bool(left) and a["p95"] <= b["p95"],
        wins=bool(left) and 3 * p["wins"] >= 2 * len(left),
    )
    return dict(**p, tests=tests, passed=all(tests.values()))


def measurements(call: dict) -> dict[str, int]:
    raw = call["raw"][-7:]
    result = call["result"]
    return dict(
        dispatch=call["dispatched"] - call["begin"],
        ready=call["ready"] - call["begin"],
        audit=call["audit"] - call["begin"],
        age=call["ready"] - result[3],
        first=(raw[0][1] - raw[0][0]) * 100,
        best=result[3] - result[2],
        radius=result[7] // 2,
    )


def quantization(calls: list[dict]) -> dict:
    counter: Counter[str] = Counter()
    positions = [0] * 7
    for call in calls:
        rows = call["raw"][-7:]
        widths = [b - a for a, b, _ in rows]
        i = widths.index(min(widths))
        positions[i] += 1
        counter["zero_winner"] += widths[i] == 0
        counter["winner_ties"] += widths.count(widths[i]) > 1
        counter["tie_wall_changes"] += any(
            u == widths[i] and r[2] != rows[i][2] for u, r in zip(widths, rows)
        )
        counter["equal_qpc"] += widths.count(0)
        for a, b in zip(rows, rows[1:]):
            same = a[1] == b[0]
            counter["shared_boundary"] += same
            counter["identical_brackets"] += a[:2] == b[:2]
            counter["identical_brackets_different_wall"] += (
                a[:2] == b[:2] and a[2] != b[2]
            )
            status = "equal" if a[2] == b[2] else "up" if a[2] < b[2] else "down"
            counter["wall_" + status] += 1
            if same:
                counter["shared_wall_" + status] += 1
    for key in ("equal", "up", "down"):
        counter["wall_" + key] += 0
        counter["shared_wall_" + key] += 0
    return dict(
        calls=len(calls),
        reads=len(calls) * 7,
        adjacent=len(calls) * 6,
        positions=positions,
        **counter,
    )


def summarize(calls: list[dict]) -> dict:
    rows = [measurements(v) for v in calls]
    return {
        k: stats([row[k] for row in rows])
        for k in ("dispatch", "ready", "audit", "age", "first", "best", "radius")
    }


def cell(blocks: list[dict]) -> dict:
    groups = {k: [b[k] for b in blocks] for k in c.PATHS}
    ready = {
        k: [measurements(row)["ready"] for row in group] for k, group in groups.items()
    }
    comparisons = {k: compare(ready["compact"], ready[k]) for k in ("python", "full")}
    return dict(
        triplets=len(blocks),
        coverage=len(blocks) >= 43,
        arms={k: summarize(v) for k, v in groups.items()},
        comparisons=comparisons,
        candidate=len(blocks) >= 43 and all(v["passed"] for v in comparisons.values()),
    )


def loops(rows: list[dict]) -> dict:
    durations = [r["end"] - r["begin"] for r in rows]

    def position(i: int) -> dict:
        return dict(
            age_ns=stats([r["end"] - r["selected"][i][3] for r in rows]),
            width_ns=stats([r["selected"][i][3] - r["selected"][i][2] for r in rows]),
            first_read_ns=stats(
                [(r["raw"][i][-7][1] - r["raw"][i][-7][0]) * 100 for r in rows]
            ),
        )

    return dict(
        batch_size=c.COUNT,
        batch_ns=stats(durations),
        elapsed_ns=sum(durations),
        items=len(rows) * c.COUNT,
        first=position(0),
        last=position(-1),
        consumer_latency_ns=None,
        quantization=quantization(
            [dict(raw=words) for r in rows for words in r["raw"]]
        ),
    )


def report(series: Series) -> dict:
    runs = series.runs
    warmups = [w for r in runs for w in r.calls["warmups"]]
    calls = [w for r in runs for w in r.calls["targets"]]
    grouped: dict[str, dict] = {}
    for workload in ("idle", "loaded"):
        selected = [r for r in runs if r.trace.arm.receipt["label"] == workload]
        blocks: dict[str, list[dict]] = {k: [] for k in c.VARIANTS}
        paired = []
        for r in selected:
            active = {
                w["slot"]: w
                for w in r.calls["targets"]
                if r.reasons[w["slot"]] == "eligible"
            }
            for i in range(16):
                all_six = {slot: w for slot, w in active.items() if slot // 30 == i}
                for v in c.VARIANTS:
                    by_path = {
                        row["path"]: row
                        for row in all_six.values()
                        if row["variant"] == v
                    }
                    if set(by_path) == set(c.PATHS):
                        blocks[v].append(by_path)
                if len(all_six) == 6:
                    paired.append(
                        {
                            (w["path"], w["variant"]): measurements(w)
                            for w in all_six.values()
                        }
                    )
        grouped[workload] = dict(
            eligibility=dict(Counter(s for r in selected for s in r.reasons.values())),
            cells={v: cell(blocks[v]) for v in c.VARIANTS},
            one_minus_none={
                p: {
                    k: pairs(
                        [a[p, "one"][k] for a in paired],
                        [a[p, "none"][k] for a in paired],
                    )
                    for k in ("ready", "first", "best")
                }
                for p in c.PATHS
            },
            batches={
                v: loops(
                    [
                        loop
                        for r in selected
                        for loop in r.calls["loops"]
                        if loop["variant"] == v
                    ]
                )
                for v in c.VARIANTS
            },
        )
    cells = [
        cell_data for group in grouped.values() for cell_data in group["cells"].values()
    ]
    startup = {}
    quant: dict[str, dict] = {}
    for p in c.PATHS:
        first_use = next(w for w in warmups if w["path"] == p)
        startup[p] = dict(
            first_use_variant=first_use["variant"], first_use_ns=measurements(first_use)
        )
        quant[p] = {}
        for v in c.VARIANTS:
            chosen = [w for w in warmups if w["path"] == p and w["variant"] == v]
            startup[p][v] = dict(
                first=summarize(chosen[::2]), repeat=summarize(chosen[1::2])
            )
            quant[p][v] = quantization(
                [w for w in calls if w["path"] == p and w["variant"] == v]
            )
    pwr = power.summary(series.power)
    return dict(
        schema="wht/consumer-report-v1",
        seal=series.seal,
        build=series.build,
        sufficient=all(d["coverage"] for d in cells),
        candidate=all(d["candidate"] for d in cells),
        assigned=96 * len(runs),
        observed=len(calls),
        warmups=len(warmups),
        model_points=sum(len(r.trace.arm.native.points) for r in runs),
        adjustment_queries=sum(sum(map(len, r.trace.arm.before)) for r in runs),
        power={
            k: pwr[k]
            for k in (
                "samples",
                "epochs",
                "invalid",
                "stale",
                "changes",
                "line_changes",
                "reported_ac",
                "disagreements",
            )
        },
        startup=startup,
        workloads=grouped,
        quantization=quant,
        units="ns unless indicated. median2 = twice median. Python raw words recovered at 10 MHz",
        scope="Read-only local diagnostic. Unit-rate translation, 200 ns per-side allowance. No UTC qualification.",
    )


ERRORS = (
    OSError,
    ValueError,
    TypeError,
    AttributeError,
    ArithmeticError,
    KeyError,
    IndexError,
    RecursionError,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = report(load_trial(args.trial))
        write_once(args.output, encode(result))
        sys.stdout.write(
            encode(
                {k: result[k] for k in ("observed", "sufficient", "candidate")}
            ).decode()
        )
        return 0 if result["sufficient"] else 3
    except ERRORS as exc:
        logging.error(
            "B9 admission failed (%s). Check seals, matching sources and fresh destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
