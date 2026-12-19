"""Empirical local wall-minus-QPC movement with causal adjustment samples.

Time coordinates use ns or twice-ns (q2). Integrated quantities use integer
femtoseconds as a calculation unit, not a statement of physical resolution.
The only approximation introduced by accumulation is enclosed at each step.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from statistics import median
from typing import Sequence

NS = 1_000_000_000
SCALE = 1_000_000
VERSION = "wht/local-adjustment-v1"


@dataclass(frozen=True)
class Policy:
    stale_ns: int = NS
    step_ns: int = 5_000_000
    max_bracket_ns: int = 250_000
    suspend_ns: int = 100_000_000

    def __post_init__(self) -> None:
        if any(type(v) is not int or v <= 0 for v in vars(self).values()):
            raise ValueError("positive integer policy values required")


@dataclass(frozen=True)
class Observation:
    slot: int
    reads: tuple[tuple[int, int, int], ...]  # QPC before, QPC after, precise wall
    begin: int  # immediately before adjustment call
    available: int  # immediately after return
    adjusted: int
    nominal: int
    disabled: bool
    power: str
    unbiased: int  # awake time in ns
    error: int
    cpu_permille: int | None

    @property
    def best(self) -> tuple[int, int, int]:
        return min(self.reads, key=lambda r: r[1] - r[0])

    @property
    def q2(self) -> int:
        a, b, _ = self.best
        return a + b

    @property
    def ratio(self) -> Fraction:
        return Fraction(self.nominal, self.adjusted)

    @property
    def half_fs(self) -> int:
        a, b, _ = self.best
        return (b - a) * (SCALE // 2)

    def validate(self) -> None:
        if not self.reads or len(self.reads) > 32 or any(len(r) != 3 for r in self.reads):
            raise ValueError("invalid wall brackets")
        nums = (
            self.slot,
            self.begin,
            self.available,
            self.adjusted,
            self.nominal,
            self.unbiased,
            self.error,
            *(v for r in self.reads for v in r),
        )
        if any(type(v) is not int or not 0 <= v < 2**64 for v in nums):
            raise ValueError("invalid counter, slot or frequency")
        if type(self.disabled) is not bool or self.power not in ("ac", "battery", "unknown"):
            raise ValueError("invalid flags")
        if self.cpu_permille is not None and (
            type(self.cpu_permille) is not int or not 0 <= self.cpu_permille <= 1000
        ):
            raise ValueError("invalid CPU reading")
        last = 0
        for a, b, _ in self.reads:
            if not last <= a <= b:
                raise ValueError("QPC reversed within sample")
            last = b
        if not last <= self.begin <= self.available:
            raise ValueError("inverted availability")


@dataclass(frozen=True)
class Point:
    slot: int
    epoch: int
    state: str
    reason: str
    q2: int
    available_ns: int
    expiry_ns: int
    observed_fs: int | None = None
    predicted_fs: int | None = None
    residual_fs: int | None = None
    low_fs: int | None = None
    high_fs: int | None = None
    break_ns: int | None = None


def _ceil(n: Fraction) -> int:
    return -(-n.numerator // n.denominator)


class Model:
    """One observer per collection. Only the previous reading predicts the next interval."""

    def __init__(self, policy: Policy = Policy()):
        self.policy = policy
        self.epoch = 0
        self._slot = -1
        self._prev: Observation | None = None
        self._initial: Observation | None = None
        self._previous_ratio = Fraction(1)
        self._prediction = 0
        self._lower = 0
        self._upper = 0
        self._bracket = 0

    def predict(self, q_ns: int) -> int | None:
        """Cumulative predicted movement in fs at an as-of time. Never backfill predictions."""
        prev = self._prev
        if prev is None or not prev.available <= q_ns <= prev.best[0] + self.policy.stale_ns:
            return None
        return self._prediction + round((prev.ratio - 1) * (2 * q_ns - prev.q2) * (SCALE // 2))

    def _invalid(self, s: Observation) -> str:
        if s.error:
            return "adjustment_error"
        if s.disabled:
            return "adjustment_disabled"
        if not s.adjusted or not s.nominal:
            return "frequency_invalid"
        if s.best[1] - s.best[0] > self.policy.max_bracket_ns:
            return "read_stall"
        if s.available - s.best[0] >= self.policy.stale_ns:
            return "availability_late"
        if s.power == "unknown":
            return "power_unknown"
        return ""

    def _boundary(self, a: Observation, b: Observation) -> tuple[str, int | None]:
        if b.best[0] <= a.best[0] or b.available <= a.available:
            return "counter_reversed", None
        if a.available >= b.reads[0][0]:
            return "availability_overlap", None
        awake = b.unbiased - a.unbiased
        dq = (b.q2 - a.q2) * (SCALE // 2)
        if awake < 0 or abs(dq - awake * SCALE) > self.policy.suspend_ns * SCALE:
            return "suspend_gap", None
        if a.power != b.power:
            return "power_change", None
        if b.best[1] - a.best[0] > self.policy.stale_ns:
            return "stale", None
        if b.slot > a.slot + 1:
            return "missed_slot", None
        wall = b.best[2] - a.best[2]
        excess = wall * SCALE - a.ratio * dq
        if wall <= 0:
            return "wall_reversed", round(excess / SCALE)
        if abs(excess) > self.policy.step_ns * SCALE + a.ratio * (a.half_fs + b.half_fs):
            return "wall_step", round(excess / SCALE)
        return "", None

    def push(self, s: Observation) -> Point:
        s.validate()
        if s.slot <= self._slot:
            raise ValueError("repeated or reversed slot")
        self._slot = s.slot
        bad = self._invalid(s)
        if bad:
            self._prev = self._initial = None
            return Point(s.slot, self.epoch, "invalid", bad, s.q2, s.available, s.available)
        a = self._prev
        expiry = s.best[0] + self.policy.stale_ns
        reason, change = self._boundary(a, s) if a else ("start" if not self.epoch else "reacquire", None)
        if reason or a is None:
            self.epoch += 1
            self._initial = self._prev = s
            self._lower = self._upper = self._prediction = self._bracket = 0
            self._previous_ratio = s.ratio
            return Point(
                s.slot, self.epoch, "anchor", reason, s.q2, s.available, expiry, 0, 0, 0, 0, 0, change
            )
        first = self._initial
        if first is None:
            raise RuntimeError("missing epoch origin")
        f = a.ratio
        step = (f - 1) * ((s.q2 - a.q2) * (SCALE // 2))
        self._prediction += round(step)
        self._lower += step.numerator // step.denominator
        self._upper += _ceil(step)
        # Shared interior endpoints have coefficient f_i - f_(i-1).
        # Rounding each positive contribution upward avoids a growing exact denominator.
        if a is first:
            self._bracket = _ceil(f * a.half_fs)
        else:
            self._bracket += _ceil(abs(f - self._previous_ratio) * a.half_fs)
        half = self._bracket + _ceil(f * s.half_fs)
        actual = (s.best[2] - first.best[2]) * SCALE - (s.q2 - first.q2) * (SCALE // 2)
        self._previous_ratio = f
        self._prev = s
        return Point(
            s.slot,
            self.epoch,
            "tracking",
            "",
            s.q2,
            s.available,
            expiry,
            actual,
            self._prediction,
            actual - self._prediction,
            actual - self._upper - half,
            actual - self._lower + half,
        )


def summary(points: Sequence[Point]) -> dict:
    values = sorted(abs(p.residual_fs) for p in points if p.state == "tracking" and p.residual_fs is not None)
    limits = [
        max(abs(p.low_fs), abs(p.high_fs))
        for p in points
        if p.state == "tracking" and p.low_fs is not None and p.high_fs is not None
    ]
    return dict(
        points=len(points),
        tracked=len(values),
        epochs=sum(p.state == "anchor" for p in points),
        breaks=dict(Counter(p.reason for p in points if p.reason and p.reason != "start")),
        median_abs_us=median(values) / 10**9 if values else None,
        max_abs_us=values[-1] / 10**9 if values else None,
        bracket_max_us=max(limits) / 10**9 if limits else None,
        campaign_pass=False,
    )
