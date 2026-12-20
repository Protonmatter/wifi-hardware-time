"""B7 randomized target order, paired local predictions and design-resolution tests."""

from __future__ import annotations

from collections import Counter
from fractions import Fraction as F
import math

from .budget import ALLOW_NS, placement, usable
from .model import NS, SCALE, Policy
from .native import _rank
from .order_evidence import Run, Series
from .placement import direction, forecast
from .polling import MS
from .power import coverage

RADII = (0, 1, 5, 10, 25, 50, 100, 250)
LANES = ("single", "intersection")
MODES = ("burst", "spaced")


def limits(separation: F) -> tuple[int | None, int | None]:
    """Largest integer symmetric radius about one prediction strictly below half the separation."""
    if separation < 0:
        raise ValueError("unsigned separation required")
    bound = math.ceil(separation / 2) - 1
    return (bound if bound >= 0 else None, bound - 5 if bound >= 5 else None)


def prediction_fields(single: F, joint: F, target: F, radius: F) -> dict:
    distances = dict(single=target - single, intersection=target - joint)
    sep = abs(single - joint)
    total, transfer = limits(sep)
    return dict(
        error_fs={k: round(e * SCALE) for k, e in distances.items()},
        interval_fs={
            k: [math.floor((e - radius) * SCALE), math.ceil((e + radius) * SCALE)]
            for k, e in distances.items()
        },
        resolved=direction(single, joint, target - radius, target + radius),
        separation_fs=round(sep * SCALE),
        total_ns=total,
        transfer_ns=transfer,
    )


def predict(run: Run, i: int, when2: int) -> tuple[F, F]:
    t = run.trace
    history = t.events[t.posts[i] + 1 : t.posts[i + 4]]
    return forecast(t.arm.native.rows[i], history, when2)


def _score(series: Series, run: Run, i: int, position: int) -> dict:
    t = run.trace
    r = t.arm.native
    j = i + 4
    points = r.points[i : j + 1]
    if points[0].epoch != points[-1].epoch or any(p.state == "invalid" for p in points):
        return dict(reason="discontinuity")
    a, b = r.rows[i], r.rows[j]
    x, y, w = run.raw[j].reads[position - 1]
    if abs(x + y - a.q2 - 2 * NS) > NS // 10:
        return dict(reason="horizon")
    left, right = t.posts[i] - 1, t.posts[j]
    if any(not usable(q) for q in t.events[left : right + 1]):
        return dict(reason="invalid_query")
    if any(t.events[k - 1].rate != t.events[k].rate for k in t.posts[i : j + 1]):
        return dict(reason="guard_disagreement")
    if any(
        t.events[k + 1].available > t.deadlines[k] + 15 * MS for k in range(left, right)
    ):
        return dict(reason="late_return")
    if placement(a) is None:
        return dict(reason="anchor")
    if y - x > Policy().max_bracket_ns:
        return dict(reason="witness_stall")
    if not coverage(series.power, series.epochs, t.events[left].begin, b.available):
        return dict(reason="power_boundary")
    single, joint = predict(run, i, x + y)
    radius = F(y - x, 2) * b.ratio + ALLOW_NS
    return dict(
        reason="",
        changed=any(row.ratio != a.ratio for row in r.rows[i + 1 : j + 1]),
        **prediction_fields(single, joint, F(w), radius),
    )


def score(series: Series, run: Run) -> list[dict]:
    index = {a.slot: i for i, a in enumerate(run.raw)}
    start = run.trace.arm.native.complete["start_ns"]
    result = []
    for k, (gap, pos) in enumerate(run.targets):
        item: dict = dict(
            run=run.trace.arm.receipt["index"], k=k, mode=MODES[gap], position=pos
        )
        result.append(item)
        slot = 5 * k + 4
        if slot in index:
            reads = run.raw[index[slot]].reads
            prev = index.get(slot - 1)
            item["latency"] = dict(
                widths_ns=[b - a for a, b, _ in reads],
                gaps_ns=[b[0] - a[1] for a, b in zip(reads, reads[1:])],
                span_ns=reads[-1][1] - reads[0][0],
                late_ns=reads[0][0] - start - slot * NS // 4,
                cpu_permille=run.raw[prev].cpu_permille if prev is not None else None,
            )
        i = index.get(slot - 4)
        if i is None or index.get(slot) != i + 4:
            item["reason"] = "missing_slot"
        else:
            item.update(_score(series, run, i, pos))
    return result


def _later(row: dict) -> int:
    return sorted(row["widths_ns"][1:])[3]


def _cpu(rows: list[dict]) -> dict:
    vals = [s["cpu_permille"] for s in rows]
    return dict(
        count=len(rows),
        min_permille=min(vals, default=None),
        max_permille=max(vals, default=None),
        first_p95_ns=_rank([s["widths_ns"][0] for s in rows]),
        later_p95_ns=_rank([_later(s) for s in rows]),
    )


def latency(items: list[dict]) -> dict:
    """All target groups, including measurements in refused prediction windows."""
    group = [s["latency"] for s in items if "latency" in s]
    ordered = sorted(
        (s["latency"]["cpu_permille"], s["run"], s["k"], s["latency"])
        for s in items
        if "latency" in s and s["latency"]["cpu_permille"] is not None
    )
    cpu = [r[-1] for r in ordered]
    q = len(cpu) // 4
    later = [_later(s) for s in group]
    excess = [s["widths_ns"][0] - _later(s) for s in group]
    gaps = [x for s in group for x in s["gaps_ns"]]
    return dict(
        count=len(group),
        cpu_missing=len(group) - len(cpu),
        cpu_low=_cpu(cpu[:q]),
        cpu_high=_cpu(cpu[len(cpu) - q :]),
        positions=[
            dict(
                median_ns=_rank([s["widths_ns"][j] for s in group], 50),
                p95_ns=_rank([s["widths_ns"][j] for s in group]),
            )
            for j in range(8)
        ],
        later_median_ns=_rank(later, 50),
        first_wider=sum(x > 0 for x in excess),
        paired_excess_median_ns=_rank(excess, 50),
        gap_median_ns=_rank(gaps, 50),
        gap_p95_ns=_rank(gaps),
        min_gap_ns=min(gaps, default=None),
        max_gap_ns=max(gaps, default=None),
        span_p95_ns=_rank([s["span_ns"] for s in group]),
        late_p95_ns=_rank([s["late_ns"] for s in group]),
    )


def predictions(items: list[dict]) -> dict:
    valid = [s for s in items if not s["reason"]]
    result: dict = dict(
        scheduled=len(items),
        eligible=len(valid),
        excluded=dict(Counter(s["reason"] for s in items if s["reason"])),
        changed=sum(s["changed"] for s in valid),
        directions=dict(Counter(s["resolved"] for s in valid)),
    )
    for k in LANES:
        vals = [abs(s["error_fs"][k]) for s in valid]
        spans = [s["interval_fs"][k] for s in valid]
        result[k] = dict(
            median_fs=_rank(vals, 50),
            p95_fs=_rank(vals),
            peak_fs=max(vals, default=None),
            p95_range_fs=[
                _rank([max(0, x, -y) for x, y in spans]),
                _rank([max(-x, y) for x, y in spans]),
            ],
        )
    return result


def resolution(items: list[dict]) -> dict:
    valid = [s for s in items if not s["reason"]]
    sep = [s["separation_fs"] for s in valid]
    t = [s["transfer_ns"] for s in valid if s["transfer_ns"] is not None]
    return dict(
        count=len(valid),
        median_separation_fs=_rank(sep, 50),
        p95_separation_fs=_rank(sep),
        separable={
            str(h): sum(s["total_ns"] is not None and s["total_ns"] >= h for s in valid)
            for h in RADII
        },
        with_transfer=len(t),
        median_transfer_ns=_rank(t, 50),
        max_transfer_ns=max(t, default=None),
    )


def _improves(metrics: dict) -> bool:
    return (
        bool(metrics["eligible"])
        and metrics["intersection"]["p95_fs"] < metrics["single"]["p95_fs"]
    )


def aggregate(runs: list[dict]) -> dict:
    if len(runs) != 3:
        raise ValueError("need three replicates")
    data = [item for run in runs for item in run["items"]]
    result: dict = dict(
        minimum_eligible=min(r["predictions"]["eligible"] for r in runs)
    )
    for mode in MODES:
        items = [s for s in data if s["mode"] == mode]
        replicates = [[s for s in r["items"] if s["mode"] == mode] for r in runs]
        result[mode] = dict(
            predictions=predictions(items),
            latency=latency(items),
            resolution=resolution(items),
            by_position=[
                predictions([s for s in items if s["position"] == j])
                for j in range(1, 9)
            ],
            lower_runs=sum(_improves(predictions(v)) for v in replicates),
            run_medians=[latency(v)["later_median_ns"] for v in replicates],
        )
    return result


def decide(groups: dict) -> dict:
    details = {}
    for label in ("idle", "loaded"):
        g = groups[label]
        adequate = g["minimum_eligible"] >= 90
        placement_ok = {}
        for m in MODES:
            cell = g[m]
            adequate &= (
                cell["latency"]["count"] == 144
                and min(s["eligible"] for s in cell["by_position"]) >= 14
            )
            p = cell["predictions"]
            s, i = p["single"], p["intersection"]
            placement_ok[m] = (
                bool(s["p95_fs"])
                and i["p95_fs"] * 20 <= s["p95_fs"] * 19
                and i["median_fs"] <= s["median_fs"]
                and cell["lower_runs"] >= 2
            )
        b, z = g["burst"]["latency"], g["spaced"]["latency"]
        first = (
            bool(b["count"])
            and b["paired_excess_median_ns"] > 0
            and 4 * b["first_wider"] >= 3 * b["count"]
        )
        slower = (
            bool(b["later_median_ns"])
            and bool(z["later_median_ns"])
            and 2 * z["later_median_ns"] >= 3 * b["later_median_ns"]
            and all(
                a is not None and v is not None and v > a
                for a, v in zip(
                    g["burst"]["run_medians"], g["spaced"]["run_medians"], strict=True
                )
            )
        )
        details[label] = dict(
            coverage=adequate, first=first, spacing=slower, placement=placement_ok
        )
    enough = all(g["coverage"] for g in details.values())
    return dict(
        by_workload=details,
        sufficient=enough,
        first_penalty=enough and all(g["first"] for g in details.values()),
        spacing_penalty=enough and all(g["spacing"] for g in details.values()),
        placement_follow_up=enough
        and all(all(g["placement"].values()) for g in details.values()),
    )
