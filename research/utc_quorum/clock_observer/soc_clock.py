"""B14.3 exact SoC/QPC constraints and alternative capture histories."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil, floor
from typing import Sequence

from .application import number, require

HZ = 10_000_000
Vertex = tuple[F, F]
Span = tuple[int, int]


@dataclass(frozen=True)
class Tag:
    seq: int
    lo: int
    hi: int
    ready: int
    command: int
    tsf: int
    soc: int

    @property
    def window(self) -> Span:
        return self.lo, self.hi + 1


def _check(r: Tag) -> None:
    require(
        isinstance(r, Tag)
        and all(number(n) for n in vars(r).values())
        and r.seq > 0
        and r.lo <= r.command <= r.hi < r.ready,
        "invalid tag",
    )


def validate(rows: Sequence[Tag]) -> None:
    require(len(rows) >= 2, "two or more clock pairs required")
    for i, r in enumerate(rows):
        _check(r)
        if i:
            p = rows[i - 1]
            require(
                p.seq < r.seq
                and p.ready < r.lo
                and p.hi + 1 < r.lo
                and p.tsf < r.tsf
                and p.soc + 1 < r.soc,
                "clock or receipt discontinuity",
            )


def segments(rows: Sequence[Tag]) -> list[list[Tag]]:
    validate(rows)
    groups: list[list[Tag]] = []
    for i, r in enumerate(rows):
        if not i or r.seq != rows[i - 1].seq + 1 or r.lo - rows[i - 1].lo > 3 * HZ:
            groups.append([])
        groups[-1].append(r)
    return groups


def grid(rows: Sequence[Tag], shift: int) -> range:
    require(number(shift) and shift < HZ, "grid phase")
    return range(rows[0].hi + 1 + shift, rows[-1].lo, HZ)


class Incompatible(ValueError):
    """No common rate and origin under the stated constraints."""


def _clip(poly: tuple[Vertex, ...], x: int, y: int, sign: int) -> tuple[Vertex, ...]:
    # Clip by sign*(a*x + b - y) >= 0, retaining points and line segments.
    output = []
    a, b = poly[-1]
    prior = sign * (a * x + b - y)
    for c, d in poly:
        value = sign * (c * x + d - y)
        if prior * value < 0:
            f = prior / (prior - value)
            output.append((a + (c - a) * f, b + (d - b) * f))
        if value >= 0:
            output.append((c, d))
        a, b, prior = c, d, value
    if not output:
        raise Incompatible("no common affine clock")
    return tuple(dict.fromkeys(output))


@dataclass(frozen=True)
class Region:
    vertices: tuple[Vertex, ...]

    @property
    def rates(self) -> tuple[F, F]:
        return min(self.vertices)[0], max(self.vertices)[0]

    def add(self, soc: int, lo: int, hi: int) -> Region:
        vertices = _clip(self.vertices, soc + 1, lo, 1)
        return Region(_clip(vertices, soc, hi, -1))

    def project(self, soc: int) -> tuple[F, F]:
        require(number(soc), "counter value")
        return (
            min(a * soc + b for a, b in self.vertices),
            max(a * (soc + 1) + b for a, b in self.vertices),
        )

    def narrow(self, r: Tag, pad: int = 0) -> Span:
        require(number(pad), "placement allowance")
        low, high = self.project(r.soc)
        low = max(low - pad, F(r.lo))
        high = min(high + pad, F(r.hi + 1))
        if low > high:
            raise Incompatible("tag outside calibrated projection")
        return floor(low), ceil(high)


class Calibration:
    """Incremental feasibility, storing at most one seed and an exact polygon."""

    def __init__(self, allowance: int = 0):
        require(number(allowance), "negative or invalid model allowance")
        self.allowance = allowance
        self.last: Tag | None = None
        self.region: Region | None = None

    def observe(self, r: Tag) -> None:
        _check(r)
        extra = self.allowance
        lower, u = r.window
        if self.last is not None:
            p = self.last
            validate((p, r))
            region = self.region
            if region is None:
                # Every compatible slope must allow both first windows.
                d = r.soc - p.soc
                a = F(lower - p.hi - 1 - 2 * extra, d + 1)
                b = F(u - p.lo + 2 * extra, d - 1)
                require(0 < a <= b, "seed windows overlap")
                low = F(p.lo - extra) - b * (p.soc + 1)
                high = F(p.hi + 1 + extra) - a * p.soc
                region = Region(((a, low), (b, low), (b, high), (a, high)))
                region = region.add(p.soc, p.lo - extra, p.hi + 1 + extra)
            self.region = region.add(r.soc, lower - extra, u + extra)
        self.last = r


def fit(rows: Sequence[Tag], allowance: int = 0) -> Region:
    state = Calibration(allowance)
    for r in rows:
        state.observe(r)
    if state.region is None:
        raise ValueError("short calibration")
    return state.region


def nominal_gap(rows: Sequence[Tag]) -> int:
    validate(rows)
    return max(
        0,
        max(r.lo - 10 * (r.soc + 1) for r in rows)
        - min(r.hi + 1 - 10 * r.soc for r in rows),
    )


def prefix(rows: Sequence[Tag]) -> list[Span]:
    """Translate each arriving tag using only the preceding calibration."""
    state = Calibration()
    windows = []
    for r in rows:
        windows.append(state.region.narrow(r) if state.region else r.window)
        state.observe(r)
    return windows


def _paths(rows: Sequence[Tag], command: bool) -> tuple[list[int], list[int]] | None:
    # Integer picoseconds, measured counters at bin centers. Require each
    # adjacent displacement to satisfy BOTH rate ranges without phase jumps.
    lo = [(r.command if command else r.lo) * 100_000 + 5_000_000 for r in rows]
    hi = [r.hi * 100_000 - 5_000_000 for r in rows]
    if any(x > y for x, y in zip(lo, hi)):
        return None
    edges = []
    for i, (p, r) in enumerate(zip(rows, rows[1:])):
        ds = r.soc - p.soc
        dt = (r.tsf - p.tsf) * 10**12
        low = max(ds * 1_000_037, -(-dt // 1_000_200))
        high = min(ds * 1_000_039, dt // 999_800)
        if low > high:
            return None
        edges.append((low, high))
        lo[i + 1] = max(lo[i + 1], lo[i] + low)
        hi[i + 1] = min(hi[i + 1], hi[i] + high)
        if lo[i + 1] > hi[i + 1]:
            return None
    for i in reversed(range(len(edges))):
        low, high = edges[i]
        lo[i] = max(lo[i], lo[i + 1] - high)
        hi[i] = min(hi[i], hi[i + 1] - low)
    for path in (lo, hi):
        for i, (a, b) in enumerate(zip(path, path[1:])):
            if not edges[i][0] <= b - a <= edges[i][1]:
                raise ArithmeticError("inconsistent extremal history")
        for t, r in zip(path, rows, strict=True):
            start = r.command if command else r.lo
            if not start * 100_000 + 5_000_000 <= t <= r.hi * 100_000 - 5_000_000:
                raise ArithmeticError("history outside observation")
    return lo, hi


def ambiguity(rows: Sequence[Tag], command: bool) -> dict:
    validate(rows)
    require(type(command) is bool, "boundary choice")
    paths = _paths(rows, command)
    if paths is None:
        return dict(feasible=False, events=0, above_100=0, median_floor_ns=None)

    def tsf(path: list[int], q: int) -> F:
        j = bisect_right(path, q)
        a, b = path[j - 1], path[j]
        first = rows[j - 1].tsf
        # The shared half-unit quantization offset cancels.
        return first + F((q - a) * (rows[j].tsf - first), b - a)

    gaps = sorted(
        abs(tsf(paths[0], t * 100_000) - tsf(paths[1], t * 100_000))
        for t in grid(rows, 0)
    )
    return dict(
        feasible=True,
        events=len(gaps),
        above_100=sum(v > 200 for v in gaps),
        median_floor_ns=floor(500 * gaps[(len(gaps) - 1) // 2]) if gaps else None,
    )
