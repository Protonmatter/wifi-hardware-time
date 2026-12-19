"""B5 local observation deadlines. A rate return never erases past error."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
import math

from verification.transition_trial import Query
from .model import Model, NS, Observation
from .polling import MS, Schedule

BUDGET_NS = 5_000
RATE_PPM = 100
ALLOW_NS = 100
RESERVE_NS = MS
MIN_NS = 5 * MS
PPM = 1_000_000


def placement(row: Observation, epsilon: int = ALLOW_NS, *, single: bool = False) -> tuple[F, F] | None:
    """Wall ns relative to the retained read, evaluated at that read's midpoint."""
    if type(epsilon) is not int or epsilon < 0:
        raise ValueError("invalid allowance")
    if row.disabled or row.error or not row.nominal or not row.adjusted:
        return None
    reads = (row.best,) if single else row.reads
    q2 = row.q2
    wall = row.best[2]
    num = row.nominal
    den = 2 * row.adjusted
    lo = max((w - wall - epsilon) * den + (q2 - 2 * b) * num for a, b, w in reads)
    hi = min((w - wall + epsilon) * den + (q2 - 2 * a) * num for a, b, w in reads)
    if hi < lo:
        return None
    return F(lo, den), F(hi, den)


def usable(q: Query) -> bool:
    return bool(
        not (q.disabled or q.error)
        and q.nominal > 0
        and q.adjusted > 0
        and 0 <= q.available - q.begin <= 5 * MS
    )


@dataclass(frozen=True)
class Interval:
    elapsed: int
    supported: int
    unavailable: int
    breached: bool
    excess_ns: int | None


class Budget:
    """Track the error allowance since the latest valid seven-read anchor.

    Two independent quantities drive the next call. The B4 phase detector
    supplies a maximum wait. A time-to-budget calculation can shorten it.
    Coverage credit stops at the safety deadline regardless of scheduling.
    """

    def __init__(self, limit: int = BUDGET_NS, ppm: int = RATE_PPM):
        if any(type(n) is not int or n <= 0 for n in (limit, ppm)):
            raise ValueError("positive integer budget and rate required")
        self.limit = limit
        self.ppm = ppm
        self.phase = Schedule("adaptive")
        self.native = Model()
        self.prev: Query | None = None
        self.used: int | None = None
        self.until: int | None = None
        self.due: int | None = None
        self.clipped = False
        self.limited = False

    def observe(self, q: Query, row: Observation | None = None) -> Interval:
        """Called after q returns. Supply row only for its corresponding native post-read."""
        p = self.prev
        if q.begin > q.available or (p and p.available > q.begin):
            raise ValueError("counter reversed")
        if row is not None and (
            q.guard is not None
            or (q.begin, q.available, q.adjusted, q.nominal, q.disabled, q.error)
            != (row.begin, row.available, row.adjusted, row.nominal, row.disabled, row.error)
        ):
            raise ValueError("post does not match group")
        good = usable(q)
        self.phase.observe(q.available, q.nominal, q.adjusted, good)
        elapsed = 0 if p is None else q.available - p.available
        supported = 0
        unknown = elapsed
        excess = None
        jump = False
        delta = 0
        if p is not None and good and usable(p):
            delta = abs(q.nominal * p.adjusted - p.nominal * q.adjusted)
            den = q.adjusted * p.adjusted
            jump = delta * PPM > self.ppm * den
            if self.used is not None and self.until is not None and not jump:
                unknown = 0
                supported = max(0, min(q.available, self.until) - p.available)
                age = q.available - p.begin
                exposure = self.used + (age * self.ppm + PPM - 1) // PPM
                excess = max(0, exposure - self.limit)
                # An earlier switch could have affected the entire query-to-return span.
                self.used += (delta * age + den - 1) // den
        if not good or jump or (p is not None and (not usable(p) or elapsed > NS)):
            self.used = None
        if row is not None:
            point = self.native.push(row)
            valid = (
                good
                and p is not None
                and usable(p)
                and p.guard == row.slot
                and p.available <= row.reads[0][0]
                and delta == 0
                and point.state != "invalid"
            )
            band = placement(row) if valid else None
            self.used = None if band is None else math.ceil((band[1] - band[0]) / 2)
        self.prev = q
        self.until = None if self.used is None else q.begin + (self.limit - self.used) * PPM // self.ppm
        if self.phase.due is None:
            raise ValueError("phase deadline unavailable")
        target = q.available if self.until is None else min(self.phase.due, self.until - RESERVE_NS)
        self.due = max(q.available + MIN_NS, target)
        self.clipped = target < q.available + MIN_NS
        self.limited = self.due < self.phase.due
        return Interval(elapsed, supported, unknown, jump, excess)
