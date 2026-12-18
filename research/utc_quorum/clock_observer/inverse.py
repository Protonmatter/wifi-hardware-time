"""Inverse of a conditional station-clock envelope. Coordinates stay in exact QPC ticks."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
import math

from .station import Tsf

JUMP = 25
SLOW = 999_800
FAST = 1_000_200
STALE = 3
NS = 1_000_000_000


def _natural(*values: int) -> None:
    if any(type(v) is not int or not 0 <= v < 2**64 for v in values):
        raise ValueError("invalid counter, sequence or TSF")


@dataclass(frozen=True)
class Epoch:
    hz: int
    first: int
    end: int

    def __post_init__(self) -> None:
        _natural(self.hz, self.first, self.end)
        if not self.hz or self.end <= self.first:
            raise ValueError("bad station epoch")


@dataclass(frozen=True)
class Event:
    tsf_us: int
    receipt: int
    sequence: int  # Held-out sequence, or next sequence in a synthetic gap.
    synthetic: bool = False

    def __post_init__(self) -> None:
        _natural(self.tsf_us, self.receipt, self.sequence)
        if type(self.synthetic) is not bool or self.sequence < 1:
            raise ValueError("bad event identity")


@dataclass(frozen=True)
class Result:
    state: str
    lo: F = F(0)
    hi: F = F(0)
    at: int = 0

    def metrics(self, hz: int) -> tuple[int, int, int]:
        """Outward half-span, lower and upper possible lag in ns."""
        if self.state != "available" or type(hz) is not int or hz <= 0:
            raise ValueError("no available inverse")
        span = math.ceil(self.hi * NS / hz) - math.floor(self.lo * NS / hz)
        return (
            (span + 1) // 2,
            max(0, math.floor((self.at - self.hi) * NS / hz)),
            math.ceil((self.at - self.lo) * NS / hz),
        )


def inverse(s: Tsf, e: int, hz: int) -> tuple[F, F]:
    _natural(s.sequence, s.tsf_us, s.lower_qpc, s.upper_qpc, s.available_qpc, e, hz)
    if not hz or not s.lower_qpc <= s.upper_qpc < s.available_qpc:
        raise ValueError("invalid sample or counter")
    left = e - s.tsf_us - 1 - JUMP
    right = e + 1 - s.tsf_us + JUMP
    return (
        s.lower_qpc + F(left * hz, FAST if left >= 0 else SLOW),
        s.upper_qpc + 1 + F(right * hz, SLOW if right >= 0 else FAST),
    )


def limit(t: Epoch, lo: F, hi: F, at: int) -> Result:
    _natural(at)
    if lo > hi:
        return Result("inconsistent")
    if lo < t.first or hi > t.end or not t.first <= at <= t.end:
        return Result("outside")
    if lo > at:
        return Result("future")
    if at - lo > STALE * t.hz:
        return Result("late")
    return Result("available", lo, hi, at)


def _compatible(t: Epoch, event: Event, earlier: Tsf, later: Tsf, x: F) -> bool:
    """Both samples must admit the same event value, not merely the same tick.

    On a strict bracket each side is affine. Endpoint feasibility therefore
    implies feasibility throughout this interval for these inequalities.
    """
    ea = x - earlier.upper_qpc - 1
    eb = x - earlier.lower_qpc
    la = x - later.upper_qpc - 1
    lb = x - later.lower_qpc
    low = max(
        F(event.tsf_us),
        earlier.tsf_us - JUMP + ea * SLOW / t.hz,
        later.tsf_us - JUMP + la * FAST / t.hz,
    )
    high = min(
        F(event.tsf_us + 1),
        earlier.tsf_us + 1 + JUMP + eb * FAST / t.hz,
        later.tsf_us + 1 + JUMP + lb * SLOW / t.hz,
    )
    return low <= high


def _belongs(t: Epoch, s: Tsf) -> bool:
    return t.first <= s.lower_qpc <= s.upper_qpc < s.available_qpc <= t.end


def immediate(t: Epoch, e: Event, a: Tsf | None) -> Result:
    """Fixed predecessor only. The held-out QPC bracket is absent from this interface."""
    if a is None or a.sequence != e.sequence - 1:
        return Result("missing_sequence")
    if not t.first <= e.receipt <= t.end:
        return Result("outside")
    if a.available_qpc > e.receipt:
        return Result("pending")
    if not _belongs(t, a):
        return Result("outside")
    if e.tsf_us - a.tsf_us <= 1 + JUMP:
        return Result("ambiguous")
    lo, hi = inverse(a, e.tsf_us, t.hz)
    if lo <= a.upper_qpc + 1:
        return Result("ambiguous")
    if hi - a.lower_qpc > STALE * t.hz:
        return Result("stale_gap")
    return limit(t, lo, hi, e.receipt)


def settled(t: Epoch, e: Event, a: Tsf | None, b: Tsf | None) -> Result:
    """First possible publication for the prescribed adjacent pair, without a search."""
    if (
        a is None
        or b is None
        or a.sequence != e.sequence - 1
        or b.sequence != e.sequence + int(not e.synthetic)
    ):
        return Result("missing_sequence")
    if not t.first <= e.receipt <= t.end or not _belongs(t, a) or not _belongs(t, b):
        return Result("outside")
    if b.lower_qpc <= a.upper_qpc + 1:
        return Result("inconsistent")
    if b.lower_qpc - (a.upper_qpc + 1) > STALE * t.hz:
        return Result("stale_gap")
    if min(e.tsf_us - a.tsf_us, b.tsf_us - e.tsf_us) <= JUMP + 1:
        return Result("ambiguous")
    # A single allowed pairwise phase jump must also cover the two
    # supporting samples. A -> event -> B cannot spend it twice.
    earliest, latest = inverse(a, b.tsf_us, t.hz)
    if earliest > b.upper_qpc + 1 or latest < b.lower_qpc:
        return Result("inconsistent")
    l0, u0 = inverse(a, e.tsf_us, t.hz)
    l1, u1 = inverse(b, e.tsf_us, t.hz)
    lo, hi = max(l0, l1), min(u0, u1)
    if lo > hi or lo > e.receipt:
        return Result("inconsistent")
    if not a.upper_qpc + 1 < lo <= hi < b.lower_qpc:
        return Result("ambiguous")
    if not all(_compatible(t, e, a, b, x) for x in (lo, hi)):
        return Result("inconsistent")
    return limit(t, lo, hi, max(e.receipt, a.available_qpc, b.available_qpc))
