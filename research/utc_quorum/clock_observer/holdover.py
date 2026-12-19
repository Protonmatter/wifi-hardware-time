"""Offline B13.2 sensitivity calculations. No connection to the release path."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from typing import Sequence

from .application import CAP, PPM, require

PPB = 10**9
PPT = 10**12
START = 127_026
LIMIT = PPM * 1000
SECONDS = (1, 5, 10, 30, 60, 120)


def ceil(n: int, d: int) -> int:
    return -(-n // d)


def guard(radius: int, nominal: int, fit: int, age: int) -> int:
    """Integer ns and signed parts per trillion. Pay for the two ceilings separately."""
    require(
        all(type(x) is int for x in (radius, nominal, fit, age))
        and min(radius, nominal, age) >= 0,
        "invalid holdover input",
    )
    return radius + ceil(age * nominal, PPT) + ceil(age * abs(fit), PPT)


def deadline(radius: int, nominal: int, fit: int) -> int | None:
    if guard(radius, nominal, fit, 0) > CAP:
        return 0
    if nominal == fit == 0:
        return None
    lo, hi = 0, 1
    while guard(radius, nominal, fit, hi) <= CAP:
        lo, hi = hi, 2 * hi
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if guard(radius, nominal, fit, mid) <= CAP:
            lo = mid
        else:
            hi = mid
    return hi


def future(fit: int) -> dict:
    """Identical clocks through the cut, then continuous time at opposite rates."""
    age = 5 * PPB
    reduced = guard(START, 34_594_800, fit, age)
    point = round(F(fit * age, PPT))
    errors = [sign * PPM * 5_000 - point for sign in (-1, 1)]
    return dict(
        fit_ppt=fit,
        seconds=5,
        shared_start_error_ns=0,
        errors_ns=errors,
        worst_error_ns=max(map(abs, errors)),
        # Separate illustration only, assuming the full symmetric +/-R band.
        symmetric_interval_worst_ns=START + max(map(abs, errors)),
        reduced_guard_ns=reduced,
        declared_guard_ns=guard(START, PPM * 10**6, fit, age),
    )


def sensitivity() -> dict:
    rows = []
    for nominal in (
        100_000_000,
        50_000_000,
        34_594_800,
        20_000_000,
        10_000_000,
        5_000_000,
        2_000_000,
        0,
    ):
        for fit in (0, 20_000_000, -20_000_000):
            end = deadline(START, nominal, fit)
            if end is not None and not (
                guard(START, nominal, fit, end - 1)
                <= CAP
                < guard(START, nominal, fit, end)
            ):
                raise ArithmeticError("deadline boundary mismatch")
            rows.append(
                dict(
                    nominal_ppt=nominal,
                    fit_ppt=fit,
                    first_invalid_ns=end,
                    at_5s_ns=guard(START, nominal, fit, 5 * PPB),
                )
            )
    return dict(
        initial_radius_ns=START,
        cap_ns=CAP,
        rows=rows,
        future=[future(20_000_000), future(-20_000_000)],
    )


@dataclass(frozen=True)
class Packet:
    q1: int
    t2: int
    t3: int
    q4: int


@dataclass(frozen=True)
class Pair:
    low: int
    high: int
    # Intercept offsets at the final receipt, ns times 10**9. Keep private.
    left: int
    right: int
    single: tuple[int, int]


def widest(rows: Sequence[Packet], minimum: int, limit: int = LIMIT) -> Pair | None:
    """Maximum difference on the integer ppb grid with one time at the pivot."""
    require(
        type(limit) is int
        and 0 <= limit <= LIMIT
        and type(minimum) is int
        and minimum >= 0
        and 1 <= len(rows) <= 128,
        "invalid pilot parameters",
    )
    for p in rows:
        require(
            all(type(v) is int and 0 < v < 2**64 for v in (p.q1, p.q4, p.t2, p.t3))
            and p.q1 < p.q4
            and p.t2 <= p.t3,
            "invalid packet order",
        )
    x = max(p.q4 for p in rows)
    # Every line increases with rate because all QPC coordinates precede x.
    floors = [((p.t3 - p.q4 + minimum) * PPB, x - p.q4) for p in rows]
    ceilings = [((p.t2 - p.q1 - minimum) * PPB, x - p.q1) for p in rows]

    def allowed(spread: int) -> tuple[int, int] | None:
        low, high = -limit, limit - spread
        for a, u in floors:
            for b, v in ceilings:
                # (u-v) * r <= b-a-u*spread, where r is the lower rate.
                k = u - v
                rhs = b - a - u * spread
                if k > 0:
                    high = min(high, rhs // k)
                elif k < 0:
                    low = max(low, ceil(rhs, k))
                elif rhs < 0:
                    return None
                if high < low:
                    return None
        return low, high

    single = allowed(0)
    if single is None:
        return None
    yes, no = 0, single[1] - single[0] + 1
    while no - yes > 1:
        mid = (yes + no) // 2
        if allowed(mid) is None:
            no = mid
        else:
            yes = mid
    ends = allowed(yes)
    if ends is None or allowed(yes + 1) is not None:
        raise ArithmeticError("nonmaximal rate pair")
    low = ends[0]
    high = low + yes
    left = max(a + u * high for a, u in floors)
    right = min(b + v * low for b, v in ceilings)
    if left > right:
        raise ArithmeticError("empty shared intercept")
    # Reconstruct physical legs at both intercept extremes with rational arithmetic.
    for offset in (left, right):
        for r in (low, high):

            def utc(q: int) -> F:
                return q + F(offset + r * (q - x), PPB)

            if any(min(p.t2 - utc(p.q1), utc(p.q4) - p.t3) < minimum for p in rows):
                raise ArithmeticError("negative or short delay")
    return Pair(low, high, left, right, single)


def integer_example(
    rows: Sequence[Packet], p: Pair, minimum: int, x: int
) -> dict | None:
    """Post-plan robustness check on coarser grids, away from extremal fits."""
    low, high = ceil(p.low, 1000), p.high // 1000
    if low >= high:
        return None
    left = max((r.t3 - r.q4) * 10**6 + (x - r.q4) * high for r in rows)
    right = min((r.t2 - r.q1) * 10**6 + (x - r.q1) * low for r in rows)
    offset = (left + right) // (2 * 10**6)
    shortest = min(
        min(
            (r.t2 - r.q1 - offset) * 10**6 + (x - r.q1) * ppm,
            (r.q4 + offset - r.t3) * 10**6 - (x - r.q4) * ppm,
        )
        for r in rows
        for ppm in (low, high)
    )
    if shortest < minimum * 10**6:
        return None
    return dict(
        rates_ppm=[low, high],
        minimum_leg_floor_ns=shortest // 10**6,
        separation_30s_ns=(high - low) * 30_000,
    )


def certificate(rows: Sequence[Packet], minimum: int) -> dict:
    p = widest(rows, minimum)
    if p is None:
        return dict(minimum_leg_ns=minimum, feasible=False)
    spread = p.high - p.low
    # Publish offsets relative to a hypothetical B12 fit, never the UTC intercept.
    x = max(row.q4 for row in rows)
    reference = -33158
    left = max((row.t3 - row.q4) * PPB + (x - row.q4) * reference for row in rows)
    right = min((row.t2 - row.q1) * PPB + (x - row.q1) * reference for row in rows)
    return dict(
        minimum_leg_ns=minimum,
        feasible=True,
        exchange_count=len(rows),
        single_rate_ppb=p.single,
        common_rates_ppb=[p.low, p.high],
        spread_ppb=spread,
        reference_ppb=reference,
        common_relative_scaled=[2 * b - left - right for b in (p.left, p.right)],
        relative_scale_per_ns=2 * PPB,
        integer_example=integer_example(rows, p, minimum, x),
        projected=[
            dict(
                seconds=t, separation_ns=t * spread, worst_case_floor_ns=t * spread // 2
            )
            for t in SECONDS
        ],
    )
