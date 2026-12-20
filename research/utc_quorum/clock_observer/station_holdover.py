"""Conditional station-clock holdover budgets and ambiguity witnesses."""

from __future__ import annotations
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby

from .clock_closure import number
from .rate_vertices import oracle
from .correction_motion import translation, check
from .joint_replay import Window
from .ordered_transfer import Design, radius, Exposure
from .packet_reference import compare
from .progression import (
    HZ,
    TICK,
    UNIT,
    PPM,
    Law,
    MODES,
    RATES,
    Point,
    elapsed,
    frontier,
    min_rate,
)
from .station_handoff import require

LIMITS = (100, 250, 500)
SCENARIOS = ("host", "tie", "ideal")


def epochs(rows: Sequence[Window]) -> list[list[Point]]:
    return [[w.p for w in group] for _, group in groupby(rows, key=lambda x: x.epoch)]


def separation(duration: int, increment: int) -> int:
    """Full separation at gap midpoint, in 10^-12 us, with endpoints fixed."""
    require(type(duration) is int and duration > 0 and number(increment), "gap")
    drift = abs(increment * UNIT - duration * PPM)
    spread = duration * 200 - drift
    require(spread >= 0, "impossible center slope")
    return spread


def ambiguity(rows: Sequence[Window]) -> dict:
    stats = {
        k: dict(gaps=0, rate=0, pulse=0, max_spread=0)
        for k in ("all", "short", "longer", "straddle")
    }
    for _, epoch in groupby(rows, key=lambda w: w.epoch):
        group = list(epoch)
        times, _ = translation(group)
        for i in range(1, len(group)):
            a, b = group[i - 1].p, group[i].p
            dt = times[i] - times[i - 1]
            delta = (b.tsf - a.tsf) * UNIT
            width = separation(dt, b.tsf - a.tsf)
            # Twice each half-gap's clock increment. Both orders must be
            # achievable by linear interpolation inside the speed limits.
            if not all(
                dt * (PPM - 200) <= delta + sign * width <= dt * (PPM + 200)
                for sign in (-1, 1)
            ):
                raise ArithmeticError("in-gap construction")
            kind = (
                "short"
                if b.hi - a.lo <= 2 * HZ
                else "longer"
                if b.lo - a.hi > 2 * HZ
                else "straddle"
            )
            for k in ("all", kind):
                v = stats[k]
                v["gaps"] += 1
                v["rate"] += int(width >= 200 * UNIT)
                v["pulse"] += int(width + 50 * UNIT >= 200 * UNIT)
                v["max_spread"] = max(v["max_spread"], width)
    return stats


@dataclass(frozen=True)
class Use:
    ready: int
    origin: int
    stop: int
    p: int  # ps

    def __post_init__(self) -> None:
        require(
            all(number(z) for z in vars(self).values())
            and self.origin <= self.ready < self.stop,
            "use",
        )


def uses(rows: Sequence[Window], kind: str) -> list[Use]:
    require(kind in SCENARIOS, "scenario")
    out = []
    anchor = None
    design = Design(selected=False, refresh=4)
    for w in rows:
        if kind == "ideal":
            out.append(Use(w.q, w.p.hi, w.stop, 0))
        elif kind == "host":
            out.append(Use(w.q, w.p.lo, w.stop, (w.p.hi - w.p.lo) * TICK // 2))
        else:
            ready = w.q + HZ // 1000
            if anchor is None or anchor.epoch != w.epoch or w.q - anchor.q >= 4 * HZ:
                anchor = w
            if anchor.q + HZ // 1000 >= anchor.stop:
                continue
            stop = min(w.stop, anchor.p.lo + 5 * HZ)
            p, age = radius(design, w.p.soc - anchor.p.soc)
            if ready < stop and age <= 5 * HZ * TICK:
                out.append(Use(ready, w.p.lo, stop, p))
    return out


def cover(data: Sequence[Use], start: int, end: int, r: int, jump: int) -> dict:
    """Strict tick count with a fixed whole-ppm rate and scaled additive discrepancy."""
    require(
        number(start)
        and number(end)
        and start < end
        and number(r)
        and r <= 10000
        and type(jump) is int
        and jump >= 0,
        "coverage",
    )
    totals = [Exposure(start) for _ in LIMITS]
    step = TICK * r
    prev = start
    for x in data:
        require(prev <= x.ready and x.stop <= end, "interval order")
        prev = x.stop
        fixed = jump + UNIT // 2 + x.p * PPM
        for lim, total in zip(LIMITS, totals, strict=True):
            margin = lim * UNIT - fixed
            if margin > 0:
                stop = (
                    min(x.stop, x.origin + 1 + (margin - 1) // step) if step else x.stop
                )
                total.add(x.ready, stop)
    return {str(k): t.summary(start, end) for k, t in zip(LIMITS, totals, strict=True)}


def last_rate(
    data: Sequence[Use], start: int, end: int, jump_us: int, limit: int
) -> int | None:
    require(
        number(jump_us)
        and limit in LIMITS
        and number(start)
        and number(end)
        and start < end,
        "limit",
    )

    prior = start
    for x in data:
        require(prior <= x.ready and x.stop <= end, "interval order")
        prior = x.stop

    def passes(r: int) -> bool:
        margin = (limit - jump_us) * UNIT - UNIT // 2
        hits = 0
        for x in data:
            left = margin - x.p * PPM
            if left <= 0:
                continue
            until = x.origin + 1 + (left - 1) // (TICK * r) if r else x.stop
            hits += max(0, min(x.stop, until) - x.ready)
        return hits * 200 >= (end - start) * 199

    if not passes(0):
        return None
    low, high = 0, 10001
    while low + 1 < high:
        mid = (low + high) // 2
        if passes(mid):
            low = mid
        else:
            high = mid
    return low


def cadence(r: int, jump: int, p: int) -> dict:
    """Remaining ps to the strict deadline, rounded down. None = no rate cap on age."""
    require(number(r) and number(jump) and number(p), "cadence")
    out = {}
    for v in LIMITS:
        margin = (v - jump) * UNIT - UNIT // 2 - p * PPM
        age = margin // r if r else (0 if margin <= 0 else None)
        out[str(v)] = {
            str(hz): dict(
                slack_ps=age - UNIT // hz if age is not None else None,
                miss_ps=age - 2 * UNIT // hz if age is not None else None,
            )
            for hz in (1, 2, 5, 10)
        }
    return out


def challenge(rows: Sequence[Window], cut: int, r: int, mode: str) -> dict:
    """Freeze J from Q < cut. A next-word comparison cannot improve a past fit."""
    split = sum(w.q < cut for w in rows)
    require(0 < split < len(rows), "empty training or holdout")
    jump = frontier(epochs(rows[:split]), r, mode)["joint_us"]
    host: Counter[str] = Counter()
    conditional: Counter[str] = Counter()
    failure = None
    prev = None
    withheld = warmup = 0
    fit = Law(r, jump, mode)
    for i, w in enumerate(rows):
        x = w.p
        if prev is None or prev.epoch != w.epoch:
            fit = Law(r, jump, mode)
            warmup += int(i >= split)
        elif fit.failed:
            withheld += 1
            continue
        elif i >= split:
            # Neither prediction uses x.tsf. The second assumes the new S.
            estimates = []
            for relation in ("host", mode):
                a, b = elapsed(prev.p, x, relation)
                estimates.append(
                    (a * (PPM - r) - jump * UNIT, b * (PPM + r) + jump * UNIT)
                )
            for scores, (lo, hi) in zip((host, conditional), estimates, strict=True):
                scores[compare(lo, hi, x.tsf - prev.p.tsf)] += 1
        if not fit.advance(x):
            if i < split:
                raise ArithmeticError("training conflict")
            if failure is None:
                failure = i + 1
        prev = w
    require(
        sum(host.values()) + withheld + warmup == len(rows) - split, "missing targets"
    )
    return dict(
        rate=r,
        training_us=jump,
        training=split,
        test=len(rows) - split,
        first_rejected=failure,
        host=dict(host),
        conditional=dict(conditional),
        warmup=warmup,
        withheld=withheld,
    )


def study(rows: Sequence[Window], start: int, end: int) -> dict:
    check(rows)
    require(
        rows[0].q >= start
        and rows[-1].stop <= end
        and all(w.stop <= w.p.lo + 3 * HZ for w in rows),
        "lifetime",
    )
    batches = epochs(rows)
    source = {k: uses(rows, k) for k in SCENARIOS}
    baseline = {k: cover(x, start, end, 200, 25 * UNIT) for k, x in source.items()}
    limits = {
        k: {
            str(j): {str(lim): last_rate(x, start, end, j, lim) for lim in LIMITS}
            for j in (0, 25)
        }
        for k, x in source.items()
    }
    curves = {}
    for mode in MODES:
        trial = []
        for r in RATES:
            s = frontier(batches, r, mode)
            s["exposure"] = {
                k: cover(x, start, end, r, s["joint_us"] * UNIT)
                for k, x in source.items()
            }
            trial.append(s)
        bounds = []
        for i, r in enumerate(RATES):
            last = i + 1 == len(RATES)
            lower = 0 if last else trial[i + 1]["need"]
            bounds.append(
                dict(
                    rate=r,
                    until=None if last else RATES[i + 1],
                    cost=lower,
                    ticks={
                        k: {
                            v: row["ticks"]
                            for v, row in cover(x, start, end, r, lower).items()
                        }
                        for k, x in source.items()
                    },
                )
            )
        holdout = (
            [challenge(rows, (start + end + 1) // 2, r, mode) for r in RATES]
            if end - start >= 3000 * HZ
            else []
        )
        curves[mode] = dict(
            optimistic=oracle(batches, mode, trial, source),
            grid=trial,
            blocks=bounds,
            holdout=holdout,
            first_rate={str(j): min_rate(batches, j, mode) for j in (0, 25)},
        )
    return dict(
        models=curves, limits=limits, baseline=baseline, ambiguity=ambiguity(rows)
    )
