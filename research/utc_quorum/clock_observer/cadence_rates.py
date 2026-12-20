"""B14.5 necessary rate tests. Passing never authenticates a physical clock."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from fractions import Fraction as F
from math import ceil, floor
from typing import Sequence

from . import soc_clock as sc, station_cadence as c
from .application import require

PPT = 10**12
ALLOW = 26_000_000  # ps, one full TSF bin plus a 25 us pairwise step
BANDS = tuple(sorted(c.RATES))


def _constraints(group: Sequence[sc.Tag], joint: bool) -> tuple[F, F, list[int]]:
    """Extremal necessary fractional rates and rejected-pair counts.

    Compare ratios by integer cross products. Build Fractions only at the end.
    The histogram tracks the first sufficient integer ppm per pair.
    """
    lo_n, lo_d = -1, 1
    hi_n, hi_d = 2**100, 1
    hist = [0] * (len(BANDS) + 1)
    for i, a in enumerate(group):
        for j in range(i + 1, len(group)):
            b = group[j]
            shortest = (b.lo - a.hi - 1) * 100_000
            longest = (b.hi + 1 - a.lo) * 100_000
            if joint:
                ds = b.soc - a.soc
                shortest = max(shortest, (ds - 1) * 1_000_037)
                longest = min(longest, (ds + 1) * 1_000_039)
                require(
                    shortest <= longest, "incompatible simultaneous counter duration"
                )
            y = (b.tsf - a.tsf) * 10**6
            low = y - ALLOW - longest
            high = y + ALLOW - shortest
            if (i == 0 and j == 1) or low * lo_d > lo_n * longest:
                lo_n, lo_d = low, longest
            if (i == 0 and j == 1) or high * hi_d < hi_n * shortest:
                hi_n, hi_d = high, shortest
            if low > 0:
                ppm = (low * c.PPM + longest - 1) // longest
            elif high < 0:
                ppm = (-high * c.PPM + shortest - 1) // shortest
            else:
                ppm = 0
            hist[bisect_left(BANDS, ppm)] += 1
    return F(lo_n, lo_d), F(hi_n, hi_d), hist


def _result(groups: list[list[sc.Tag]], joint: bool) -> dict:
    evidence = [_constraints(g, joint) for g in groups if len(g) > 1]
    bins = (
        [sum(z) for z in zip(*(e[2] for e in evidence))]
        if evidence
        else [0] * (len(BANDS) + 1)
    )
    lower = max((e[0] for e in evidence), default=F(0))
    upper = min((e[1] for e in evidence), default=F(0))
    centered = max(F(0), (lower - upper) / 2)
    segment = max((max(F(0), (a - b) / 2) for a, b, _ in evidence), default=F(0))
    return dict(
        pairs=sum(bins),
        max_lower_ppt=floor(lower * PPT) if evidence else None,
        min_upper_ppt=ceil(upper * PPT) if evidence else None,
        nominal_min_ppt=ceil(max(F(0), lower, -upper) * PPT) if evidence else None,
        centered_min_ppt=ceil(centered * PPT) if evidence else None,
        per_segment_min_ppt=ceil(segment * PPT) if evidence else None,
        excluded={str(rate): sum(bins[i + 1 :]) for i, rate in enumerate(BANDS)},
    )


def assess(rows: Sequence[sc.Tag]) -> dict:
    groups = sc.segments(rows)
    return dict(
        segments=[len(g) for g in groups],
        host=_result(groups, False),
        simultaneous=_result(groups, True),
    )


def generated(hz: int, truth_ppm: int, assumed_ppm: int) -> dict:
    """One second of generated integer TSF. Check the entire inter-tag span.

    At each scheduled tag, use its quantization-bin center. The signed residual
    is affine on that gap. Its absolute value minus the radius is convex, so
    a violation anywhere implies a violation at an endpoint.
    """
    require(
        type(truth_ppm) is int
        and abs(truth_ppm) < c.PPM
        and type(assumed_ppm) is int
        and 0 < assumed_ppm < c.PPM,
        "bad synthetic rate",
    )
    c.tick(0, hz)
    outside = peak = 0
    for i in range(hz):
        a, b = c.tick(i, hz), c.tick(i + 1, hz)
        # Millionths of a ns throughout. Never substitute generated truth in a fit.
        phase = a * c.TICK_NS * (c.PPM + truth_ppm)
        tag = phase // 10**9
        first = phase - (tag * 10**9 + 500 * c.PPM)
        d = (b - a - 1) * c.TICK_NS
        last = first + d * truth_ppm
        excess = max(
            abs(first) - c.FIXED_NS * c.PPM,
            abs(last) - c.FIXED_NS * c.PPM - d * assumed_ppm,
        )
        outside += int(excess > 0)
        peak = max(peak, abs(first), abs(last))
    return dict(
        hz=hz,
        truth_ppm=truth_ppm,
        assumed_ppm=assumed_ppm,
        generated=hz,
        outside=outside,
        max_abs_ns=-(-peak // c.PPM),
    )


def separation(
    rows: Sequence[sc.Tag], paths: tuple[list[int], list[int]], q: int
) -> tuple[int, bool]:
    """Compare two exact interpolants. The shared half-unit bin offset cancels."""

    def at(path: list[int]) -> tuple[int, int]:
        j = bisect_right(path, q)
        require(0 < j < len(path), "missing interpolation bracket")
        span = path[j] - path[j - 1]
        base = rows[j - 1].tsf
        return base * span + (q - path[j - 1]) * (rows[j].tsf - base), span

    left, d = at(paths[0])
    right, e = at(paths[1])
    diff = abs(left * e - right * d)
    return (500 * diff) // (d * e), diff > 200 * d * e


def interpolate(rows: Sequence[sc.Tag]) -> list[dict]:
    """Two possible histories per continuous segment. No imputed tag is evidence."""
    groups = sc.segments(rows)
    first = rows[0].hi + 1
    paths = [(g, sc._paths(g, False)) for g in groups if len(g) > 1]
    reports = []
    for hz in c.FREQUENCIES:

        def index(tick: int) -> int:
            return ((tick - first) * hz + c.HZ - 1) // c.HZ

        count = index(rows[-1].lo)
        above = missing = 0
        floors = []
        for group, pair in paths:
            start = index(group[0].hi + 1)
            stop = index(group[-1].lo)
            if not pair:
                missing += stop - start
                continue
            for k in range(start, stop):
                q = (first + c.tick(k, hz)) * 100_000
                lower, conflict = separation(group, pair, q)
                floors.append(lower)
                above += int(conflict)
        floors.sort()
        n = len(floors)
        reports.append(
            dict(
                hz=hz,
                planned=count,
                generated=n,
                infeasible=missing,
                gap_events=count - n - missing,
                above_200us=above,
                median_floor_ns=floors[(n - 1) // 2] if n else None,
            )
        )
    return reports
