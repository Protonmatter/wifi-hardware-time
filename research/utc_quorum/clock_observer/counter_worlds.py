"""B14.14A. Whole-epoch, exact conditional witnesses for reported pairs."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations
from math import ceil, floor

from .clock_closure import number
from .correction_motion import A, B, PS, TICK
from .joint_fit import Point
from .station_handoff import require


@dataclass(frozen=True)
class Knot:
    """Counter values minus half a unit, and the possible time in ps."""

    t: F
    s: F
    lo: int
    hi: int


def realize(points: Sequence[Knot]) -> list[F] | None:
    require(bool(points), "no knots")
    edges = []
    reach: list[tuple[F, F]] = []
    for i, b in enumerate(points):
        left, right = F(b.lo), F(b.hi)
        if i:
            a = points[i - 1]
            dt, ds = b.t - a.t, b.s - a.s
            if dt <= 0 or ds <= 0:
                return None
            lo = max(A * ds, dt * PS / 1_000_200)
            hi = min(B * ds, dt * PS / 999_800)
            if lo > hi:
                return None
            edges.append((lo, hi))
            left = max(left, reach[-1][0] + lo)
            right = min(right, reach[-1][1] + hi)
        if left > right:
            return None
        reach.append((left, right))
    times = [reach[-1][0]]
    for i in reversed(range(len(edges))):
        lo, hi = edges[i]
        times.append(max(reach[i][0], times[-1] - hi))
        if times[-1] > min(reach[i][1], times[-2] - lo):
            raise ArithmeticError("backward witness")
    times.reverse()
    for i, t in enumerate(times):
        p = points[i]
        if not p.lo <= t <= p.hi:
            raise ArithmeticError("unplaced event")
        if i:
            elapsed = t - times[i - 1]
            s, ticks = p.s - points[i - 1].s, p.t - points[i - 1].t
            if not (
                A * s <= elapsed <= B * s
                and 999800 * elapsed <= ticks * PS <= 1000200 * elapsed
            ):
                raise ArithmeticError("clock progression")
    return times


def shifts(points: Sequence[Point]) -> tuple[F, F, F, F]:
    """Range of a one-word apparent offset on a local affine T(S) relation.

    Eliminate the common intercept at each possible slope. All extrema of
    the envelopes, including -offset/slope, are at ends or line switches.
    """
    require(
        len(points) == 5
        and all(
            a.soc + 1 < b.soc and a.tsf < b.tsf and a.hi < b.lo
            for a, b in zip(points, points[1:])
        ),
        "ordered neighborhood",
    )
    c = points[2]
    outside = [points[i] for i in (0, 1, 3, 4)]
    lo, hi = F(999800 * A, PS), F(1000200 * B, PS)
    knots = set()
    for a, b in combinations(outside, 2):
        ds = b.soc - a.soc
        dt = b.tsf - a.tsf
        lo = max(lo, F(dt - 1, ds + 1))
        hi = min(hi, F(dt + 1, ds - 1))
        knots.add(F(dt, ds))
    require(lo <= hi, "outside affine model rejected")
    t_offsets = []
    s_offsets = []
    for m in sorted({lo, hi} | {v for v in knots if lo <= v <= hi}):
        left = max(v.tsf - (v.soc + 1) * m for v in outside)
        right = min(v.tsf + 1 - v.soc * m for v in outside)
        if left > right:
            raise ArithmeticError("intercept elimination")
        for value in (c.tsf - (c.soc + 1) * m - right, c.tsf + 1 - c.soc * m - left):
            t_offsets.append(value)
            s_offsets.append(-value / m)
    return min(t_offsets), max(t_offsets), min(s_offsets), max(s_offsets)


def solve(points: Sequence[Point], i: int, command: int, terminal: int) -> dict:
    """Change the latent values only at the selected center. Every other
    sample in this epoch remains constrained to its original host bracket.
    """
    require(number(i) and 2 <= i < len(points) - 2, "case index")
    a, c, b = points[i - 1 : i + 2]
    require(
        number(command)
        and number(terminal)
        and c.lo <= command < c.hi
        and command <= terminal,
        "case fences",
    )
    tl, th, sl, sh = shifts(points[i - 2 : i + 3])
    m = F(b.tsf - a.tsf, b.soc - a.soc)
    true_t = a.tsf + m * (c.soc - a.soc)
    true_s = a.soc + (c.tsf - a.tsf) / m
    # x at the observed T and y at the observed S.
    dx, dy = true_t - c.tsf, true_s - c.soc
    if dx != -m * dy:
        raise ArithmeticError("counter equivalence")
    original = [Knot(F(p.tsf), F(p.soc), p.lo * TICK, p.hi * TICK) for p in points]
    tests = {}
    for key, (low, high) in {
        "submission": (c.lo, c.hi),
        "command": (command, c.hi),
        "terminal": (c.lo, min(c.hi, terminal + 1)),
    }.items():
        x = Knot(F(c.tsf), true_s, low * TICK, high * TICK)
        y = Knot(true_t, F(c.soc), low * TICK, high * TICK)
        z = Knot(x.t, y.s, x.lo, x.hi)

        def path(inner: list[Knot]) -> list[F] | None:
            return realize([*original[:i], *inner, *original[i + 1 :]])

        both = path([x] if x == y else sorted([x, y], key=lambda r: r.s))
        full = both is not None
        t_possible = full or path([y]) is not None
        s_possible = full or path([x]) is not None
        skew = None
        if both is not None:
            v = both[i + int(x != y)] - both[i]
            skew = round(v if x.s <= y.s else -v)
        tests[key] = dict(
            motion=path([z]) is not None,
            shift_t=t_possible,
            shift_s=s_possible,
            split=full,
            witness_skew_ps=skew,
        )
    return dict(
        windows=tests,
        chord_sign="T_before_S" if dx > 0 else "S_before_T" if dx < 0 else "coincident",
        t_change_ps=round(dx * 10**6),
        s_change_millionths=round(dy * 10**6),
        t_shift_range=[floor(tl * 10**6), ceil(th * 10**6)],
        s_shift_range=[floor(sl * 10**6), ceil(sh * 10**6)],
        chord_duration_ps=[floor(A * abs(dy)), ceil(B * abs(dy))],
    )
