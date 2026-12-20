"""B14.21B. Indistinguishable whole-epoch paths for retrospective station labels."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction as F
from itertools import groupby, pairwise

from .correction_motion import check
from .current_projection import TICK, US
from .joint_fit import Point
from .joint_replay import Event, Window, windows
from .station_handoff import require

PS = 10**12
CAP, SLEW = 200, 800
SHIFT = 198_290_000  # ps
BIN_DELTA = 980_000  # .99 versus .01 of a 1 us bin
RADIUS, PHASE = 40 * US, 25 * US


def placement(block: Sequence[Window]) -> tuple[list[int], int]:
    """Reconstruct both positions in integer ps, reserving 1 ps below every H."""
    require(bool(block), "empty epoch")
    reach: list[tuple[int, int]] = []
    steps: list[tuple[int, int]] = []
    for i, row in enumerate(block):
        require(row.epoch == block[0].epoch, "mixed epoch")
        low, high = row.p.lo * TICK, row.p.hi * TICK
        if i:
            ds = row.p.soc - block[i - 1].p.soc
            require(ds > 0, "counter reversal")
            steps.append((ds * 1_000_037, ds * 1_000_039))
            low = max(low, reach[-1][0] + steps[-1][0])
            high = min(high, reach[-1][1] + steps[-1][1])
        require(low < high, "no simultaneous center path")
        reach.append((low, high))
    # Withholding a common width lowers every propagated upper end by that width.
    width = min(hi - lo for lo, hi in reach)
    times = [reach[-1][0]]
    for (lo, hi), (a, b) in zip(reversed(reach[:-1]), reversed(steps), strict=True):
        left, right = max(lo, times[-1] - b), min(hi - width, times[-1] - a)
        if left > right:
            raise ArithmeticError("no predecessor")
        times.append((left + right) // 2)
    times.reverse()
    for row, t in zip(block, times, strict=True):
        if not row.p.lo * TICK <= t <= t + width - 1 < row.p.hi * TICK <= row.q * TICK:
            raise ArithmeticError("capture outside bracket")
    for (a, b), (x, y) in zip(steps, pairwise(times), strict=True):
        if not a <= y - x <= b:
            raise ArithmeticError("SoC increment")
    return times, width - 1


def integrate(duration: int, increment: int, start: int) -> F:
    """Check one alternating rate profile. Return the smaller area slack in us."""
    require(
        type(duration) is int
        and duration >= PS // 2
        and type(increment) is int
        and increment > 0
        and type(start) is int
        and abs(start) == 71,
        "unsupported gap",
    )
    # Independent piecewise reconstruction by clipping a ramp/plateau/ramp.
    # Time in seconds, rate in ppm. All area integrals are in microseconds.
    d = F(duration, PS)
    first, last = F(CAP - start, SLEW), F(CAP + start, SLEW)
    knots = sorted({F(0), first, last, d - first, d - last, d})

    def ramp(t: F, initial: int) -> F:
        if SLEW * t < CAP - initial:
            return initial + SLEW * t
        if SLEW * (d - t) < CAP + initial:
            return -initial + SLEW * (d - t)
        return F(CAP)

    def area(rates: list[F]) -> F:
        total = F(0)
        for (a, b), (v, w) in zip(pairwise(knots), pairwise(rates), strict=True):
            slope = (w - v) / (b - a)
            if max(abs(v), abs(w)) > CAP or abs(slope) > SLEW:
                raise ArithmeticError("cap or slew violation")
            total += v * (b - a) + slope * (b - a) ** 2 / 2
        return total

    high = [ramp(t, start) for t in knots]
    low = [-ramp(t, -start) for t in knots]
    top, bottom = area(high), area(low)
    if top != -bottom or top != CAP * d - F(CAP**2 + start**2, SLEW):
        raise ArithmeticError("inconsistent extremal integrals")
    need = increment - d * US
    require(bottom <= need <= top, "insufficient slew area")
    weight = (need - bottom) / (top - bottom)
    path = [a + weight * (b - a) for a, b in zip(low, high, strict=True)]
    if path[0] != start or path[-1] != -start or area(path) + d * US != increment:
        raise ArithmeticError("inconsistent slope endpoints or station increment")
    return top - abs(need)


def separation(shift: int, bin_delta: int, phase: int) -> tuple[F, F]:
    """Global lower and upper separations in ps for the specified pair."""
    require(
        type(shift) is int
        and shift >= 2 * RADIUS
        and type(bin_delta) is int
        and 0 <= bin_delta < US
        and type(phase) is int
        and 0 <= phase <= PHASE,
        "invalid translation, bin or correction",
    )
    drift = F(CAP * shift, US)
    return shift + bin_delta - drift + phase, shift + bin_delta + drift + 2 * phase


def correction(distance: int) -> F:
    """Magnitude in ps at nonnegative distance from the nearest own event."""
    require(type(distance) is int and distance >= 0, "negative distance")
    return F(PHASE * min(distance, RADIUS), RADIUS)


def contract() -> dict:
    low, high = separation(SHIFT, BIN_DELTA, 0)
    a, b = separation(SHIFT, 0, PHASE)
    slope = F(US - CAP, US) - F(PHASE, RADIUS)
    if not (
        199 * US < low <= high < 200 * US < a <= b
        and all(x.denominator == 1 for x in (low, high, a, b))
        and correction(0) == 0
        and correction(RADIUS) == correction(SHIFT) == PHASE
        and slope > 0
    ):
        raise ArithmeticError("guard, raw width or monotonicity")
    return dict(
        shift_ps=SHIFT,
        no_change_ps=[int(low), int(high)],
        corrected_ps=[int(a), int(b)],
        correction_range_ps=PHASE,
        radius_ps=RADIUS,
        minimum_total_speed=str(slope),
        no_change_excludes_guard=True,
        fixed_no_change_pair_excludes_raw=False,
        corrected_excludes_raw=True,
    )


def histories(rows: Sequence[Window]) -> dict:
    """The two translations use identical base profiles in their own event frame."""
    check(rows)
    details: list[dict] = []
    stop = 0
    for epoch, group in groupby(rows, key=lambda row: row.epoch):
        block = list(group)
        times, span = placement(block)
        require(span >= SHIFT, "translation unavailable")
        # Later copies of each event must be separated from their own early
        # copy and from the early copy of the following event.
        if SHIFT < 2 * RADIUS or any(
            y - x - SHIFT < 2 * RADIUS for x, y in pairwise(times)
        ):
            raise ArithmeticError("overlapping correction windows")
        start = 71
        margins = []
        for (x, y), (left, right) in zip(pairwise(times), pairwise(block), strict=True):
            increment = right.p.tsf - left.p.tsf
            margins.append(integrate(y - x, increment, start))
            if integrate(y - x, increment, -start) != margins[-1]:
                raise ArithmeticError("opposite rate margin")
            start = -start
        # At the breakpoints of the two tents the sum is between J and 2J.
        # Between breakpoints the displacements are affine.
        for offset in (-RADIUS, 0, RADIUS, SHIFT - RADIUS, SHIFT, SHIFT + RADIUS):
            total = correction(abs(offset)) + correction(abs(offset - SHIFT))
            if not PHASE <= total <= 2 * PHASE:
                raise ArithmeticError("insufficient phase separation")
        wide, _ = separation(span, BIN_DELTA, 0)
        first = max(stop, block[0].p.hi)
        stop = block[-1].stop
        details.append(
            dict(
                epoch=epoch,
                accepted=len(block),
                supported_ticks=stop - first,
                translation_ps=span,
                margin71_us=str(min(margins)) if margins else None,
                full_shift_exceeds_200=wide > 200 * US,
            )
        )
    return dict(
        accepted=len(rows),
        epochs=len(details),
        gaps=len(rows) - len(details),
        supported_ticks=sum(x["supported_ticks"] for x in details),
        full_shift_exceeds_200_epochs=sum(x["full_shift_exceeds_200"] for x in details),
        full_shift_exceeds_200_ticks=sum(
            x["supported_ticks"] for x in details if x["full_shift_exceeds_200"]
        ),
        details=details,
    )


def controls() -> dict:
    def sample(i: int, width: int) -> Event:
        x = 10000 + i * 10000380
        return Event(x + 3000, Point(x, x + width, 1 + i * 1000038, 1 + i * 1000000))

    rows = windows(
        0,
        40000000,
        (sample(0, 1983), sample(1, 1983), Event(20000000, None), sample(3, 2100)),
    )
    demo = histories(rows)
    if (
        demo["epochs"] != 2
        or demo["gaps"] != 1
        or demo["full_shift_exceeds_200_epochs"] != 1
    ):
        raise ArithmeticError("reset fixture")
    # Independently narrow placement removes this counterexample.
    narrow = windows(0, 10000000, (sample(0, 200),))
    _, span = placement(narrow)
    if span >= SHIFT:
        raise ArithmeticError("calibrated placement fixture")
    return dict(contract=contract(), example=demo, narrow_translation_ps=span)
