"""Offline continuous piecewise clock histories on verified native epochs.

Use local coordinates for intercepts. Switch projections are exact absolute
QPC nanoseconds for internal comparisons. No capture or network interfaces.
"""

from __future__ import annotations

from collections.abc import Sequence, Set
from dataclasses import dataclass, field
from fractions import Fraction as F

from .model import NS, Observation

Band = tuple[F, F]


@dataclass(frozen=True)
class Fit:
    status: str
    # One marginal intercept per group. Adjacent entries can share a segment.
    intercepts: tuple[Band, ...] = ()
    switches: dict[int, Band] = field(default_factory=dict)


def intersect(a: Band, b: Band | None) -> Band:
    return a if b is None else (max(a[0], b[0]), min(a[1], b[1]))


def _plus(a: Band, b: Band) -> Band:
    return a[0] + b[0], a[1] + b[1]


def _minus(a: Band, b: Band) -> Band:
    return a[0] - b[1], a[1] - b[0]


def project(boxes: Sequence[Band | None], steps: Sequence[Band]) -> tuple[list[Band], list[Band]] | None:
    """Solve a chain of intercept and adjacent difference constraints.

    A missing box is an entirely withheld internal segment. The forward
    pass uses only constraints through i. The backward pass uses constraints
    from i onward. Hence every feasible difference between a left prefix
    and right suffix can be extended to an actual full path.
    """
    if not boxes or len(steps) + 1 != len(boxes) or boxes[0] is None or boxes[-1] is None:
        raise ValueError("need anchored ends and one step per pair")
    if any(x is not None and x[0] > x[1] for x in [*boxes, *steps]):
        return None
    left = [boxes[0]]
    for step, box in zip(steps, boxes[1:], strict=True):
        value = intersect(_plus(left[-1], step), box)
        if value[0] > value[1]:
            return None
        left.append(value)
    right = [boxes[-1]]
    for step, box in zip(reversed(steps), reversed(boxes[:-1]), strict=True):
        right.append(intersect(_minus(right[-1], step), box))
    right.reverse()
    marginals = [intersect(a, b) for a, b in zip(left, right, strict=True)]
    # Subtracting the two marginal projections alone loses their coupling.
    diffs = [intersect(_minus(right[i + 1], left[i]), d) for i, d in enumerate(steps)]
    return marginals, diffs


def wall_band(row: Observation, origin: Observation, epsilon: int) -> Band:
    """Intersect the seven (or other supplied) read placements for one group."""
    x0, _, w0 = origin.reads[0]
    f = row.ratio
    return (
        max(w - w0 - epsilon - f * (b - x0) for a, b, w in row.reads),
        min(w - w0 + epsilon - f * (a - x0) for a, b, w in row.reads),
    )


def fit(rows: Sequence[Observation], epsilon: int = 0, *, omit: Set[int] = frozenset()) -> Fit:
    """Fit groups already admitted to one v1 epoch. Omit wall values only."""
    if type(epsilon) is not int or epsilon < 0 or not rows:
        raise ValueError("unsupported read allowance or empty epoch")
    if any(type(i) is not int or not 0 < i < len(rows) - 1 for i in omit):
        raise ValueError("only internal groups may be withheld")
    boxes: list[Band | None] = [None]
    edges: list[Band] = []
    transitions: list[tuple[int, F]] = []
    group = []
    for i, r in enumerate(rows):
        r.validate()
        if r.error or r.disabled or not r.adjusted or not r.nominal or r.power == "unknown":
            raise ValueError("invalid adjustment")
        if i:
            a = rows[i - 1]
            if (
                a.slot + 1 != r.slot
                or a.available >= r.reads[0][0]
                or a.power != r.power
                or r.best[1] - a.best[0] > NS
            ):
                raise ValueError("discontinuous observations")
            delta = a.ratio - r.ratio
            if delta:
                start = rows[0].reads[0][0]
                lo, hi = delta * (a.available - start), delta * (r.reads[0][0] - start)
                transitions.append((i, delta))
                edges.append((min(lo, hi), max(lo, hi)))
                boxes.append(None)
        group.append(len(boxes) - 1)
        if i not in omit:
            box = intersect(wall_band(r, rows[0], epsilon), boxes[-1])
            if box[0] > box[1]:
                return Fit("inconsistent_reads")
            boxes[-1] = box
    result = project(boxes, edges)
    if result is None:
        return Fit("inconsistent_switches")
    bands, diffs = result
    switches = {}
    for (i, delta), (low, high) in zip(transitions, diffs, strict=True):
        lo, hi = low / delta, high / delta
        x0 = rows[0].reads[0][0]
        switches[i] = (x0 + min(lo, hi), x0 + max(lo, hi))
    return Fit("feasible", tuple(bands[index] for index in group), switches)
