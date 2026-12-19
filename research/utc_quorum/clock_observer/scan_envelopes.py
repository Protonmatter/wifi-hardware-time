"""B14.10A. Conditional projections of scan-era clock histories. No device I/O."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from heapq import heappop, heappush
from typing import Sequence

from . import source_discrimination as sd
from .clock_closure import FAST, PPM, SLOW, TICK, number
from .station_handoff import require

AS = 10**12  # attoseconds per microsecond
RATE = 200
STEP = 25
Interval = tuple[F, F]


def ratio(x: F) -> list[int]:
    return [x.numerator, x.denominator]


def endpoints(band: Interval) -> list[list[int]]:
    return [ratio(x) for x in band]


class Projection:
    """Feasible potentials allow exact nonnegative shortest paths, in ps."""

    def __init__(self, n: int, edges: Sequence[sd.Edge]):
        self.edges = tuple(edges)
        path = sd.path(n, self.edges)
        if path is None:
            raise ValueError("infeasible time constraints")
        self.p = path + [0]
        self.graph: list[list[tuple[int, int]]] = [[] for _ in self.p]
        self.reverse: list[list[tuple[int, int]]] = [[] for _ in self.p]
        for i, j, lo, hi in edges:
            for a, b, w in ((i, j, hi), (j, i, -lo)):
                c = w + self.p[a] - self.p[b]
                if c < 0:
                    raise ArithmeticError("negative reduced edge")
                self.graph[a].append((b, c))
                self.reverse[b].append((a, c))

    def extremum(self, base: int, upper: bool) -> list[int]:
        """Attain all max (or all min) h[j]-h[base] together, origin restored."""
        require(
            number(base) and base < len(self.p) and type(upper) is bool,
            "projection base",
        )
        graph = self.graph if upper else self.reverse
        dist = [-1] * len(self.p)
        dist[base] = 0
        queue = [(0, base)]
        while queue:
            d, i = heappop(queue)
            if d != dist[i]:
                continue
            for j, c in graph[i]:
                if dist[j] < 0 or d + c < dist[j]:
                    dist[j] = d + c
                    heappush(queue, (d + c, j))
        if min(dist) < 0:
            raise ArithmeticError("unreachable node")
        direction = 1 if upper else -1
        values = [
            p + direction * (d - dist[-1]) for p, d in zip(self.p, dist, strict=True)
        ]
        if values[-1] or any(
            not a <= values[j] - values[i] <= b for i, j, a, b in self.edges
        ):
            raise ArithmeticError("invalid extremal history")
        return values

    def interval(self, i: int, j: int) -> sd.Band:
        require(number(j) and j < len(self.p), "projection target")
        low = self.extremum(i, False)
        high = self.extremum(i, True)
        return low[j] - low[i], high[j] - high[i]


def constraints(
    rows: Sequence[sd.Point],
    alternate: frozenset[int],
    outer: bool,
    with_alternate: bool,
) -> tuple[int, list[sd.Edge]]:
    """Three nodes per observation, including two running SoC constraints."""
    sd.check_constants()
    n = len(rows)
    require(
        2 <= n <= 2666
        and type(outer) is type(with_alternate) is bool
        and rows[0].lo is not None
        and rows[-1].lo is not None
        and all(number(i) and 0 < i < n - 1 and rows[i].lo is None for i in alternate),
        "invalid segment",
    )
    sd.ordered([x.at for x in rows])
    b = int(outer)
    origin = 3 * n
    edges: list[sd.Edge] = []
    last: dict[bool, int] = {}
    for i, r in enumerate(rows):
        t = 3 * i
        edges.extend(
            [
                (origin, t, 0 if r.lo is None else r.lo * TICK, (r.at + 1) * TICK),
                (t, t + 1, 0, b * SLOW),
                (t, t + 2, 0, b * FAST),
            ]
        )
        if i:
            ds = r.soc - rows[i - 1].soc
            require(ds > 1, "SoC discontinuity")
            # x - slow*S is nondecreasing, z - fast*S nonincreasing.
            # h <= x <= h+b*slow and h <= z <= h+b*fast. The other
            # two limits below are redundant finite bounds for sd.path.
            edges.extend(
                [
                    (t - 2, t + 1, ds * SLOW, (ds + b) * FAST + b * SLOW),
                    (t - 1, t + 2, -b * FAST, ds * FAST),
                ]
            )
        alt = i in alternate
        if alt in last and (not alt or with_alternate):
            j = last[alt]
            dt = r.tsf - rows[j].tsf
            require(dt > STEP + b, "invalid increment")
            x, y = (dt - STEP - b) * AS, (dt + STEP + b) * AS
            low = x // (PPM + RATE) if outer else -(-x // (PPM + RATE))
            high = -(-y // (PPM - RATE)) if outer else y // (PPM - RATE)
            edges.append((3 * j, t, low, high))
        last[alt] = i
    return origin, edges


@dataclass(frozen=True)
class Secant:
    dt: int
    duration: sd.Band
    direct: sd.Band
    outer: bool

    def __post_init__(self) -> None:
        require(
            type(self.outer) is bool
            and number(self.dt)
            and self.dt > STEP + 1
            and all(type(t) is int for t in (*self.direct, *self.duration))
            and 0
            < self.direct[0]
            <= self.duration[0]
            <= self.duration[1]
            <= self.direct[1],
            "invalid projection",
        )

    def increment(self, jump: int) -> sd.Band:
        require(type(jump) is int and jump in (0, STEP), "step allowance")
        margin = jump + int(self.outer)
        return self.dt - margin, self.dt + margin

    def rate(self, jump: int, direct: bool = False) -> Interval:
        lo, hi = self.increment(jump)
        a, b = self.direct if direct else self.duration
        return F(lo * AS, b) - PPM, F(hi * AS, a) - PPM

    def summary(self) -> dict:
        return dict(
            duration_ps=self.duration,
            direct_ps=self.direct,
            delta_t_us=self.dt,
            rates={
                str(j): dict(
                    projected_ppm=endpoints(self.rate(j)),
                    direct_ppm=endpoints(self.rate(j, True)),
                    intersects_ppm={
                        str(r): self.rate(j)[0] <= r and self.rate(j)[1] >= -r
                        for r in (100, 200)
                    },
                )
                for j in (0, STEP)
            },
        )


def common(values: Sequence[Secant], jump: int) -> dict:
    """Minimum extra absolute TSF difference budget for intersecting slope hulls."""
    require(
        len(values) >= 2 and len({v.outer for v in values}) == 1, "incomparable secants"
    )
    lo = max(v.rate(jump)[0] for v in values)
    hi = min(v.rate(jump)[1] for v in values)
    # After adding d microseconds, each lower slope must be <= each upper.
    needed = max(
        F(0),
        max(
            F(
                a.increment(jump)[0] * b.duration[0]
                - b.increment(jump)[1] * a.duration[1],
                a.duration[1] + b.duration[0],
            )
            for a in values
            for b in values
        ),
    )
    if (lo <= hi) != (needed == 0):
        raise ArithmeticError("hull disagreement")
    return dict(
        intersects=lo <= hi,
        lower_ppm=ratio(lo),
        upper_ppm=ratio(hi),
        extra_per_interval_us=ratio(needed),
        gap_ppm=ratio(max(F(0), lo - hi)),
    )


def ordinary(left: int, right: int, x: int, y: int, outer: bool) -> Interval:
    """Bound ordinary clock at the inserted instant. Use one total step budget.

    Values use attoseconds. Relative to the two independent reachable bands,
    the sum of absolute distances may not exceed J. Thus two copies of J
    cannot be allocated to the shared endpoint.
    """
    require(
        all(number(v) for v in (left, right, x, y))
        and left < right
        and min(x, y) > 0
        and type(outer) is bool,
        "invalid phase endpoints",
    )
    half = int(outer) * AS // 2
    a = left * AS + x * (PPM - RATE) - half
    b = left * AS + x * (PPM + RATE) + half
    c = right * AS - y * (PPM + RATE) - half
    d = right * AS - y * (PPM - RATE) + half
    step = STEP * AS
    if max(a - d, c - b) > step:
        raise ValueError("no ordinary baseline")
    low = max(F(a - step), F(c - step), F(a + c - step, 2))
    high = min(F(b + step), F(d + step), F(b + d + step, 2))
    for z in (low, high):
        if max(F(0), a - z, z - b) + max(F(0), c - z, z - d) > step:
            raise ArithmeticError("overdrawn step")
    return low, high


def phase(graph: Projection, rows: Sequence[sd.Point], i: int, outer: bool) -> Interval:
    """Assumes a single isolated alternate point between ordinary neighbors."""
    require(0 < i < len(rows) - 1, "unbracketed phase")
    prev, next_row = rows[i - 1], rows[i + 1]

    # From i, maximizing both neighbor times minimizes x and maximizes y.
    # This minimizes both baseline bounds. The reverse gives their maxima.
    def estimate(upper: bool) -> F:
        h = graph.extremum(3 * i, upper)
        x = h[3 * i] - h[3 * (i - 1)]
        y = h[3 * (i + 1)] - h[3 * i]
        bounds = ordinary(prev.tsf, next_row.tsf, x, y, outer)
        return bounds[0 if upper else 1]

    target = rows[i].tsf * AS
    half = int(outer) * AS // 2
    return (target - half - estimate(False)) / AS, (target + half - estimate(True)) / AS


def analyze(
    rows: Sequence[sd.Point], first: frozenset[int], outer: bool
) -> tuple[dict, Secant | None]:
    require(
        1 <= len(first) <= 2 and all(i - 1 not in first for i in first),
        "unexpected alternate pattern",
    )
    unrestricted = Projection(*constraints(rows, first, outer, False))
    secant = None
    if len(first) == 2:
        i, j = sorted(first)
        ds = rows[j].soc - rows[i].soc
        duration = unrestricted.interval(3 * i, 3 * j)
        direct = ((ds - int(outer)) * SLOW, (ds + int(outer)) * FAST)
        secant = Secant(rows[j].tsf - rows[i].tsf, duration, direct, outer)
    graph = Projection(*constraints(rows, first, outer, True))
    phases = [phase(graph, rows, k, outer) for k in sorted(first)]
    ages = []
    for k in sorted(first):
        lo, hi = graph.interval(3 * len(rows), 3 * k)
        ages.append([(rows[k].at + 1) * TICK - hi, (rows[k].at + 1) * TICK - lo])
    if any(a > b for a, b in phases):
        raise ArithmeticError("phase order")
    spread = max(F(0), max(a for a, b in phases) - min(b for a, b in phases))
    return dict(
        phase_us=[endpoints(p) for p in phases],
        upper_log_minus_time_ps=ages,
        minimum_phase_change_us=ratio(spread) if secant else None,
        secant=None if secant is None else secant.summary(),
    ), secant


@dataclass(frozen=True)
class Snapshot:
    """Hypothetical independently witnessed tuple at a bounded event."""

    event: sd.Band
    available: int
    effective: sd.Band
    expires: int
    source: str
    epoch: int
    generation: int
    selector: tuple[int, int]
    global_ps: sd.Band
    by_bank: tuple[sd.Band, sd.Band, sd.Band, sd.Band]
    bias_ps: sd.Band
    provenance: str = "independent"
    complete: bool = True


def _separated(a: sd.Band, b: sd.Band) -> bool:
    return a[1] < b[0] or b[1] < a[0]


def _valid(s: Snapshot, now: int) -> bool:
    return (
        type(s.complete) is bool
        and s.complete
        and s.provenance == "independent"
        and type(s.source) is str
        and bool(s.source.strip())
        and len(s.selector) == len(s.event) == len(s.effective) == 2
        and all(type(v) is int and v in (0, 1) for v in s.selector)
        and all(
            number(v)
            for v in (
                *s.event,
                *s.effective,
                s.epoch,
                s.generation,
                s.available,
                s.expires,
                now,
            )
        )
        and s.effective[0]
        <= s.effective[1]
        <= s.event[0]
        <= s.event[1]
        <= s.available
        <= now
        and s.event[1] < s.expires
        and len(s.by_bank) == 4
        and all(
            len(x) == 2 and type(x[0]) is type(x[1]) is int and x[0] <= x[1]
            for x in (s.global_ps, s.bias_ps, *s.by_bank)
        )
    )


def transition(a: Snapshot, b: Snapshot, now: int) -> dict:
    """Keep all detected changes. Overlap is compatibility, not equality."""
    if not (
        _valid(a, now)
        and _valid(b, now)
        and a.source == b.source
        and a.epoch == b.epoch
        and a.event[1] < b.event[0]
        and a.generation <= b.generation
        and a.expires <= b.effective[0]
    ):
        return dict(resolved=False)

    def total(s: Snapshot) -> tuple[int, int]:
        items = (s.global_ps, s.by_bank[2 * s.selector[0] + s.selector[1]], s.bias_ps)
        return sum(t[0] for t in items), sum(t[1] for t in items)

    return dict(
        resolved=True,
        mac_changed=a.selector[0] != b.selector[0],
        bank_changed=a.selector[1] != b.selector[1],
        generation_changed=a.generation != b.generation,
        global_changed=_separated(a.global_ps, b.global_ps),
        bank_offsets_changed=[
            _separated(u, v) for u, v in zip(a.by_bank, b.by_bank, strict=True)
        ],
        bias_changed=_separated(a.bias_ps, b.bias_ps),
        total_changed=_separated(total(a), total(b)),
    )
