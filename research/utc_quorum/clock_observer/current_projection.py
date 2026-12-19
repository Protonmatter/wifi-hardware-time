"""B14.11A. Current station-time bounds on a 10 MHz grid. No live clock."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from typing import Sequence

from .clock_closure import number
from .station_handoff import require

US = 1_000_000  # picoseconds
HZ = 10_000_000
TICK = 100_000
RATE = 200
SLOW = TICK - 20
FAST = TICK + 20
GROWTH = FAST - SLOW
JUMP = 25 * US
LIMITS = (100, 250, 500, 1000)


@dataclass(frozen=True)
class Anchor:
    lower: int
    upper: int  # already the tick after the report mark
    tsf: int
    age_origin: int | None = None

    def __post_init__(self) -> None:
        require(
            all(number(x) for x in (self.lower, self.upper, self.tsf))
            and self.lower < self.upper
            and (
                self.age_origin is None
                or number(self.age_origin)
                and self.age_origin <= self.lower
            ),
            "anchor bracket",
        )

    def band(self, placement_ns: int | None = None) -> Band:
        twice_low, twice_high = 2 * self.lower, 2 * self.upper
        if placement_ns is not None:
            require(
                number(placement_ns) and placement_ns % 100 == 0,
                "hypothetical placement",
            )
            radius = placement_ns // 100
            mid = self.lower + self.upper
            twice_low, twice_high = mid - 2 * radius, mid + 2 * radius
            require(
                2 * self.lower <= twice_low <= twice_high <= 2 * self.upper,
                "not a refinement",
            )
        # Both slopes are even. A half-tick center therefore remains exact.
        return Band(
            self.tsf * US - JUMP - SLOW * twice_high // 2,
            (self.tsf + 1) * US + JUMP - FAST * twice_low // 2,
        )


@dataclass(frozen=True)
class Band:
    low: int
    high: int

    def merge(self, x: Anchor) -> Band:
        # Continuous capture time. A crossed interval cannot restart tracking.
        if max(F(x.lower), F(x.tsf * US - self.high, FAST)) > min(
            F(x.upper), F((x.tsf + 1) * US - self.low, SLOW)
        ):
            raise ValueError("incompatible capture")
        b = x.band()
        return Band(max(self.low, b.low), min(self.high, b.high))

    def values(self, t: int) -> tuple[int, int]:
        low, high = self.low + SLOW * t, self.high + FAST * t
        require(number(t) and low <= high, "invalid projection")
        return low, high

    def width(self, t: int) -> int:
        a, b = self.values(t)
        return b - a

    def integer_radius(self, t: int) -> int:
        lo, hi = self.values(t)
        point = (lo + hi + US) // (2 * US) * US
        return max(point - lo, hi - point)


@dataclass(frozen=True)
class Witness:
    """Possible last capture times with all values at bin centers and no past step."""

    start: F
    end: F
    tsf: int

    @classmethod
    def first(cls, x: Anchor) -> Witness:
        return cls(F(x.lower), F(x.upper), x.tsf)

    def extend(self, x: Anchor) -> Witness | None:
        diff = (x.tsf - self.tsf) * US
        if diff <= 0:
            return None
        lo = max(F(x.lower), self.start + F(diff, FAST))
        hi = min(F(x.upper), self.end + F(diff, SLOW))
        return Witness(lo, hi, x.tsf) if lo <= hi else None

    def extremes(self, t: int) -> tuple[F, F]:
        require(number(t) and t >= self.end, "early witness query")
        center = F((2 * self.tsf + 1) * US, 2)
        return center + SLOW * (t - self.end), center + FAST * (t - self.start)


def floor_sum(n: int, m: int, a: int, b: int) -> int:
    """Sum floor((a*i+b)/m), i=0..n-1. Euclidean reduction, signed offsets."""
    require(n >= 0 and m > 0, "floor sum")
    result = 0
    while True:
        q, a = divmod(a, m)
        result += q * n * (n - 1) // 2
        q, b = divmod(b, m)
        result += q * n
        y = a * n + b
        if y < m:
            return result
        n, b = divmod(y, m)
        a, m = m, a


def below(width: int, limit: int, n: int) -> int:
    """Count ticks with width + k*GROWTH strictly below limit."""
    return min(n, max(0, (limit - width + GROWTH - 1) // GROWTH))


def support(band: Band, t: int, end: int, limit_us: int) -> tuple[int, int, int]:
    """Exact midpoint, nearest whole microsecond, and uniform half-µs guard."""
    require(
        number(t) and number(end) and t <= end and number(limit_us) and limit_us > 0,
        "support",
    )
    n = end - t
    width = band.width(t)
    cap = 2 * limit_us * US
    mid = below(width, cap, n)
    guard = below(width, cap - US, n)
    # In the uncertain strip there is at most one integer strictly between
    # high - limit and low + limit. Count it even if validity flickers.
    lo, hi = band.values(t + guard)
    length = mid - guard
    exact = (
        guard
        + length * (2 * limit_us - 1)
        - floor_sum(length, US, -SLOW, -lo)
        - floor_sum(length, US, FAST, hi)
    )
    if not guard <= exact <= mid:
        raise ArithmeticError("rounding coverage")
    return mid, exact, guard


@dataclass(frozen=True)
class Update:
    at: int
    sample: Anchor | None  # None revokes at an observable boundary

    def __post_init__(self) -> None:
        require(
            number(self.at) and (self.sample is None or self.sample.upper <= self.at),
            "update precedes physical window",
        )


@dataclass(frozen=True)
class Span:
    start: int
    stop: int
    sample: Anchor
    band: Band
    witness: Witness | None
    epoch: int


def sweep(
    start: int, end: int, updates: Sequence[Update], ttl: int = 3 * HZ
) -> tuple[list[Span], dict]:
    """Event-driven, no backdating. An observed reset clears a latched conflict."""
    require(
        number(start) and number(end) and start < end and number(ttl) and ttl > 0,
        "session",
    )
    spans: list[Span] = []
    active: Band | None = None
    last: Anchor | None = None
    witness: Witness | None = None
    cursor = start
    cut = start
    failed = False
    changes = []
    expiries = conflicts = revokes = stale = lost_witness = 0
    epoch = 0
    previous_upper = start

    def emit(until: int) -> None:
        if active is None or last is None or cursor >= min(cut, until):
            return
        stop = min(cut, until)
        if witness is not None:
            low, high = witness.extremes(cursor)
            a, b = active.values(cursor)
            if low != a + JUMP + US // 2 or high != b - JUMP - US // 2:
                raise ArithmeticError("center witness disagreement")
        spans.append(Span(cursor, stop, last, active, witness, epoch))

    for event in updates:
        t = event.at
        require(cursor <= t < end, "availability order")
        emit(t)
        cursor = t
        if active is not None and t >= cut:
            active = last = witness = None
            expiries += 1
        x = event.sample
        if x is None:
            revokes += 1
            failed = False
            active = last = witness = None
            continue
        origin = x.lower if x.age_origin is None else x.age_origin
        require(previous_upper <= origin, "overlapping anchors")
        previous_upper = x.upper
        if failed:
            continue
        if t >= origin + ttl:
            stale += 1
            active = last = witness = None
            continue
        if active is None:
            epoch += 1
            active = x.band()
            witness = Witness.first(x)
        else:
            old = active
            try:
                active = old.merge(x)
            except ValueError:
                failed = True
                conflicts += 1
                active = last = witness = None
                continue
            changes.append(old.width(t) - active.width(t))
            if witness is not None:
                witness = witness.extend(x)
                lost_witness += int(witness is None)
        last = x
        cut = origin + ttl
    emit(end)
    if active is not None and cut < end:
        expiries += 1
    if any(change < 0 for change in changes):
        raise ArithmeticError("broader after update")
    return spans, dict(
        expiries=expiries,
        revocations=revokes,
        conflicts=conflicts,
        expired_on_arrival=stale,
        witness_losses=lost_witness,
        matched_updates=len(changes),
        tightened=sum(v > 0 for v in changes),
        total_width_reduction_ps=sum(changes),
    )


def coverage(
    spans: Sequence[Span],
    start: int,
    end: int,
    *,
    latest: bool = False,
    placement_ns: int | None = None,
) -> dict:
    require(start < end and (latest or placement_ns is None), "coverage settings")
    counts = {
        str(k): dict(
            midpoint=0,
            integer=0,
            guard=0,
            impossible_no_jump=0,
            impossible_one_future_step=0,
        )
        for k in LIMITS
    }
    cursor = start
    exposed = witnessed = 0
    for v in spans:
        t, z = v.start, v.stop
        require(cursor <= t < z <= end and v.sample.upper <= t, "overlapping exposure")
        cursor = z
        n = z - t
        exposed += n
        band = v.sample.band(placement_ns) if latest else v.band
        proof = v.witness is not None and not latest
        if proof:
            witnessed += n
        for k in LIMITS:
            c = counts[str(k)]
            mid, integer, guard = support(band, t, z, k)
            c["midpoint"] += mid
            c["integer"] += integer
            c["guard"] += guard
            if proof:
                # A late query may also permit one signed step after the last
                # sample. No new step on the tick of window closure itself.
                cap = 2 * k * US
                width = v.band.width(t)
                base = n - below(width, cap + 2 * JUMP + US, n)
                skip = int(t == v.sample.upper)
                step = n - max(skip, below(width, cap + US, n))
                c["impossible_no_jump"] += base
                c["impossible_one_future_step"] += max(base, step)
    for c in counts.values():
        c["unresolved"] = exposed - c["midpoint"] - c["impossible_one_future_step"]
        if c["unresolved"] < 0:
            raise ArithmeticError("conflicting upper and lower bounds")
    return dict(
        total=end - start,
        exposed=exposed,
        unavailable=end - start - exposed,
        witness_ticks=witnessed,
        thresholds=counts,
    )


def evaluate(
    start: int, end: int, updates: Sequence[Update], ttl: int = 3 * HZ
) -> dict:
    spans, changes = sweep(start, end, updates, ttl)
    return dict(**changes, **coverage(spans, start, end))
