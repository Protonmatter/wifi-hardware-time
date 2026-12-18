"""What the fixed station observations can identify, independent of a predictor."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from fractions import Fraction as F
from math import floor
from typing import Sequence

from . import soc_clock as sc, soc_replay
from .application import require, number
from .capture_phase import TICK

Rows = Sequence[sc.Tag]


def _extrema(
    lines: list[tuple[int, int]], queries: Sequence[int], lower: bool
) -> list[int]:
    """Envelope extremes in 1/50,000 µs. At each kink the slope changes by two."""
    sign = 1 if lower else -1
    # Express both calculations as a maximum. Select the correct branch
    # for each sample according to which side of its timestamp q lands on.
    before = 5000 * sign - 1
    after = 5000 * sign + 1
    ticks = [x for x, _ in lines]
    prefix: list[int] = []
    suffix: list[int] = []
    for x, y in lines:
        value = sign * y - before * x
        prefix.append(max(prefix[-1], value) if prefix else value)
    for x, y in reversed(lines):
        value = sign * y - after * x
        suffix.append(max(suffix[-1], value) if suffix else value)
    result = []
    for q in queries:
        i = bisect_right(ticks, q)
        values = []
        if i:
            values.append(prefix[i - 1] + before * q)
        if i < len(lines):
            values.append(suffix[len(lines) - i - 1] + after * q)
        result.append(sign * max(values))
    return result


def common(rows: Rows, queries: Sequence[int]) -> list[int]:
    """A subinterval present for every exact placement under the v3 assumptions.

    An earlier capture raises the lower endpoint, a later one lowers the upper
    endpoint. Including every observation can only shrink this subinterval.
    """
    sc.validate(rows)
    require(all(number(q) for q in queries), "invalid event grid")
    lower = _extrema([(r.lo, (r.tsf - 25) * 50_000) for r in rows], queries, True)
    upper = _extrema([(r.hi + 1, (r.tsf + 26) * 50_000) for r in rows], queries, False)
    return [max(0, b - a) for a, b in zip(lower, upper, strict=True)]


def coupled(rows: Rows, queries: Sequence[int]) -> list[int]:
    """Lower full width in ps, conditional on joint capture and a rate band.

    See PHASE-BOUND-B14.4B. The triangle inequality lets us minimize the
    two contributions separately around one pivot for every query.
    """
    sc.validate(rows)
    ticks = [r.lo for r in rows]
    result = [51_000_000 - 1_000_039] * len(queries)
    for sign in (1, -1):
        f = [sign * (r.tsf * 1_000_000 - r.soc * 1_000_038) for r in rows]
        before: list[int] = []
        after: list[int] = []
        for i, r in enumerate(rows):
            v = f[i] - 20 * (r.hi + 1) + r.soc
            before.append(min(before[-1], v) if before else v)
        for i in reversed(range(len(rows))):
            r = rows[i]
            v = f[i] + 20 * r.lo - r.soc
            after.append(min(after[-1], v) if after else v)
        for j, q in enumerate(queries):
            require(number(q) and ticks[0] <= q <= rows[-1].hi + 1, "outside segment")
            i = bisect_right(ticks, q) - 1
            pivot = rows[i]
            best = f[i] + 20 * max(0, q - pivot.hi - 1)
            if i:
                best = min(best, before[i - 1] + 20 * q - pivot.soc)
            if i + 1 < len(rows):
                best = min(best, after[len(rows) - i - 2] - 20 * q + pivot.soc)
            result[j] += best
    return [max(0, v) for v in result]


def _phase(
    rows: Rows, segments: list[list[sc.Tag]], shift: int, coupled_bound: bool
) -> dict:
    grid = sc.grid(rows, shift)
    widths = []
    for group in segments:
        if len(group) < 2:
            continue
        left = bisect_right(grid, group[0].hi)
        right = bisect_left(grid, group[-1].lo)
        queries = grid[left:right]
        widths.extend(
            coupled(group, queries)
            if coupled_bound
            else [v * 20 for v in common(group, queries)]
        )
    widths.sort()
    n = len(widths)
    return dict(
        planned=len(grid),
        eligible=n,
        gaps=len(grid) - n,
        empty=widths.count(0),
        at_least_100=sum(w >= 200_000_000 for w in widths),
        median_lower_ns=widths[(n - 1) // 2] // 2000 if n else None,
        p95_lower_ns=widths[(95 * n - 1) // 100] // 2000 if n else None,
    )


def floors(rows: Rows, *, coupled_bound: bool = False) -> dict:
    segments = sc.segments(rows)
    return {
        name: _phase(rows, segments, shift, coupled_bound)
        for name, shift in (("aligned", 0), ("shifted", sc.HZ // 2))
    }


def sweep(rows: Rows) -> dict:
    """Exploratory only. Never used in the historical decision."""
    groups = sc.segments(rows)
    return {
        str(ms): _phase(rows, groups, ms * (sc.HZ // 1000), True)
        for ms in range(0, 1000, 50)
    }


def _station(path: list[int], rows: Rows, x: int) -> F:
    j = min(len(rows) - 1, bisect_right(path, x))
    a, b = path[j - 1], path[j]
    require(a <= x <= b, "outside interpolated history")
    return F(2 * rows[j - 1].tsf + 1, 2) + F(
        (x - a) * (rows[j].tsf - rows[j - 1].tsf), b - a
    )


def witness(rows: Rows, beacons: Sequence[tuple[int, int]], command: bool) -> dict:
    """Keep all host observations fixed and vary only the latent instants."""
    sc.validate(rows)
    require(type(command) is bool, "unknown boundary")
    paths = sc._paths(rows, command)
    if paths is None:
        return dict(feasible=False)
    early, late = paths
    # early is the pointwise earliest feasible trajectory. Its minimum
    # upper slack is attainable as one translation preserving every increment.
    # Even one more ps fails somewhere for every feasible trajectory.
    ceiling = [r.hi * TICK - 5_000_000 for r in rows]
    translation = min(u - a for a, u in zip(early, ceiling, strict=True))
    if translation < 0 or any(
        a + translation > b for a, b in zip(early, late, strict=True)
    ):
        raise ArithmeticError("common translation")
    sample = [b - a for a, b in zip(early, late, strict=True)]
    gaps = []
    for q in sc.grid(rows, 0):
        x = q * TICK
        gaps.append(abs(_station(early, rows, x) - _station(late, rows, x)))
    outside = one = both = late_ms = 0
    for q, advertised in beacons:
        require(number(q) and number(advertised), "invalid cache observation")
        t = q * TICK
        if t < late[0] or t > early[-1]:
            outside += 1
            continue
        # Diagnostic only, even the AP/station equality premise is unverified.
        a, b = sorted(_station(p, rows, t) for p in paths)
        one += int(advertised > a)
        both += int(advertised > b)
        late_ms += int(advertised > b + 1000)
    return dict(
        feasible=True,
        translation_ps=translation,
        sample_above_100=sum(w > 200_000_000 for w in sample),
        samples=len(sample),
        events_above_100=sum(v > 200 for v in gaps),
        events=len(gaps),
        median_floor_ns=floor(sorted(gaps)[(len(gaps) - 1) // 2] * 500)
        if gaps
        else None,
        cached=dict(
            observed=len(beacons),
            outside=outside,
            either_late=one,
            both_late=both,
            both_late_1ms=late_ms,
        ),
    )


def forward(rows: Rows, command: bool) -> list[sc.Span]:
    """Optimistic conditional sensitivity. No lookahead or 5 µs margin.

    Widen the assumed +37…39 ppm rate interval by a full counter unit in
    each direction. The outer hull discards correlations in the quantization.
    """
    require(type(command) is bool and bool(rows), "empty epoch")
    if len(rows) > 1:
        require(len(sc.segments(rows)) == 1, "gap in calibration")
    else:
        sc._check(rows[0])
    result = []
    low = high = 0
    for i, r in enumerate(rows):
        a = (r.command if command else r.lo) * TICK
        b = (r.hi + 1) * TICK
        if i:
            delta = r.soc - rows[i - 1].soc
            a = max(a, low + (delta - 1) * 1_000_037)
            b = min(b, high + (delta + 1) * 1_000_039)
        require(a <= b, "conditional clock conflict")
        low, high = a, b
        result.append((a // TICK, -(-b // TICK)))
    return result


def _settle(rows: Rows, command: bool) -> dict:
    projected: list[sc.Span] = []
    cuts = []
    for group in sc.segments(rows):
        if projected:
            cuts.append(len(projected))
        projected.extend(forward(group, command))
    return {
        k: soc_replay.grid_report(rows, projected, shift, cuts=cuts)
        for k, shift in (("aligned", 0), ("shifted", sc.HZ // 2))
    }


def max_age(p: int) -> int:
    """Last integer ns with 25500 + p*1.0002 + age*0.0002 < 100000."""
    require(number(p) and p * 5001 < 372_500_000, "no strict age")
    return 372_500_000 - p * 5001 - 1


def cadence(delay_ns: int) -> list[dict]:
    require(number(delay_ns), "delay")
    limits = []
    for p in (0, 10_000, 25_000, 40_000, 50_000):
        age = max_age(p)
        limits.append(
            dict(
                placement_ns=p,
                max_age_ns=age,
                instant_period_ns=age,
                nearest_period_ns=age * 2,
                observed_delay_period_ns=max(0, age - delay_ns),
            )
        )
    return limits


def analyze(rows: Rows, beacons: Sequence[tuple[int, int]], delay_ns: int) -> dict:
    return dict(
        cadence=cadence(delay_ns),
        oracle=floors(rows),
        exploratory_shift_ms=sweep(rows),
        coupled_oracle=floors(rows, coupled_bound=True),
        submission=witness(rows, beacons, False),
        command_hypothesis=witness(rows, beacons, True),
        prior_submission=_settle(rows, False),
        prior_command_hypothesis=_settle(rows, True),
    )
