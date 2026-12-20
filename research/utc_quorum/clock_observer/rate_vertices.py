"""Retrospective relaxation from witnessed pair inequalities. No causal use."""

from __future__ import annotations
from fractions import Fraction
from collections.abc import Sequence
from itertools import combinations
from typing import TYPE_CHECKING

from .progression import PPM, UNIT, TICK, Point, elapsed
from .station_handoff import require

if TYPE_CHECKING:
    from .station_holdover import Use

Line = tuple[int, int]
Vertex = tuple[int, int, int]


def vertices(lines: Sequence[Line]) -> list[Vertex]:
    """Return the lower frontier corners as (rate, J, common denominator)."""
    require(all(type(n) is int and type(d) is int and d > 0 for n, d in lines), "slope")
    active = sorted({(n, d) for n, d in lines if n > 0} | {(0, 0)})

    def price(r: Fraction) -> Fraction:
        return max(Fraction(n) - r * d for n, d in active)

    candidates = {Fraction(0)}
    for (a, b), (c, d) in combinations(active, 2):
        if b == d:
            continue
        rate = Fraction(a - c, b - d)
        if rate > 0 and a - rate * b == price(rate):
            candidates.add(rate)
    return [
        (r.numerator, int(price(r) * r.denominator), r.denominator)
        for r in sorted(candidates)
    ]


def ticks(data: Sequence[Use], points: Sequence[Vertex]) -> dict[str, int]:
    """Union of strict prefixes, permitting an independent choice per sample."""
    require(bool(points), "no vertices")
    require(
        all(type(v) is int and v >= 0 for point in points for v in point)
        and all(d > 0 for _, _, d in points),
        "invalid rational vertex",
    )
    prior = 0
    for use in data:
        require(prior <= use.ready < use.stop, "overlapping opportunities")
        prior = use.stop
    result = {}
    for cap in (100, 250, 500):
        total = 0
        for x in data:
            remaining = (cap * UNIT - UNIT // 2) - x.p * PPM
            best = x.ready
            for r, j, d in points:
                margin = remaining * d - j
                if margin <= 0:
                    continue
                until = x.stop if r == 0 else x.origin + 1 + (margin - 1) // (r * TICK)
                best = max(best, min(until, x.stop))
                if best == x.stop:
                    break
            total += best - x.ready
        result[str(cap)] = total
    return result


def oracle(
    epochs: Sequence[Sequence[Point]],
    mode: str,
    trial: Sequence[dict],
    source: dict[str, list[Use]],
) -> dict:
    lines = set()
    for test in trial:
        for item in test["groups"].values():
            w = item["witness"]
            if not w:
                continue
            epoch, i, k = w
            a, b = epochs[epoch - 1][i - 1], epochs[epoch - 1][k - 1]
            lo, hi = elapsed(a, b, mode)
            delta = b.tsf - a.tsf
            lines.add(((delta - 1) * UNIT - hi * PPM, hi))
            lines.add((lo * PPM - (delta + 1) * UNIT, lo))
    for test in trial:
        if max([0] + [n - test["rate"] * d for n, d in lines]) != test["need"]:
            raise ArithmeticError("supporting inequality")
    points = vertices(sorted(lines))
    values = {k: ticks(x, points) for k, x in source.items()}
    if any(
        z["ticks"] > values[k][target]
        for t in trial
        for k, exp in t["exposure"].items()
        for target, z in exp.items()
    ):
        raise ArithmeticError("grid exceeds ceiling")
    return dict(
        positive_lines=[list(t) for t in sorted(lines) if t[0] > 0],
        vertices=[list(t) for t in points],
        ticks=values,
    )
