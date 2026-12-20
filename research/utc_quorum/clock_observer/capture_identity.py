"""Conditional TSF and SoC latch histories. Time coordinates are integer ps."""

from __future__ import annotations

from fractions import Fraction as F
from math import ceil
from typing import Sequence

from . import soc_clock as sc
from .application import require

TICK = 100_000
MARGIN = 5_000_000
CACHE = 10_000_000_000
PPM = 10**6
SLOW = 1_000_037
FAST = 1_000_039
Span = tuple[int, int]
Edge = tuple[int, int, int, int]
Zone = tuple[int, int, int, int, int, int]


def delta(a: sc.Tag, b: sc.Tag, rate: int) -> tuple[F, F]:
    """Outer interval for (T_b−S_b)−(T_a−S_a), with the B14.5 allowances."""
    require(type(rate) is int and rate in (100, 200), "unsupported rate")
    dt, ds = b.tsf - a.tsf, b.soc - a.soc
    low = (b.lo - a.hi - 1) * TICK
    high = (b.hi + 1 - a.lo) * TICK
    s0, s1 = max(low, (ds - 1) * SLOW), min(high, (ds + 1) * FAST)
    t0 = max(F(low), F((dt - 26) * 10**12, PPM + rate))
    t1 = min(F(high), F((dt + 26) * 10**12, PPM - rate))
    require(0 < low <= high and s0 <= s1 and t0 <= t1, "inconsistent marginal duration")
    return t0 - s1, t1 - s0


def pair_scan(groups: Sequence[Sequence[sc.Tag]]) -> dict:
    """Check marginal feasibility first. Retain exact fractions for conflicts."""
    total = 0
    conflicts: dict[int, list[dict]] = {100: [], 200: []}
    for rows in groups:
        require(len(sc.segments(rows)) == 1, "cross-epoch pair")
        for i, a in enumerate(rows):
            for j in range(i + 1, len(rows)):
                b = rows[j]
                total += 1
                lo = (b.lo - a.hi - 1) * TICK
                hi = (b.hi + 1 - a.lo) * TICK
                dt, ds = b.tsf - a.tsf, b.soc - a.soc
                x, y = max(lo, (ds - 1) * SLOW), min(hi, (ds + 1) * FAST)
                lower, upper = (dt - 26) * 10**12, (dt + 26) * 10**12
                require(
                    0 < lo
                    and x <= y
                    and lo * (PPM - 100) <= upper
                    and hi * (PPM + 100) >= lower,
                    "single-clock premise already failed",
                )
                # Both marginal ranges intersect the host. Zero skew change is
                # possible iff their intersection is nonempty. Bands are nested.
                for ppm in (100, 200):
                    excess = max(x * (PPM - ppm) - upper, lower - y * (PPM + ppm))
                    if excess <= 0:
                        break
                    low, high = delta(a, b, ppm)
                    gap = max(low, -high)
                    if gap <= 0:
                        raise ArithmeticError("skew sign")
                    conflicts[ppm].append(
                        dict(
                            first=a.seq,
                            last=b.seq,
                            direction="decrease" if high < 0 else "increase",
                            excess_tsf_ps=[excess, PPM],
                            change_ps=[gap.numerator, gap.denominator],
                            symmetric_min_ns=ceil(gap / 2000),
                            one_sided_min_ns=ceil(gap / 1000),
                        )
                    )
    return dict(pairs=total, conflicts={str(k): v for k, v in conflicts.items()})


def _clip(a: int, b: int, c: int, d: int, lower: int, h: int) -> Zone | None:
    """Close a rectangle intersected with lower <= T−S <= h, including ties."""
    lower, h = max(lower, a - d), min(h, b - c)
    if a > b or c > d or lower > h:
        return None
    return max(a, c + lower), min(b, d + h), max(c, a - h), min(d, b - lower), lower, h


def _solve(host: Sequence[Span], edges: Sequence[Edge], k: int) -> list[Span] | None:
    zones = []
    x, y = host[0]
    z = _clip(x, y, x, y, -k, k)
    if z is None:
        return None
    zones.append(z)
    for (lo, hi), (u, v, w, x) in zip(host[1:], edges, strict=True):
        a, b, c, d, lower, h = z
        # Sum with the independent increment rectangle, then clip. The only
        # edge normals are T, S and T−S. Integral edges preserve lattice points.
        z = _clip(
            max(lo, a + u),
            min(hi, b + v),
            max(lo, c + w),
            min(hi, d + x),
            max(-k, lower + u - x),
            min(k, h + v - w),
        )
        if z is None:
            return None
        zones.append(z)
    track: list[Span] = []
    for i in reversed(range(len(zones))):
        a, b, c, d, lower, h = zones[i]
        if track:
            t, s = track[-1]
            u, v, w, x = edges[i]
            z = _clip(
                max(a, t - v), min(b, t - u), max(c, s - x), min(d, s - w), lower, h
            )
            if z is None:
                raise ArithmeticError("missing feasible predecessor")
            a, b, c, d, lower, h = z
        track.append((a, max(c, a - h)))
    track.reverse()
    verify(host, edges, k, track)
    return track


def verify(
    host: Sequence[Span], edges: Sequence[Edge], k: int, track: Sequence[Span]
) -> None:
    for i, ((lo, hi), (t, s)) in enumerate(zip(host, track, strict=True)):
        if not (lo <= t <= hi and lo <= s <= hi and abs(t - s) <= k):
            raise ArithmeticError("invalid placement")
        if i:
            u, v, w, x = edges[i - 1]
            if not (u <= t - track[i - 1][0] <= v and w <= s - track[i - 1][1] <= x):
                raise ArithmeticError("clock step outside model")


def _check(host: Sequence[Span], edges: Sequence[Edge]) -> None:
    require(bool(host) and len(host) == len(edges) + 1, "missing event or increment")
    for seq, size in ((host, 2), (edges, 4)):
        for row in seq:
            require(
                type(row) is tuple
                and len(row) == size
                and all(type(x) is int for x in row)
                and all(a <= b for a, b in zip(row[::2], row[1::2], strict=True)),
                "malformed timing intervals",
            )


def path(host: Sequence[Span], edges: Sequence[Edge], k: int) -> list[Span] | None:
    _check(host, edges)
    require(type(k) is int and k >= 0, "invalid skew")
    return _solve(host, edges, k)


def minimum(host: Sequence[Span], edges: Sequence[Edge]) -> int | None:
    """Smallest uniform symmetric skew budget on this integer lattice."""
    _check(host, edges)
    if _solve(host, edges, 0) is not None:
        return 0
    lo, hi = 0, max(b - a for a, b in host)
    if not hi or _solve(host, edges, hi) is None:
        return None
    while hi - lo > 1:
        m = (lo + hi) // 2
        if _solve(host, edges, m) is None:
            lo = m
        else:
            hi = m
    if _solve(host, edges, hi) is None or _solve(host, edges, hi - 1) is not None:
        raise ArithmeticError("minimum skew boundary")
    return hi


def increments(rows: Sequence[sc.Tag], ppm: int) -> list[Edge]:
    require(type(ppm) is int and ppm in (100, 200), "rate")
    result = []
    for a, b in zip(rows, rows[1:]):
        y = (b.tsf - a.tsf) * 10**12
        ds = b.soc - a.soc
        result.append((-(-y // (PPM + ppm)), y // (PPM - ppm), ds * SLOW, ds * FAST))
    return result


def _earliest(host: Sequence[Span], edges: Sequence[Edge]) -> list[int] | None:
    """Pointwise earliest common path, including future lower constraints."""
    x = [a for a, _ in host]
    for i in reversed(range(len(edges))):
        u, v, w, z = edges[i]
        if max(u, w) > min(v, z):
            return None
        x[i] = max(x[i], x[i + 1] - min(v, z))
    for i, (a, b) in enumerate(host):
        if i:
            u, _, w, _ = edges[i - 1]
            x[i] = max(x[i], x[i - 1] + max(u, w))
        if not a <= x[i] <= b:
            return None
    verify(host, edges, 0, [(q, q) for q in x])
    return x


def witness(rows: Sequence[sc.Tag], command: bool = False) -> dict:
    """Conditional bin-center histories. No coordinates leave this function."""
    require(
        type(command) is bool and len(sc.segments(rows)) == 1,
        "continuous segment required",
    )
    host = [
        ((a.command if command else a.lo) * TICK + MARGIN, a.hi * TICK - MARGIN)
        for a in rows
    ]
    if any(a > b for a, b in host):
        return dict(simultaneous=False, reason="empty interior")
    edges = increments(rows, 200)
    k = minimum(host, edges)
    result = dict(
        simultaneous=k == 0,
        min_skew_100_ps=minimum(host, increments(rows, 100)),
        min_skew_200_ps=k,
    )
    x = _earliest(host, edges)
    if (x is not None) != (k == 0):
        raise ArithmeticError("zero-skew solvers disagree")
    if x is None:
        return result
    # Hold one clock fixed and translate the other in either direction
    # relative to it. Changing only phase origins preserves every increment.
    width = min(hi - t for (_, hi), t in zip(host, x, strict=True))
    for track in ([(t, t + width) for t in x], [(t + width, t) for t in x]):
        verify(host, edges, width, track)
    # Hold every SoC coordinate fixed. Change only the unobserved TSF origin.
    middle = [t + width // 2 for t in x]
    for move in (0, width):
        verify(
            host,
            edges,
            (width + 1) // 2,
            [(t + move, s) for t, s in zip(x, middle, strict=True)],
        )
    # Drop the request-side lower bound deliberately. A reporter could read
    # earlier cached pairs if neither freshness nor absolute origin is known.
    shift = max(t - r.lo * TICK for r, t in zip(rows, x, strict=True)) + CACHE
    stale = [t - shift for t in x]
    count = sum(0 <= v <= r.lo * TICK - CACHE for v, r in zip(stale, rows, strict=True))
    if count == len(rows):
        verify(
            [(0, r.lo * TICK - CACHE) for r in rows], edges, 0, [(q, q) for q in stale]
        )
    return dict(
        **result,
        order_swap_ps=width,
        fixed_soc_twice_radius_ps=width,
        stale_translation_ps=shift,
        stale_before_request=count,
        stale_after_previous_ready=sum(
            v > a.ready * TICK for a, v in zip(rows[:-1], stale[1:], strict=True)
        ),
    )
