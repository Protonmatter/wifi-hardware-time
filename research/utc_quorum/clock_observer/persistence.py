"""Windows-only B14.4A rate laws. No clock reads or release authority."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Context, Decimal, ROUND_HALF_EVEN
from fractions import Fraction
from functools import lru_cache
from itertools import accumulate
from typing import Sequence

from . import residual as r
from .application import CAP, number, require
from .model import NS, SCALE
from .qualification import classify

SECOND = NS * SCALE
TIMES = (1, 5, 20)
CANDIDATES = ("decay5", "robust", "two_state", "confirmed")
METHODS = ("baseline", "rolling", "adaptive", *CANDIDATES, "decay1", "decay20")


@dataclass(frozen=True)
class Law:
    """Persistent and initial corrections in ppt, time constant in seconds."""

    slow: int
    initial: int
    tau: int = 0

    def __post_init__(self) -> None:
        require(
            all(type(v) is int for v in (self.slow, self.initial, self.tau))
            and (self.tau in TIMES or (self.tau == 0 and self.initial == self.slow)),
            "invalid constant or transient",
        )

    @property
    def impulse(self) -> int:
        return self.initial - self.slow


@lru_cache(maxsize=64, typed=True)
def gain(duration: int, tau: int) -> int:
    """Integral of exp(-t/tau) in whole fs. Cache only identical arguments."""
    require(
        type(duration) is int
        and 0 <= duration <= 10**21
        and type(tau) is int
        and tau in TIMES,
        "invalid decay duration",
    )
    if not duration:
        return 0
    scale = tau * SECOND
    # For these decimal time constants the argument terminates in <50
    # digits. An explicit context isolates caller precision and traps.
    ctx = Context(
        prec=50, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999, traps=[]
    )
    argument = ctx.divide(Decimal(-duration), Decimal(scale))
    if Fraction(argument) * scale != -duration:
        raise ArithmeticError("inexact decay argument")
    x = ctx.exp(argument)
    k = round(scale * (1 - Fraction(x)))
    # Correctly rounded exp is enclosed by its two neighbors. Reverse their
    # order when subtracting. Charge one fs even when the result saturates.
    low = scale * (1 - Fraction(ctx.next_plus(x)))
    high = scale * (1 - Fraction(ctx.next_minus(x)))
    if not (0 <= k <= min(scale, duration) and k - 1 <= low <= high <= k + 1):
        raise ArithmeticError("decay enclosure failed")
    return k


def evaluate(target: r.Span, law: Law, base: int = 0) -> r.Score:
    """Pre-cut correction integrated over the observed duration."""
    require(type(base) is int, "integer adjustment rate required")
    if not law.impulse:
        return target.score(base + law.slow)
    d = target.duration
    c = (base + law.slow) * d + law.impulse * gain(d, law.tau)
    delta = target.movement * r.PPT - c
    # The derivative lies between the initial and persistent applied rates.
    bound = max(abs(base + law.initial), abs(base + law.slow))
    pad = target.radius_at(bound) + abs(law.impulse)
    tolerance = r.up(d * r.FLOOR, r.UNIT) * r.UNIT
    return r.Score(
        delta,
        r.up(abs(delta) + pad, r.UNIT),
        classify((delta - pad, delta + pad), tolerance),
    )


def robust(blocks: Sequence[r.Span]) -> int:
    """Median of all 21 slopes, using actual durations between seven points."""
    require(len(blocks) == 6, "need six completed blocks")
    x = list(accumulate((v.duration for v in blocks), initial=0))
    y = list(accumulate((v.movement for v in blocks), initial=0))
    slopes = [
        Fraction((y[j] - y[i]) * r.PPT, x[j] - x[i])
        for i in range(6)
        for j in range(i + 1, 7)
    ]
    return round(sorted(slopes)[10])


def direction(block: r.Span) -> int:
    return int(block.movement > block.uncertainty) - int(
        block.movement < -block.uncertainty
    )


def confirmed(blocks: Sequence[r.Span]) -> bool:
    require(len(blocks) == 6, "need six completed blocks")
    left, right = (b.rate() for b in blocks[-2:])
    return (
        abs(left.center) > left.radius
        and abs(right.center) > right.radius
        and left.center * right.center > 0
    )


def models(blocks: Sequence[r.Span], rolling: int, adaptive: int) -> dict[str, Law]:
    slow = robust(blocks)
    fast = blocks[-1].rate().center
    return dict(
        baseline=Law(0, 0),
        rolling=Law(rolling, rolling),
        adaptive=Law(adaptive, adaptive),
        decay5=Law(0, adaptive, 5),
        robust=Law(slow, slow),
        two_state=Law(slow, fast, 5),
        confirmed=Law(0, fast if confirmed(blocks) else 0, 5),
        decay1=Law(0, adaptive, 1),
        decay20=Law(0, adaptive, 20),
    )


def growth(law: Law, duration: int, envelope: int) -> int:
    """Conditional charge in ns. The transient area is at most min(D,T)."""
    require(
        type(duration) is int
        and duration >= 0
        and type(envelope) is int
        and envelope > 0,
        "invalid growth inputs",
    )
    transient = abs(law.impulse) * min(duration, law.tau * SECOND)
    return r.up(duration * envelope + transient, r.UNIT)


def deadline(law: Law, guard: int, envelope: int) -> int:
    """First whole ns beyond CAP, including a possible slope change at tau."""
    require(
        number(guard) and guard <= CAP and type(envelope) is int and envelope > 0,
        "invalid age parameters",
    )
    budget = (CAP - guard) * r.PPT
    fast = abs(law.impulse)
    knee = law.tau * NS
    if budget <= (envelope + fast) * knee:
        return budget // (envelope + fast) + 1
    return (budget - fast * knee) // envelope + 1
