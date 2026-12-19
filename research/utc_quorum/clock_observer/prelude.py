"""B8 timing and scoring. Preliminary numeric values never enter the predictor."""

from __future__ import annotations

from collections import Counter
from fractions import Fraction as F
import math

from verification.burst import VARIANTS, PATHS
from .budget import ALLOW_NS, placement, usable
from .model import NS, SCALE, Policy
from .native import _rank
from .placement import forecast
from .prelude_evidence import Run, Series
from .polling import MS
from .power import coverage
from .timing_budget import resolution

CONTRASTS = (
    ("one", "none"),
    ("one", "qpc"),
    ("two", "one"),
    ("one1", "qpc1"),
    ("one5", "qpc5"),
    ("one1", "one"),
    ("one5", "one"),
)
TIMES = (
    "first_ns",
    "best_ns",
    "span_ns",
    "dispatch_ns",
    "gap_ns",
    "late_ns",
    "cpu_permille",
)


def _case(series: Series, run: Run, i: int) -> tuple[dict, F | None]:
    t = run.trace
    native = t.arm.native
    j = i + 4
    a, b = native.rows[i], run.raw[j]
    x, y, w = b.reads[0]
    points = native.points[i : j + 1]
    left, right = t.posts[i] - 1, t.posts[j]
    if points[0].epoch != points[-1].epoch or any(
        pt.state == "invalid" for pt in points
    ):
        return dict(reason="discontinuity"), None
    if abs(x + y - a.q2 - 2 * NS) > NS // 10:
        return dict(reason="horizon"), None
    if any(not usable(q) for q in t.events[left : right + 1]):
        return dict(reason="invalid_query"), None
    if any(t.events[h - 1].rate != t.events[h].rate for h in t.posts[i : j + 1]):
        return dict(reason="guard_disagreement"), None
    if any(
        t.events[h + 1].available > t.deadlines[h] + 15 * MS for h in range(left, right)
    ):
        return dict(reason="late_return"), None
    if y - x > Policy().max_bracket_ns:
        return dict(reason="witness_stall"), None
    if placement(a) is None:
        return dict(reason="anchor"), None
    if not coverage(
        series.watch.samples, series.watch.labels, t.events[left].begin, b.available
    ):
        return dict(reason="power_boundary"), None
    single, joint = forecast(a, t.events[t.posts[i] + 1 : right], x + y)
    error = w - single
    radius = F(y - x, 2) * b.ratio + ALLOW_NS
    return dict(
        reason="",
        error_fs=round(error * SCALE),
        low_fs=math.floor((error - radius) * SCALE),
        high_fs=math.ceil((error + radius) * SCALE),
        changed=any(row.ratio != a.ratio for row in native.rows[i + 1 : j + 1]),
    ), abs(single - joint)


def score(series: Series, run: Run) -> tuple[list[dict], list[F]]:
    idx = {row.slot: i for i, row in enumerate(run.raw)}
    result = []
    sep = []
    origin = run.trace.arm.native.complete["start_ns"]
    for k, (path, key) in enumerate(run.targets):
        item: dict = dict(
            k=k, run=run.trace.arm.receipt["index"], path=path, variant=key
        )
        result.append(item)
        slot = k * 5 + 4
        if slot in idx:
            reads = run.raw[idx[slot]].reads[:7]
            x = reads[0][0]
            prev = idx.get(slot - 1)
            batch = run.batches[slot]
            pre = batch["preliminary"]
            item["timing"] = dict(
                first_ns=reads[0][1] - x,
                best_ns=min(b - a for a, b, _ in reads),
                span_ns=reads[-1][1] - x,
                dispatch_ns=batch["end"] - batch["begin"],
                late_ns=x - origin - slot * NS // 4,
                gap_ns=x - pre[-1][1] if pre else None,
                cpu_permille=run.raw[prev].cpu_permille if prev is not None else None,
            )
        i = idx.get(slot - 4)
        if i is None or idx.get(slot) != i + 4:
            item["reason"] = "missing_slot"
            continue
        outcome, difference = _case(series, run, i)
        item.update(outcome)
        if difference is not None:
            sep.append(difference)
    return result, sep


def metrics(items: list[dict]) -> dict:
    timed = [row["timing"] for row in items if "timing" in row]
    ok = [row for row in items if not row["reason"]]
    result: dict = dict(
        assigned=len(items),
        observed=len(timed),
        eligible=len(ok),
        exclusions=dict(Counter(x["reason"] for x in items if x["reason"])),
        transitions=sum(x["changed"] for x in ok),
    )
    for name in TIMES:
        xs = [t[name] for t in timed if t[name] is not None]
        result[name] = dict(median=_rank(xs, 50), p95=_rank(xs), count=len(xs))
    errors = [abs(x["error_fs"]) for x in ok]
    result["error_fs"] = dict(
        median=_rank(errors, 50),
        p95=_rank(errors),
        peak=max(errors, default=None),
        p95_range=[
            _rank([max(0, x["low_fs"], -x["high_fs"]) for x in ok]),
            _rank([max(x["high_fs"], -x["low_fs"]) for x in ok]),
        ],
    )
    return result


def paired(test: list[dict], control: list[dict]) -> dict:
    def keyed(rows: list[dict]) -> dict:
        return {(r["run"], r["k"] // 16): r["timing"] for r in rows if "timing" in r}

    a, b = keyed(test), keyed(control)
    keys = sorted(a.keys() & b.keys())
    result: dict = dict(pairs=len(keys))
    for name in ("first_ns", "best_ns", "dispatch_ns"):
        differences = [b[k][name] - a[k][name] for k in keys]
        result[name] = dict(
            wins=sum(d > 0 for d in differences),
            ties=differences.count(0),
            median_reduction=_rank(differences, 50),
        )
    return result


def pool(runs: list[dict]) -> dict:
    if len(runs) != 3:
        raise ValueError("need three runs per workload")
    records = [s for run in runs for s in run["items"]]
    by = {
        (p, v): [s for s in records if (s["path"], s["variant"]) == (p, v)]
        for p in PATHS
        for v in VARIANTS
    }
    paths = {}
    for p in PATHS:
        paths[p] = dict(
            cells={v: metrics(by[p, v]) for v in VARIANTS},
            contrasts={f"{a}_vs_{b}": paired(by[p, a], by[p, b]) for a, b in CONTRASTS},
        )
    return dict(
        paths=paths,
        minimum_eligible=min(run["metrics"]["eligible"] for run in runs),
        native_vs_python=paired(by["native", "none"], by["python", "none"]),
    )


def decide(groups: dict) -> dict:
    details = {}
    for label in ("idle", "loaded"):
        group = groups[label]
        paths = {}
        for path in PATHS:
            data = group["paths"][path]
            cells = data["cells"]
            adequate = group["minimum_eligible"] >= 90 and all(
                c["observed"] == 18 and c["eligible"] >= 14 for c in cells.values()
            )
            base, one, qpc = (cells[v] for v in ("none", "one", "qpc"))

            def smaller(control: dict, ratio: F, key: str, wins: int) -> bool:
                before, after = control["first_ns"]["median"], one["first_ns"]["median"]
                contrast = data["contrasts"][key]
                return (
                    bool(before)
                    and after is not None
                    and after <= ratio * before
                    and contrast["first_ns"]["wins"] >= wins
                )

            first = smaller(base, F(3, 4), "one_vs_none", 13)
            specific = smaller(qpc, F(9, 10), "one_vs_qpc", 12)
            best = adequate and one["best_ns"]["median"] <= base["best_ns"]["median"]
            cost = (
                adequate
                and 10 * one["dispatch_ns"]["median"]
                <= 11 * base["dispatch_ns"]["median"]
            )
            predictive = adequate and one["error_fs"]["p95"] < base["error_fs"]["p95"]
            paths[path] = dict(
                coverage=adequate,
                first=first,
                wall_specific=specific,
                best=best,
                cost=cost,
                predictive=predictive,
            )
        details[label] = paths
    all_cells = [c for paths in details.values() for c in paths.values()]
    enough = all(c["coverage"] for c in all_cells)
    conditioned = enough and all(c["first"] for c in all_cells)
    return dict(
        by_workload=details,
        sufficient=enough,
        first_conditioned=conditioned,
        wall_specific=enough and all(c["wall_specific"] for c in all_cells),
        candidate=conditioned
        and all(c["best"] and c["cost"] and c["predictive"] for c in all_cells),
    )


def analyze(series: Series) -> dict:
    runs = []
    separations = []
    for run in series.runs:
        items, gaps = score(series, run)
        separations.extend(gaps)
        arm = run.trace.arm
        r = arm.receipt
        worker = r["worker"]
        runs.append(
            dict(
                index=r["index"],
                label=r["label"],
                items=items,
                metrics=metrics(items),
                queries=len(run.trace.events),
                waits=len(arm.waits),
                groups=len(run.raw),
                epochs=arm.native.points[-1].epoch,
                cpu_ns=r["stop"][1] - r["start"][1],
                cycles=r["stop"][2] - r["start"][2],
                worker_cpu_ns=worker["cpu_ns"] if worker else None,
                worker_elapsed_ns=worker["end_ns"] - worker["start_ns"]
                if worker
                else None,
            )
        )
    groups = {
        label: pool([r for r in runs if r["label"] == label])
        for label in ("idle", "loaded")
    }
    return dict(
        runs=runs,
        groups=groups,
        decision=decide(groups),
        fine_budget=resolution(separations),
    )
