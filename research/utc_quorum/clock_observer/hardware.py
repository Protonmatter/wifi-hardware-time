"""B14.1 prospective budgets only. No evidence reader or application clock."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import ceil

from .application import CAP, number, require
from .qualification import PPT, Interval
from .reference import MAX_ROUTE, MAX_SOURCE, charge, map_ticks, rate_ok
from .witness import identifier

HYPOTHESIS_PPT = 2_000_000


@dataclass(frozen=True)
class Domain:
    source: str
    counter: str
    epoch: int


@dataclass(frozen=True)
class Mark:
    """Boundary is the last local time before the event or first after it.

    For A use client receive completion and next client send initiation.
    For B/C use the end of the first call and beginning of the second.
    Stamp is the remote/device time in ns (A/C) or a hardware tick (B).
    """

    domain: Domain
    kind: str
    sequence: int
    boundary: int
    stamp: int
    fresh: bool


@dataclass(frozen=True)
class Latch:
    """Hypothetical locked pair of consecutive PPS edges."""

    domain: Domain
    tick: int
    next_tick: int
    direction: str
    locked: bool


@dataclass(frozen=True)
class Budget:
    source: int
    association: int
    holdover: int
    radius: int

    @property
    def fits(self) -> bool:
        return self.source <= MAX_SOURCE and self.radius <= MAX_ROUTE


def _bracket(event: Interval, left: Mark, right: Mark) -> None:
    d = left.domain
    require(
        identifier(d.source)
        and identifier(d.counter)
        and number(d.epoch)
        and d.epoch > 0
        and number(right.domain.epoch)
        and right.domain == d
        and type(event) is tuple
        and len(event) == 2
        and all(number(x) for x in event)
        and all(
            m.fresh is True
            and number(m.stamp)
            and number(m.sequence)
            and number(m.boundary)
            for m in (left, right)
        )
        and left.sequence < right.sequence
        and left.stamp < right.stamp
        and left.boundary < event[0] <= event[1] < right.boundary,
        "need two fresh marks enclosing one event in one domain",
    )


def enclose(event: Interval, left: Mark, right: Mark, terms: dict) -> Budget:
    """A or C. The full stamp separation includes all intervening path delay."""
    _bracket(event, left, right)
    require(
        (left.kind, right.kind) in (("server-tx", "server-rx"), ("device", "device")),
        "wrong enclosure method",
    )
    aperture = (right.stamp - left.stamp + 1) // 2
    source, total = charge(terms, aperture, 0)
    return Budget(source, aperture, 0, total)


def latched(
    event: Interval,
    left: Mark,
    right: Mark,
    pulse: Latch,
    scale: Fraction,
    rate_ppb: int,
    terms: dict,
) -> Budget:
    """B. Two hardware readings between successive PPS edges on one timer."""
    _bracket(event, left, right)
    require(
        left.kind == right.kind == "cross"
        and number(pulse.domain.epoch)
        and pulse.domain == left.domain
        and pulse.direction == "input"
        and pulse.locked is True
        and number(pulse.tick)
        and pulse.tick > 0
        and number(pulse.next_tick)
        and right.stamp < pulse.next_tick,
        "need a locked PPS input on the cross timestamp counter",
    )
    _, aperture, extra = map_ticks(scale, pulse.tick, left.stamp, right.stamp, rate_ppb)
    require(
        rate_ok({"tick": pulse.tick}, {"tick": pulse.next_tick}, scale, rate_ppb),
        "inconsistent PPS spacing",
    )
    source, total = charge(terms, aperture, extra)
    return Budget(source, aperture, extra, total)


def margins(
    elapsed: int,
    first: int,
    last: int,
    discrepancy: int,
    guard: int,
) -> tuple[int, int]:
    """Signed ns left for midpoint error and application guard, independently."""
    require(
        all(number(x) for x in (elapsed, first, last, guard))
        and elapsed > 0
        and type(discrepancy) is int,
        "invalid design point",
    )
    growth = ceil(Fraction(elapsed * HYPOTHESIS_PPT, PPT))
    return growth - first - last - abs(discrepancy), CAP - guard - growth
