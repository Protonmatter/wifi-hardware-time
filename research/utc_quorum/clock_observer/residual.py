"""B14.2 relative-rate forecasts and offline uncertainty diagnostics."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence

from .application import CAP, number, require
from .model import SCALE
from .qualification import PPT, classify
from .stability import describe

HORIZONS = (5, 30, 60, 100, 110, 120)
FLOOR = 2_000_000  # hypothetical minimum, ppt
START = 127_026  # illustrative B12 fixture only
UNIT = SCALE * PPT


def up(n: int, d: int) -> int:
    return -(-n // d)


def aged(guard: int, elapsed_ns: int, rate: int) -> int:
    """Age a hypothetical total residual allowance in whole nanoseconds."""
    require(
        number(guard)
        and guard <= CAP
        and number(elapsed_ns)
        and type(rate) is int
        and rate > 0,
        "invalid guard, elapsed or rate",
    )
    return guard + up(elapsed_ns * rate, PPT)


def deadline(guard: int, rate: int) -> int:
    """First invalid whole nanosecond, equality with CAP is valid."""
    aged(guard, 0, rate)
    return (CAP - guard) * PPT // rate + 1


@dataclass(frozen=True)
class Rate:
    center: int
    radius: int


@dataclass(frozen=True)
class Score:
    exact: int  # signed error in fs times PPT
    upper: int  # outward whole ns
    state: str

    @property
    def point(self) -> int:
        return round(Fraction(self.exact, UNIT))


@dataclass(frozen=True)
class Span:
    """All quantities are integer femtoseconds. Movement is relative to QPC."""

    duration: int
    movement: int
    uncertainty: int
    placement: int

    def __post_init__(self) -> None:
        require(
            all(
                type(x) is int
                for x in (
                    self.duration,
                    self.movement,
                    self.uncertainty,
                    self.placement,
                )
            )
            and self.duration > self.placement >= 0
            and self.uncertainty >= 0,
            "invalid relative span",
        )

    def radius_at(self, rate: int) -> int:
        require(type(rate) is int, "integer ppt required")
        return self.uncertainty * PPT + abs(rate) * self.placement

    def rate(self) -> Rate:
        center = round(Fraction(self.movement * PPT, self.duration))
        return Rate(center, self.discrepancy(center))

    def discrepancy(self, rate: int) -> int:
        """Largest residual rate allowed by placement around a fixed forecast."""
        delta = self.movement * PPT - rate * self.duration
        return up(abs(delta) + self.radius_at(rate), self.duration - self.placement)

    def score(self, rate: int, allowance: int = FLOOR) -> Score:
        require(type(allowance) is int and allowance > 0, "invalid allowance")
        center = self.movement * PPT - rate * self.duration
        radius = self.radius_at(rate)
        # Match the whole-ns movement tolerance, but do not round the test interval.
        tolerance = up(self.duration * allowance, UNIT) * UNIT
        return Score(
            center,
            up(abs(center) + radius, UNIT),
            classify((center - radius, center + radius), tolerance),
        )


@dataclass(frozen=True)
class Forecast:
    frozen: int
    rolling: int
    adaptive: int
    fast: int
    switched: bool
    allowance: int

    def rates(self, base: int = 0) -> dict[str, int]:
        require(type(base) is int, "invalid baseline")
        return dict(
            baseline=base,
            frozen=base + self.frozen,
            rolling=base + self.rolling,
            adaptive=base + self.adaptive,
        )


def learn(
    first: Span, full: Span, blocks: Sequence[Span], initial: int | None
) -> Forecast:
    """Completed blocks only. The target is absent from this interface."""
    require(len(blocks) == 6 and (initial is None or type(initial) is int), "history")
    for key in ("duration", "movement"):
        prefix = sum(getattr(x, key) for x in blocks[:-1])
        require(
            prefix == getattr(first, key)
            and prefix + getattr(blocks[-1], key) == getattr(full, key),
            "training spans do not add up",
        )
    slow = full.rate().center
    older, fast = first.rate(), blocks[-1].rate()
    switch = abs(older.center - fast.center) > older.radius + fast.radius
    chosen = fast.center if switch else slow
    allowance = max(FLOOR, *(v.discrepancy(chosen) for v in blocks))
    return Forecast(
        slow if initial is None else initial,
        slow,
        chosen,
        fast.center,
        switch,
        allowance,
    )


class Comparison:
    """All contenders receive each target together. Pair before rounding."""

    def __init__(self) -> None:
        self.methods: dict[str, list[Score]] = {}

    def add(self, target: Span, rates: dict[str, int]) -> None:
        require(
            "adaptive" in rates
            and (not self.methods or rates.keys() == self.methods.keys()),
            "unmatched comparison",
        )
        scores = {key: target.score(rate) for key, rate in rates.items()}
        for key, value in scores.items():
            self.methods.setdefault(key, []).append(value)

    def summary(self) -> dict:
        result = {}
        pairs = {}
        adaptive = self.methods.get("adaptive", [])
        for name, series in self.methods.items():
            counts = Counter(v.state for v in series)
            result[name] = dict(
                error_ns=describe([v.point for v in series]),
                upper_ns=describe([v.upper for v in series]),
                at_2ppm={k: counts[k] for k in ("covered", "unresolved", "violated")},
            )
            if name != "adaptive":
                deltas = [
                    abs(a.exact) - abs(b.exact)
                    for a, b in zip(adaptive, series, strict=True)
                ]
                pairs[name] = dict(
                    wins=sum(x < 0 for x in deltas),
                    ties=deltas.count(0),
                    losses=sum(x > 0 for x in deltas),
                )
        return dict(n=len(adaptive), methods=result, adaptive_vs=pairs)
