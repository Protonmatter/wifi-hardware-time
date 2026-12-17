"""B6.1 paired local estimators. Arithmetic in QPC ns and exact wall fractions."""

from __future__ import annotations

from collections import Counter
from fractions import Fraction as F
import math
from typing import Sequence

from verification.transition_trial import Query
from .budget import ALLOW_NS, RATE_PPM, placement, usable
from .model import NS, SCALE, Observation, Policy
from .native import _rank
from .placement_evidence import Study, Triple
from .polling import MS
from .transitions import asof

Band = tuple[F, F]
LANES = ("SS", "IS", "SI", "II", "S8", "I8")
ALLOWANCES = (0, 50, 100, 200)


def group_limits(row: Observation, witness: Triple | None = None) -> Band:
    """Unexpanded constraints on wall time at the best estimation midpoint.
    Keep even a reversed pair. Its deficit determines the required allowance.
    """
    reads = row.reads if witness is None else (*row.reads, witness)
    f = row.ratio
    at = f * row.q2 / 2
    return (
        at + max(w - f * b for _, b, w in reads),
        at + min(w - f * a for a, _, w in reads),
    )


def required_allowance(groups: Sequence[Band], movements: Sequence[Band]) -> F:
    """Minimum common e for this relaxed path, in ns.

    Propagating with [-e,e] at every group shifts the lower envelope by
    -e and the upper by +e. An earlier conflict cannot be undone later.
    """
    if not groups or len(movements) + 1 != len(groups):
        raise ValueError("one movement needed per edge")
    lo, hi = groups[0]
    deficit = max(F(0), lo - hi)
    for (a, b), (dlo, dhi) in zip(groups[1:], movements, strict=True):
        if dlo > dhi:
            raise ValueError("invalid movement")
        lo = max(a, lo + dlo)
        hi = min(b, hi + dhi)
        deficit = max(deficit, lo - hi)
    return deficit / 2


def centers(start: Observation) -> Band:
    band = placement(start)
    if band is None:
        raise ValueError("infeasible placement")
    single = F(start.best[2])
    return single, single + (band[0] + band[1]) / 2


def forecast(start: Observation, history: Sequence[Query], target2: int) -> Band:
    """Point predictions at the specified QPC time. No target wall input."""
    a, b = centers(start)
    delta = asof(start, history, target2)[0]
    return a + delta, b + delta


def direction(single: F, joint: F, low: F, high: F) -> str:
    """Compare absolute distances to the *same* target everywhere on [low,high]."""
    if low > high:
        raise ValueError("reversed target")
    if single == joint:
        return "equal"
    if 2 * low > single + joint:
        return "win" if joint > single else "loss"
    if 2 * high < single + joint:
        return "win" if joint < single else "loss"
    return "unresolved"


def factorial(loss: dict) -> dict | None:
    if loss["SS"] is None:
        return None
    ss, si, js, ji = (loss[k] for k in ("SS", "SI", "IS", "II"))
    return dict(
        start_twice_fs=ss - js + si - ji,
        target_twice_fs=ss - si + js - ji,
        interaction_fs=ji - js - si + ss,
    )


def _screen(study: Study, i: int, j: int) -> str:
    t = study.trace
    r = t.arm.native
    points = r.points[i : j + 1]
    if points[0].epoch != points[-1].epoch or any(p.state == "invalid" for p in points):
        return "discontinuity"
    a, b = r.rows[i], r.rows[j]
    if i != j and j - i == 4 and abs(b.q2 - a.q2 - 2 * NS) > NS // 10:
        return "horizon"
    left, right = t.posts[i] - 1, t.posts[j]
    if not all(usable(q) for q in t.events[left : right + 1]):
        return "invalid_query"
    if any(t.events[k - 1].rate != t.events[k].rate for k in t.posts[i : j + 1]):
        return "guard_disagreement"
    if any(
        t.events[k + 1].available > t.deadlines[k] + 15 * MS for k in range(left, right)
    ):
        return "late_return"
    return ""


def _second(study: Study, i: int) -> dict:
    t = study.trace
    r = t.arm.native
    j = i + 4
    reason = _screen(study, i, j)
    if reason:
        return dict(reason=reason)
    a, b = r.rows[i], r.rows[j]
    if placement(a) is None or placement(b) is None:
        return dict(reason="placement")
    x, y, w = study.witness[j]
    if y - x > Policy().max_bracket_ns:
        return dict(reason="witness_stall")

    # History ends at the guard before the target wall reads.
    history = t.events[t.posts[i] + 1 : t.posts[j]]
    single, joint = forecast(a, history, b.q2)
    st, it = centers(b)
    errors = dict(SS=st - single, IS=st - joint, SI=it - single, II=it - joint)
    if errors["II"] != errors["IS"] + errors["SI"] - errors["SS"]:
        raise ArithmeticError("inconsistent factorial errors")

    # The final guard through read eight has one rate under the local
    # assumptions. Neither target wall value supplies a rate update.
    p, q = forecast(a, history, x + y)
    radius = F(y - x, 2) * b.ratio + ALLOW_NS
    errors.update(S8=w - p, I8=w - q)
    bounds = {
        k: [
            math.floor((errors[k] - radius) * SCALE),
            math.ceil((errors[k] + radius) * SCALE),
        ]
        for k in ("S8", "I8")
    }
    return dict(
        reason="",
        changed=any(row.ratio != a.ratio for row in r.rows[i + 1 : j + 1]),
        error_fs={k: round(v * SCALE) for k, v in errors.items()},
        interval_fs=bounds,
        resolved=direction(p, q, w - radius, w + radius),
    )


def score(study: Study) -> list[dict]:
    r = study.trace.arm.native
    idx = {s.slot: i for i, s in enumerate(r.rows)}
    items = []
    for second in range(r.plan["seconds"]):
        i = idx.get(4 * second)
        if i is None or idx.get(4 * second + 4) != i + 4:
            result = dict(reason="missing_slot")
        else:
            result = _second(study, i)
        items.append(dict(second=second, **result))
    return items


def stats(items: list[dict]) -> dict:
    valid = [item for item in items if not item["reason"]]
    result: dict = dict(
        scheduled=len(items),
        eligible=len(valid),
        excluded=dict(Counter(s["reason"] for s in items if s["reason"])),
        resolved=dict(Counter(s["resolved"] for s in valid)),
    )
    loss = {}
    for lane in LANES:
        errors = [abs(s["error_fs"][lane]) for s in valid]
        loss[lane] = _rank(errors)
        result[lane] = dict(
            p95_fs=loss[lane],
            median_fs=_rank(errors, 50),
            peak_fs=max(errors, default=None),
        )
        if lane in ("S8", "I8"):
            spans = [s["interval_fs"][lane] for s in valid]
            result[lane]["p95_range_fs"] = [
                _rank([max(0, a, -b) for a, b in spans]),
                _rank([max(-a, b) for a, b in spans]),
            ]
    result["effects"] = factorial(loss)
    return result


def summarize(items: list[dict]) -> dict:
    return dict(
        overall=stats(items),
        transition=stats([x for x in items if x.get("changed") is True]),
        stable=stats([x for x in items if x.get("changed") is False]),
    )


def decide(groups: dict) -> dict:
    details = {}
    for label in ("idle", "loaded"):
        group = groups[label]
        summary = group["scores"]
        a = summary["overall"]["S8"]
        b = summary["overall"]["I8"]
        coverage = (
            group["minimum_eligible"] >= 114
            and min(summary[k]["eligible"] for k in ("stable", "transition")) >= 30
        )
        present = summary["overall"]["eligible"] > 0
        signal = (
            present
            and a["p95_fs"] > 0
            and 20 * b["p95_fs"] <= 19 * a["p95_fs"]
            and b["median_fs"] <= a["median_fs"]
            and group["improved_runs"] >= 2
        )
        details[label] = dict(
            coverage=coverage,
            local_signal=signal,
            separated=present and b["p95_range_fs"][1] < a["p95_range_fs"][0],
        )
    sufficient = all(v["coverage"] for v in details.values())
    return dict(
        by_workload=details,
        sufficient=sufficient,
        further_evaluation=sufficient
        and all(v["local_signal"] for v in details.values()),
    )


def _movement(study: Study, i: int) -> Band | None:
    t = study.trace
    a, b = t.arm.native.rows[i : i + 2]
    # Include the preceding post and the next guard. Never use the
    # ending post as a retrospective correction.
    events = t.events[t.posts[i] : t.posts[i + 1]]
    low = high = asof(a, events[1:], b.q2)[0]
    for p, q in zip(events, events[1:]):
        change = F(q.nominal, q.adjusted) - F(p.nominal, p.adjusted)
        if abs(change) * 10**6 > RATE_PPM:
            return None
        shift = change * (q.available - p.begin)
        low += min(F(0), shift)
        high += max(F(0), shift)
    return low, high


def constraints(study: Study) -> dict:
    """Group and continuous-segment lower bounds. No effect on prediction."""
    t = study.trace
    r = t.arm.native
    singles = []
    segments = []
    bands: list[Band] = []
    steps: list[Band] = []
    first = -1

    def close() -> None:
        if bands:
            need = required_allowance(bands, steps)
            segments.append(
                dict(first=first, count=len(bands), minimum_fs=math.ceil(need * SCALE))
            )
            bands.clear()
            steps.clear()

    for i, row in enumerate(r.rows):
        w = study.witness[i]
        if _screen(study, i, i) or w[1] - w[0] > Policy().max_bracket_ns:
            close()
            continue
        if bands:
            continuous = row.slot == r.rows[i - 1].slot + 1 and not _screen(
                study, i - 1, i
            )
            step = _movement(study, i - 1) if continuous else None
            if step is None:
                close()
            else:
                steps.append(step)
        if not bands:
            first = row.slot
        current = group_limits(row, w)
        seven = group_limits(row)
        bands.append(current)
        singles.append(
            dict(
                slot=row.slot,
                seven_fs=math.ceil(max(F(0), seven[0] - seven[1]) * SCALE / 2),
                eight_fs=math.ceil(max(F(0), current[0] - current[1]) * SCALE / 2),
            )
        )
    close()
    return dict(
        groups=singles,
        segments=segments,
        scheduled=r.plan["count"],
        rejected_edges=r.plan["count"] - 1 - len(singles) + len(segments),
    )


def limits(rows: list[dict]) -> dict:
    groups = [v for row in rows for v in row["groups"]]
    segments = [v for row in rows for v in row["segments"]]
    result: dict = dict(
        scheduled=sum(r["scheduled"] for r in rows),
        groups=len(groups),
        segments=len(segments),
        rejected_edges=sum(r["rejected_edges"] for r in rows),
    )
    for key, values in (
        ("seven", [g["seven_fs"] for g in groups]),
        ("eight", [g["eight_fs"] for g in groups]),
        ("path", [s["minimum_fs"] for s in segments]),
    ):
        result[key] = dict(
            peak_minimum_fs=max(values, default=None),
            incompatible={
                str(e): sum(v > e * SCALE for v in values) for e in ALLOWANCES
            },
        )
    return result


def telemetry(study: Study) -> dict:
    t = study.trace
    events = t.events
    gaps = [q.available - p.available for p, q in zip(events, events[1:])]
    widths = [q.available - q.begin for q in events]
    deltas = [
        abs(F(q.nominal, q.adjusted) - F(p.nominal, p.adjusted))
        for p, q in zip(events, events[1:])
        if usable(p) and usable(q)
    ]
    w = [y - x for x, y, _ in study.witness]
    return dict(
        queries=len(events),
        waits=len(t.arm.waits),
        visible_changes=sum(d > 0 for d in deltas),
        visible_breaches=sum(d * 10**6 > RATE_PPM for d in deltas),
        peak_change_ppb=math.ceil(max(deltas) * 10**9) if deltas else None,
        p95_query_ns=_rank(widths),
        peak_query_ns=max(widths),
        p95_gap_ns=_rank(gaps),
        peak_gap_ns=max(gaps, default=None),
        p95_witness_ns=_rank(w),
        peak_witness_ns=max(w),
    )
