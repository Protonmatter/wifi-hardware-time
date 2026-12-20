"""Matched reported-counter translations. None of these fits supplies a hard bound."""

from __future__ import annotations

from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
from fractions import Fraction
from typing import Sequence

from . import soc_clock as sc
from .application import require

NAMES = ("frozen", "rolling", "piecewise", "rls", "kalman")
LAGS = (1, 5, 60, 120)
PPT = 10**12
WARM = 30


def _offset(row: sc.Tag, qpc: bool) -> int:
    """Phase minus nominal in twentieths of a microsecond."""
    return (row.lo + row.hi + 1 if qpc else 20 * row.tsf) - 20 * row.soc


def rates(rows: Sequence[sc.Tag], qpc: bool) -> list[dict[str, int]]:
    """One continuous epoch. At i use data through i and return signed ppt corrections."""
    require(type(qpc) is bool and bool(rows), "estimator lane")
    if len(rows) > 1:
        require(len(sc.segments(rows)) == 1, "restart estimator after a gap")
    y = [_offset(row, qpc) for row in rows]

    def slope(i: int, j: int) -> int:
        return round(Fraction((y[j] - y[i]) * PPT, 20 * (rows[j].soc - rows[i].soc)))

    # Recursive exponentially weighted normal equations in elapsed seconds.
    # Center phase and time before accumulation. Kalman state is [phase, rate].
    result: list[dict[str, int]] = []
    with localcontext() as ctx:
        ctx.prec = 40
        ctx.rounding = ROUND_HALF_EVEN
        weight = D(63) / 64
        sw = sx = sy = sxx = sxy = D(0)
        phase = rate = last = var = cov = D(0)
        speed_var = D(10000)
        for i, row in enumerate(rows):
            x = D(row.soc - rows[0].soc) / 10**6
            z = D(y[i] - y[0]) / 20
            sw = weight * sw + 1
            sx = weight * sx + x
            sy = weight * sy + z
            sxx = weight * sxx + x * x
            sxy = weight * sxy + x * z
            noise = (D(row.hi + 1 - row.lo) / 20) ** 2 if qpc else D(1)
            if not i:
                var = noise
            else:
                dt = x - last
                prior_var = var + 2 * dt * cov + dt * dt * speed_var
                prior_cov = cov + dt * speed_var
                innovation = z - (phase + dt * rate)
                denom = prior_var + noise
                phase += dt * rate + prior_var * innovation / denom
                rate += prior_cov * innovation / denom
                var = prior_var * noise / denom
                cov = prior_cov * noise / denom
                speed_var += dt / 400 - prior_cov**2 / denom
            last = x
            if i < WARM:
                result.append({})
                continue
            slow = slope(i - WARM, i)
            a, b = slope(i - 10, i - 5), slope(i - 5, i)
            short = (
                abs(a - b) <= 10**6
                and min(abs(a - slow), abs(b - slow)) > 10**6
                and (a - slow) * (b - slow) > 0
            )
            regression = (sw * sxy - sx * sy) / (sw * sxx - sx * sx)
            result.append(
                dict(
                    frozen=slope(0, WARM),
                    rolling=slow,
                    piecewise=b if short else slow,
                    rls=round(regression * 10**6),
                    kalman=round(rate * 10**6),
                )
            )
    return result


def error(start: sc.Tag, target: sc.Tag, rate: int, qpc: bool) -> tuple[int, int]:
    """Absolute distance to the nearest and farthest target in 10^-12 µs."""
    require(
        type(rate) is int
        and type(qpc) is bool
        and start.ready < target.lo
        and target.soc > start.soc,
        "target must follow training",
    )
    difference = (_offset(target, qpc) - _offset(start, qpc)) * (PPT // 20)
    distance = abs(difference - rate * (target.soc - start.soc))
    # Conditional on the actually issued point anchored to the starting center.
    # TSF discrepancy compares integer readings. No silicon precision is assumed.
    half = (target.hi + 1 - target.lo) * (PPT // 20) if qpc else 0
    return max(0, distance - half), distance + half


def summary(values: list[int], scale: int) -> dict:
    """Raw units per ns. Apply thresholds before rounding magnitudes outward."""
    v = sorted(values)
    n = len(v)

    def quantile(pct: int) -> int | None:
        return -(-v[(n * pct - 1) // 100] // scale) if n else None

    return dict(
        n=n,
        median_ns=quantile(50),
        p95_ns=quantile(95),
        p99_ns=quantile(99),
        max_ns=quantile(100),
        under_100=sum(e < 100_000 * scale for e in v),
    )


def compare(rows: Sequence[sc.Tag]) -> dict:
    data: dict[int, dict[str, list[int]]] = {
        lag: {m: [] for m in NAMES} for lag in LAGS
    }
    near: dict[str, list[int]] = {m: [] for m in NAMES}
    far: dict[str, list[int]] = {m: [] for m in NAMES}
    times: dict[int, list[int]] = {lag: [] for lag in LAGS}
    for group in sc.segments(rows):
        tag_rates = rates(group, False)
        host_rates = rates(group, True)
        for i in range(WARM, len(group) - 1):
            start = group[i]
            for name, slope in host_rates[i].items():
                a, b = error(start, group[i + 1], slope, True)
                near[name].append(a)
                far[name].append(b)
            for lag in LAGS:
                if i + lag >= len(group):
                    break
                target = group[i + lag]
                times[lag].append((target.lo + target.hi - start.lo - start.hi) * 50)
                for name, slope in tag_rates[i].items():
                    data[lag][name].append(error(start, target, slope, False)[0])

    def stats(banks: dict[str, list[int]]) -> dict:
        return {k: summary(v, PPT // 1000) for k, v in banks.items()}

    return dict(
        qpc=dict(scored=len(near["rolling"]), near=stats(near), far=stats(far)),
        tsf={
            str(lag): dict(
                scored=len(times[lag]),
                median_elapsed_ns=summary(times[lag], 1)["median_ns"],
                methods=stats(scores),
            )
            for lag, scores in data.items()
        },
    )
