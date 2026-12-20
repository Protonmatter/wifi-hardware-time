"""Synthetic common-view, guard-band and correction controls. Units are ns."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product
from typing import Literal

from .clock_closure import number
from .current_projection import HZ
from .station_handoff import require


@dataclass(frozen=True)
class Difference:
    """One identified event on each receiver, transported to one comparison epoch."""

    event_a: int
    event_b: int
    generation: int
    channel: int
    path: int
    difference: int
    radius: int

    def __post_init__(self) -> None:
        require(
            number(self.event_a)
            and number(self.event_b)
            and self.event_a == self.event_b > 0
            and number(self.generation)
            and self.generation > 0
            and all(type(v) is int and v in (-1, 1) for v in (self.channel, self.path))
            and type(self.difference) is int
            and number(self.radius),
            "view identity",
        )


def synthetic(phase: int, bias: int, path: int, radius: int) -> list[Difference]:
    return [
        Difference(i, i, 1, u, v, phase + u * bias + v * path, radius)
        for i, (u, v) in enumerate(product((-1, 1), repeat=2), 1)
    ]


def recover(
    records: Sequence[Difference],
    reversible: bool,
    fixed_error: int | None,
    expected_generation: int,
) -> tuple[int, int] | None:
    """Eliminate reversible terms. Never zero an unmeasured host bias."""
    require(
        reversible is True
        and len(records) == 4
        and number(expected_generation)
        and {x.generation for x in records} == {expected_generation}
        and len({x.event_a for x in records}) == 4
        and (fixed_error is None or number(fixed_error)),
        "unverified reversal",
    )
    by = {(x.channel, x.path): x for x in records}
    require(len(by) == 4, "ambiguous configuration")
    bands = []
    for sign in (-1, 1):
        x, y = by[1, sign], by[-1, -sign]
        z = x.difference + y.difference
        e = x.radius + y.radius
        bands.append((z - e, z + e))
    lo = max(v for v, _ in bands)
    hi = min(h for _, h in bands)
    require(lo <= hi, "inconsistent reversal")
    # Check intersection before outward rounding of half-nanosecond edges.
    if fixed_error is None:
        return None
    return lo // 2 - fixed_error, -((-hi) // 2) + fixed_error


def twins() -> tuple[list[Difference], list[Difference]]:
    """Each local phase is cancelled by an unknown positive receiver delay."""

    def world(sign: int) -> list[Difference]:
        a, b = sign * 55000, -sign * 55000
        left, right = 150000 - a, 150000 - b
        if min(left, right) <= 0:
            raise ArithmeticError("physical delay")
        return synthetic((a + left) - (b + right), 3700, 1300, 0)

    return world(-1), world(1)


def calibrate(train: Sequence[tuple[int, int]]) -> tuple[int, int]:
    """Minimax integer center and coverage radius for training intervals only."""
    require(
        bool(train)
        and all(type(a) is int and type(b) is int and a <= b for a, b in train),
        "latency intervals",
    )
    lo = min(a for a, b in train)
    hi = max(b for a, b in train)
    mid = (lo + hi) // 2
    return mid, hi - mid


def compare(
    residual: int, error: int | None, target: int
) -> Literal["within", "outside", "unresolved"]:
    require(
        type(residual) is int
        and number(target)
        and target > 0
        and (error is None or number(error)),
        "measurement",
    )
    if error is not None:
        if abs(residual) + error < target:
            return "within"
        if abs(residual) - error >= target:
            return "outside"
    return "unresolved"


@dataclass(frozen=True)
class Profile:
    """Synthetic acceptance design. A generation or state change requires a new fit."""

    generation: int
    state: str
    center: int
    radius: int

    @classmethod
    def freeze(
        cls, generation: int, state: str, train: Sequence[tuple[int, int]]
    ) -> Profile:
        require(
            number(generation) and generation > 0 and state in ("idle", "loaded"),
            "scope",
        )
        mid, radius = calibrate(train)
        require(radius < 25000, "training range")
        return cls(generation, state, mid, radius)

    def assess(
        self, generation: int, state: str, latency: int | None, error: int | None
    ) -> str:
        require(number(generation) and generation > 0, "generation")
        if self.generation != generation:
            return "generation"
        if self.state != state:
            return "state"
        if latency is None:
            return "missing"
        require(type(latency) is int, "latency")
        return compare(latency - self.center, error, 25000)


def age_ticks(placement: int, instrument: int) -> int:
    """First failing 100 ns tick at ±200 ppm, including placement growth.

    The independent uncertainty reserve here is for planning a comparison.
    It does not become part of the clock estimate.
    """
    require(number(placement) and number(instrument), "age assumptions")
    # Strictly positive margin in 1/5000 ns. Growth is 100 such units/tick.
    margin = 5000 * (74500 - placement - instrument) - placement
    return max(0, (margin + 99) // 100)


def slack(placement: int, instrument: int, hz: int, lost: int) -> int:
    require(number(hz) and hz > 0 and HZ % hz == 0 and number(lost), "cadence")
    return max(0, age_ticks(placement, instrument) - (lost + 1) * (HZ // hz))


def ambiguity() -> dict:
    # Integrate two opposite continuous rates. With one-second duration
    # the signed areas in ppm-seconds are in microseconds.
    times = [F(0), F(1, 4), F(1, 2), F(3, 4), F(1)]
    rates = [0, 200, 0, -200, 0]
    pos = [F(0)]
    for i in range(1, 5):
        pos.append(pos[-1] + (times[i] - times[i - 1]) * (rates[i] + rates[i - 1]) / 2)
    if pos[-1] or pos[2] != 50:
        raise ArithmeticError("hidden movement")
    # A ramp 0 -> 50 -> 0 ppm adds 25 us total in a second. The
    # observation endpoints also fit a permanent step or bank change.
    at = [0, 1]
    step = [25 * int(t >= F(1, 2)) for t in at]
    slew = [0, F(50, 2)]
    remap = [0, 25]
    if not step == slew == remap:
        raise ArithmeticError("indistinguishable corrections")
    # The same reported 20 us pulse from a bank offset or a displaced read.
    baseline = (0, 1000000, 2000000)
    skewed = tuple(t + e for t, e in zip(baseline, (0, 20, 0), strict=True))
    mapped = (0, 1000020, 2000000)
    if skewed != mapped:
        raise ArithmeticError("impulse")
    return dict(
        hidden_separation_ns=int(2000 * pos[2]),
        pulse_step_ns=step[-1] * 1000,
        pulse_slew_ppm_s=100,
        impulse_ns=20000,
    )


def controls() -> dict:
    left, right = twins()
    require(left == right, "ambiguity control")
    if recover(left, True, None, 1) is not None:
        raise ArithmeticError("unmeasured bias")
    points = synthetic(33000, 3700, 1300, 2000)
    limits = recover(points, True, 4000, 1)
    if limits != (27000, 39000):
        raise ArithmeticError("comparison budget")
    # A single synthetic profile. No pooled state or generation.
    training = [(10000 + 100 * i, 12000 + 100 * i) for i in range(30)]
    profile = Profile.freeze(7, "idle", training)
    center, radius = profile.center, profile.radius
    trials = [compare(t - center, 1000, 25000) for t in (13000, 37000, 45000)]
    if trials != ["within", "unresolved", "outside"]:
        raise ArithmeticError("guard bands")
    cases = [
        profile.assess(*arg)
        for arg in (
            (7, "idle", 13000, 1000),
            (7, "idle", 37000, 1000),
            (7, "idle", 45000, 1000),
            (7, "loaded", 13000, 1000),
            (8, "idle", 13000, 1000),
            (7, "idle", None, 0),
            (7, "idle", 13000, None),
        )
    ]
    if cases != [*trials, "state", "generation", "missing", "unresolved"]:
        raise ArithmeticError("calibration")
    design = [
        dict(
            placement_ns=p,
            instrument_ns=u,
            hz=h,
            lost=m,
            exclusive_age_ticks=age_ticks(p, u),
            exclusive_service_ticks=slack(p, u, h, m),
            serial_cap_ticks=HZ // h,
        )
        for p, u, h, m in product((5000, 25000), (0, 5000), (1, 2, 5, 10), (0, 1, 2))
    ]
    return dict(
        qualified=False,
        common_observations=len(left),
        twin_offset_difference_ns=220000,
        joint_radius_ns=6000,
        training_center_ns=center,
        training_radius_ns=radius,
        validation=cases,
        design=design,
        **ambiguity(),
    )
