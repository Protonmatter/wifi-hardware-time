"""B14.13A. Conditional clock histories and prefix-only rate-change tests."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import groupby
from math import ceil

from .clock_closure import number
from .current_projection import HZ, TICK
from .joint_fit import Point
from .joint_replay import Window, first_true
from .station_handoff import require

PS = 10**12
MICRO = 10**6
A, B = 1_000_037, 1_000_039
RATE = 200 * MICRO  # micro-ppm
AGES = (200, 500, 1023, 2023)  # ms
GRID = (0, 1, 5, 10, 25, 50, 100, 200, 400, 800, 1600)
LOOKBACK = (1, 2, 4, 8, 16, 32, 64)


def check(rows: Sequence[Window]) -> None:
    require(bool(rows), "no anchors")
    epoch = 0
    end = 0
    for i, w in enumerate(rows):
        require(
            all(number(x) for x in (w.q, w.stop, w.epoch))
            and w.p.hi <= w.q < w.stop
            and end <= w.q
            and w.epoch in (epoch, epoch + 1)
            and w.epoch > 0,
            "timeline",
        )
        if i:
            p = rows[i - 1].p
            require(p.hi < w.p.lo, "overlapping brackets")
            if epoch == w.epoch:
                require(w.p.tsf > p.tsf + 26 and w.p.soc > p.soc + 1, "word reversal")
        epoch, end = w.epoch, w.stop


def _travel(a: Point, b: Point) -> tuple[int, int]:
    ds = b.soc - a.soc
    dt = b.tsf - a.tsf
    require(ds > 0 and dt > 0, "unordered counters")
    # In the archive the SoC center interval is a subset of the TSF
    # center interval. Demand that premise before using integer ps alone.
    require(
        A * ds * 1_000_200 >= dt * PS and B * ds * 999_800 <= dt * PS,
        "no center transfer simplification",
    )
    return A * ds, B * ds


def reachable(rows: Sequence[Window], shift: int) -> list[tuple[int, int]] | None:
    """Shorten each upper bracket by the same amount, within one epoch."""
    require(number(shift) and bool(rows), "translation")
    out: list[tuple[int, int]] = []
    for i, w in enumerate(rows):
        lo = w.p.lo * TICK
        hi = w.p.hi * TICK - shift
        if i:
            require(w.epoch == rows[i - 1].epoch, "cross-epoch shift")
            a, b = _travel(rows[i - 1].p, w.p)
            lo = max(lo, out[-1][0] + a)
            hi = min(hi, out[-1][1] + b)
        if lo > hi:
            return None
        out.append((lo, hi))
    return out


def translation(rows: Sequence[Window]) -> tuple[list[int], int]:
    """Maximum rigid translation for one entire center trajectory."""
    base = reachable(rows, 0)
    if not base:
        raise ValueError("no baseline path")
    # All propagated upper limits move by exactly shift, all lower limits
    # are unchanged. A common translation must fit every prefix.
    shift = min(hi - lo for lo, hi in base)
    fit = reachable(rows, shift)
    if not fit or reachable(rows, shift + 1) is not None:
        raise ArithmeticError("translation boundary")
    times = [fit[-1][0]]
    for i in reversed(range(len(rows) - 1)):
        a, b = _travel(rows[i].p, rows[i + 1].p)
        lo = max(fit[i][0], times[-1] - b)
        hi = min(fit[i][1], times[-1] - a)
        if lo > hi:
            raise ArithmeticError("backward realization")
        times.append((lo + hi) // 2)
    times.reverse()
    for i, (w, t) in enumerate(zip(rows, times, strict=True)):
        if not w.p.lo * TICK <= t <= t + shift <= w.p.hi * TICK:
            raise ArithmeticError("unplaced path")
        if i:
            a, b = _travel(rows[i - 1].p, w.p)
            if not a <= t - times[i - 1] <= b:
                raise ArithmeticError("counter rate")
    return times, shift


def pulse(mean: F, duration: int) -> tuple[F, F, F]:
    """Continuous base rate, zero departure at both sample ends."""
    require(abs(mean) < 200 and duration > 0, "no trapezoid")
    alpha = min(F(1, 2), 1 - abs(mean) / 200)
    peak = mean / (1 - alpha)
    change = abs(peak) * PS / (alpha * duration)
    if abs(peak) > 200 or peak * (1 - alpha) != mean:
        raise ArithmeticError("trapezoid")
    return alpha, peak, change


def paths(rows: Sequence[Window]) -> dict:
    times, width = translation(rows)
    change = peak = F(0)
    for i in range(1, len(rows)):
        duration = times[i] - times[i - 1]
        mean = F((rows[i].p.tsf - rows[i - 1].p.tsf) * PS, duration) - MICRO
        _, v, k = pulse(mean, duration)
        peak = max(peak, abs(v))
        change = max(change, k)
    # Extend the two trajectories beyond their last samples at nominal
    # rate. Their common-time separation is then exactly the shift.
    return dict(
        count=len(rows),
        translation_ps=width,
        peak_micro_ppm=ceil(peak * MICRO),
        sufficient_micro_ppm_s=ceil(change * MICRO),
    )


@dataclass(frozen=True)
class Mean:
    lower: int
    upper: int
    duration: int  # maximum possible elapsed ps


def interval(a: Point, b: Point, j: int, skew: int | None) -> Mean:
    """Outward-rounded necessary interval for the underlying average rate."""
    require(
        number(j) and j <= 25 and (skew is None or number(skew)) and a.hi < b.lo,
        "law or order",
    )
    dt, ds = b.tsf - a.tsf, b.soc - a.soc
    require(dt > 1 + j and ds > 1, "unresolved duration")
    lo, hi = (b.lo - a.hi) * TICK, (b.hi - a.lo) * TICK
    if skew is not None:
        lo = max(lo, (ds - 1) * A - 2 * skew * MICRO)
        hi = min(hi, (ds + 1) * B + 2 * skew * MICRO)
    require(0 < lo <= hi, "elapsed constraints")
    return Mean(
        (dt - 1 - j) * PS * MICRO // hi - PS,
        ((dt + 1 + j) * PS * MICRO + lo - 1) // lo - PS,
        hi,
    )


def evidence(
    rows: Sequence[Window], j: int, skew: int | None
) -> list[tuple[Mean, ...]]:
    check(rows)
    return [
        tuple(
            interval(rows[i - n].p, w.p, j, skew)
            for n in LOOKBACK
            if i >= n and w.epoch == rows[i - n].epoch
        )
        for i, w in enumerate(rows)
    ]


Batch = Sequence[tuple[Mean, ...]]


def local(data: Batch) -> dict:
    """Disjoint closed triples. Never count the same observation twice."""
    peak = at = triples = 0
    last = {k: -1 for k in GRID}
    counts = {k: 0 for k in GRID}
    for i in range(2, len(data)):
        if not data[i] or not data[i - 1]:
            continue
        a, b = data[i - 1][0], data[i][0]
        gap = max(0, a.lower - b.upper, b.lower - a.upper)
        numerator = 2 * PS * gap
        den = a.duration + b.duration
        triples += 1
        if numerator // den > peak:
            peak = numerator // den
            at = i + 1
        for k in GRID:
            if numerator > k * MICRO * den and i - 2 > last[k]:
                counts[k] += 1
                last[k] = i
    return dict(
        triples=triples,
        lower_micro_ppm_s=peak,
        ending_ordinal=at or None,
        disjoint={str(k): v for k, v in counts.items()},
    )


def _widen(k: int, d: int, half: bool) -> int:
    div = MICRO * (2 if half else 1)
    return (k * d + div - 1) // div


def ranges(data: Batch, k: int) -> Iterator[tuple[int, int] | None]:
    """The current pair may score the preceding rate, then update it."""
    require(number(k), "rate derivative")
    low, high = -RATE, RATE
    for batch in data:
        if not batch:
            low, high = -RATE, RATE
        else:
            edge = batch[0]
            # The law was frozen at the preceding receipt. Only now is
            # the new duration used to test its average-rate prediction.
            charge = _widen(k, edge.duration, True)
            if edge.lower > min(RATE, high + charge) or edge.upper < max(
                -RATE, low - charge
            ):
                yield None
                return
            step = _widen(k, edge.duration, False)
            low, high = max(-RATE, low - step), min(RATE, high + step)
            for past in batch:
                allowance = _widen(k, past.duration, True)
                low = max(low, past.lower - allowance)
                high = min(high, past.upper + allowance)
            if low > high:
                yield None
                return
        yield low, high


def upper_area(high: int, k: int, ms: int) -> tuple[int, int]:
    """Exact numerator and denominator in µs for integral min(R,high+Kt)."""
    require(
        type(high) is int and abs(high) <= RATE and number(k) and number(ms),
        "future rate",
    )
    g = k * 1000  # micro-ppm per ms
    if not g:
        return high * ms, 1000 * MICRO
    gap = RATE - high
    return (
        2 * g * RATE * ms - gap * gap + max(0, gap - g * ms) ** 2,
        2 * g * 1000 * MICRO,
    )


def enough(low: int, high: int, k: int, ms: int, j: int) -> bool:
    """Single sample at an independent ±25 µs center, with strict guard."""
    require(low <= high and number(j) and j <= 25, "age contract")
    u, den = upper_area(high, k, ms)
    v, _ = upper_area(-low, k, ms)
    # Allow R * 25 us = 0.005 us in addition to symmetric placement.
    return 1000 * (u + v) < (148990 - 2000 * j) * den


def trace(data: Batch, j: int, k: int) -> dict:
    counts = {str(t): 0 for t in AGES}
    for i, bounds in enumerate(ranges(data, k), 1):
        if bounds is None:
            return dict(conflict=i)
        low, high = bounds
        for t in AGES:
            counts[str(t)] += int(enough(low, high, k, t, j))
    return dict(anchors=len(data), conflict=None, supported=counts)


def minimum(data: Batch) -> int | None:
    def survives(k: int) -> bool:
        return all(v is not None for v in ranges(data, k))

    k = first_true(4096, survives)
    if k is not None and (not survives(k) or k and survives(k - 1)):
        raise ArithmeticError("threshold")
    return k


def residual(rows: Sequence[Window]) -> dict:
    qs = [r.q for r in rows]
    errors = []
    short = []
    for i in range(1, len(rows)):
        prev = rows[i - 1]
        k = bisect_right(qs, prev.q - 60 * HZ, 0, i) - 1
        if k < 0 or rows[k].epoch != prev.epoch or prev.epoch != rows[i].epoch:
            continue
        a, b, c = rows[k].p, prev.p, rows[i].p
        if b.soc <= a.soc:
            raise ValueError("rate baseline")
        slope = F(b.tsf - a.tsf, b.soc - a.soc)
        value = abs(c.tsf - b.tsf - slope * (c.soc - b.soc))
        errors.append(value)
        if interval(b, c, 25, 0).duration <= 1_030_000_000_000:
            short.append(value)
    return dict(
        scored=len(errors),
        short=len(short),
        above72=sum(v > 72 for v in short),
        max_nano_us=ceil(max(errors) * 10**9) if errors else None,
        short_max_nano_us=ceil(max(short) * 10**9) if short else None,
    )


def analyze(rows: Sequence[Window]) -> dict:
    check(rows)
    route = [paths(list(part)) for _, part in groupby(rows, key=lambda w: w.epoch)]
    cells = {}
    for j in (0, 25):
        for skew in (0, 5, 10, None):
            data = evidence(rows, j, skew)
            grid = GRID if skew == 0 else (10, 50, 100, 200)
            boundary = minimum(data) if skew == 0 else None
            cells[f"j{j}_s{skew if skew is not None else 'host'}"] = dict(
                local=local(data),
                first_whole=boundary,
                boundary_test=trace(data, j, boundary)
                if boundary is not None
                else None,
                laws={str(k): trace(data, j, k) for k in grid},
            )
    return dict(paths=route, cells=cells, residual=residual(rows))
