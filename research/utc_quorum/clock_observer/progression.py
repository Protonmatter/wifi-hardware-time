"""Station progression, B14.16A. Integer interval constraints, no clock access."""

from __future__ import annotations
from bisect import bisect_left, bisect_right
from collections import deque
from collections.abc import Sequence

from .clock_closure import number
from .current_projection import HZ, TICK, US
from .joint_fit import Fit, Point, Policy, Envelope
from .station_handoff import require

PPM = 10**6
UNIT = 10**12  # 1 us in the pair inequality, after multiplying ps by 10^6
A, B = 1_000_037, 1_000_039
RATES = (0, 25, 50, 75, 100, 125, 150, 200)
MODES = ("host", "simultaneous", "either3", "skew10")
GROUPS = ("short", "middle", "long", "straddle")


def elapsed(a: Point, b: Point, mode: str) -> tuple[int, int]:
    require(mode in MODES and a.hi < b.lo, "elapsed order")
    low = (b.lo - a.hi) * TICK
    high = (b.hi - a.lo) * TICK
    if mode != "host":
        ds = b.soc - a.soc
        bins = 7 if mode == "either3" else 1
        swing = 20 * US if mode == "skew10" else 0
        low = max(low, (ds - bins) * A - swing)
        high = min(high, (ds + bins) * B + swing)
    require(low <= high, "contradictory elapsed limits")
    return low, high


def required(a: Point, b: Point, r: int, mode: str) -> int:
    require(number(r) and r <= 10000, "rate")
    lo, hi = elapsed(a, b, mode)
    d = b.tsf - a.tsf
    return max(0, (d - 1) * UNIT - hi * (PPM + r), lo * (PPM - r) - (d + 1) * UNIT)


class Law(Fit):
    """Reuse the original exact closure. Keep all its historical defaults intact."""

    def __init__(
        self, r: int, jump: int, mode: str, *, soc_ps: tuple[int, int] = (A, B)
    ):
        require(number(jump) and mode in MODES, "law")
        skew = (
            None
            if mode == "host"
            else ((-10000, 10000) if mode == "skew10" else (0, 0))
        )
        super().__init__(Policy(r, skew, soc_ps))
        # For host alone the decoupled S interval must never cut host times.
        # Even at 1 ps/count, 2^90 covers every 64-bit host tick difference.
        self.slack = (
            jump + 1,
            (1 << 90) if mode == "host" else 7 if mode == "either3" else 1,
        )
        self.jump = jump

    def bound(self, q: int) -> Envelope:
        require(
            not self.failed
            and self.last is not None
            and number(q)
            and self.last.hi <= q,
            "unavailable projection",
        )
        t = q * self.tick
        scale = self.denom * PPM
        return Envelope(
            (t - self.dist[0][1]) * (PPM - self.rate) - self.jump * US * scale,
            (t + self.dist[1][0]) * (PPM + self.rate) + (self.jump + 1) * US * scale,
            scale,
            TICK * self.denom * self.rate,
        )


class _Max:
    """Exact range maxima for a family of advancing [begin,end) windows."""

    def __init__(self) -> None:
        self.next = 0
        self.q: deque[tuple[int, int]] = deque()

    def best(
        self, values: list[tuple[int, ...]], col: int, begin: int, end: int
    ) -> tuple[int, int]:
        q = self.q
        while q and q[0][1] < begin:
            q.popleft()
        for i in range(max(begin, self.next), end):
            v = values[i][col]
            while q and q[-1][0] < v:
                q.pop()
            q.append((v, i))
        self.next = end
        return q[0]


def pairs(rows: Sequence[Point], r: int, mode: str) -> dict:
    """Each signed lower bound splits into an earlier and a later term.

    Maximize the host and counter terms separately. This evaluates every pair
    without materializing the quadratic list. Keep exact weighted disjoint sums.
    """
    require(bool(rows) and number(r) and r <= 10000 and mode in MODES, "sweep input")
    left = [x.lo for x in rows]
    right = [x.hi for x in rows]
    fast = PPM + r
    slow = PPM - r
    bins = 7 if mode == "either3" else 1
    swing = 20 * US if mode == "skew10" else 0
    dims = 2 if mode == "host" else 4
    stats: dict[str, dict] = {k: dict(n=0, need=0, witness=None) for k in GROUPS}
    # For each new right endpoint the cuts move only forward. There are
    # two disjoint straddle regions, one around each duration threshold.
    queues = [[_Max() for _ in range(dims)] for _ in range(5)]
    weighted: list[int] = []
    values: list[tuple[int, ...]] = []
    total = 0
    for j, x in enumerate(rows):
        require(x.hi - x.lo < 2 * HZ, "oversized host window")
        if j:
            prev = rows[j - 1]
            require(
                prev.tsf < x.tsf and prev.soc < x.soc and prev.hi < x.lo,
                "unordered observations",
            )
        t = x.tsf * UNIT
        start = (
            -t + fast * x.lo * TICK,
            t - slow * x.hi * TICK,
            -t + fast * x.soc * B,
            t - slow * x.soc * A,
        )
        finish = (
            t - UNIT - fast * x.hi * TICK,
            -t - UNIT + slow * x.lo * TICK,
            t - UNIT - fast * ((x.soc + bins) * B + swing),
            -t - UNIT + slow * ((x.soc - bins) * A - swing),
        )
        borders = (
            0,
            bisect_right(right, x.lo - 60 * HZ, 0, j),
            bisect_right(left, x.hi - 60 * HZ, 0, j),
            bisect_left(right, x.lo - 2 * HZ, 0, j),
            bisect_left(left, x.hi - 2 * HZ, 0, j),
            j,
        )
        for idx, label in enumerate(
            ("long", "straddle", "middle", "straddle", "short")
        ):
            lo, hi = borders[idx : idx + 2]
            require(lo <= hi, "threshold order")
            if lo == hi:
                continue
            group = stats[label]
            group["n"] += hi - lo
            for col, queue in enumerate(queues[idx]):
                mark, i = queue.best(values, col, lo, hi)
                delta = mark + finish[col]
                if delta > group["need"]:
                    group.update(need=delta, witness=[i + 1, j + 1])
        if j:
            total = max(total, max(weighted[k] + finish[k] for k in range(dims)))
        values.append(start)
        for k in range(dims):
            v = start[k] + total
            if j:
                weighted[k] = max(weighted[k], v)
            else:
                weighted.append(v)
    top = max(stats.values(), key=lambda v: v["need"])
    if sum(g["n"] for g in stats.values()) != len(rows) * (len(rows) - 1) // 2:
        raise ArithmeticError("pair denominator")
    for group in stats.values():
        if group["witness"]:
            i, j = group["witness"]
            if required(rows[i - 1], rows[j - 1], r, mode) != group["need"]:
                raise ArithmeticError("pair certificate")
    return dict(need=top["need"], witness=top["witness"], groups=stats, variation=total)


def feasible(epochs: Sequence[Sequence[Point]], r: int, jump: int, mode: str) -> bool:
    require(bool(epochs) and all(epochs), "empty fit")
    for rows in epochs:
        solver = Law(r, jump, mode)
        for x in rows:
            if not solver.advance(x):
                return False
    return True


def min_jump(epochs: Sequence[Sequence[Point]], r: int, mode: str, lower: int) -> int:
    """Lower is a certified pair result in scaled units."""
    lo = (lower + UNIT - 1) // UNIT
    if feasible(epochs, r, lo, mode):
        return lo
    hi = lo + 1
    while not feasible(epochs, r, hi, mode):
        require(hi < 10**6, "unresolved or inconsistent S")
        hi = lo + 2 * (hi - lo)
    while hi - lo > 1:
        mid = (hi + lo) // 2
        if feasible(epochs, r, mid, mode):
            hi = mid
        else:
            lo = mid
    return hi


def min_rate(epochs: Sequence[Sequence[Point]], jump: int, mode: str) -> int | None:
    lo, hi = -1, 200
    if not feasible(epochs, hi, jump, mode):
        return None
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if feasible(epochs, mid, jump, mode):
            hi = mid
        else:
            lo = mid
    return hi


def frontier(epochs: Sequence[Sequence[Point]], r: int, mode: str) -> dict:
    require(bool(epochs), "missing epochs")
    sweep = [pairs(rows, r, mode) for rows in epochs]
    groups = {}
    for name in GROUPS:
        items = [v["groups"][name] for v in sweep]
        idx = max(range(len(items)), key=lambda k: items[k]["need"])
        w = items[idx]["witness"]
        groups[name] = dict(
            n=sum(v["n"] for v in items),
            need=items[idx]["need"],
            witness=[idx + 1, *w] if w else None,
        )
    lower = max(v["need"] for v in sweep)
    return dict(
        rate=r,
        groups=groups,
        need=lower,
        variation=sum(v["variation"] for v in sweep),
        joint_us=min_jump(epochs, r, mode, lower),
    )
