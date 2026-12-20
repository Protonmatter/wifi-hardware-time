"""Exact B14.6B delivery accounting. No live admission or physical timing claims."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Sequence

from . import station_cadence as c
from .application import number, require

HZ = 5
PERIOD = c.tick(1, HZ)
REACH = c.reach(25_000, 200)
DEADLINE = REACH + 1 - PERIOD
CAP = (REACH + 1) // 2
JOINS = ("raw_floor", "pair", "flushed", "analysis")
STAGES = (
    "io",
    "receipt",
    "listen_setup",
    "flush",
    "wait_other",
    "finish",
    "late_group",
)
VALIDATION_TICKS = (0, 1_000, 5_000, 10_000, 20_000, 50_000, 100_000)


@dataclass(frozen=True)
class Delivery:
    """Two overlapping branches. Each archived operation is retained, even if late."""

    start: int
    io: int
    controller: int
    listen: int
    wait: int
    processed: int
    report: int
    logged: int
    received: int
    delay: int
    flushes: tuple[tuple[int, int], ...]
    ok: bool
    skipped: int

    def __post_init__(self) -> None:
        require(
            all(
                number(x)
                for x in (
                    self.start,
                    self.io,
                    self.controller,
                    self.listen,
                    self.wait,
                    self.processed,
                    self.report,
                    self.logged,
                    self.received,
                    self.delay,
                    self.skipped,
                    self.report + 1,
                )
            )
            and type(self.ok) is bool
            and self.start
            <= self.io
            <= self.controller
            <= self.listen
            <= self.wait
            <= self.processed
            and self.start <= self.report <= self.logged <= self.delay
            and self.report <= self.received <= self.wait
            and self.received <= self.delay
            and isinstance(self.flushes, tuple)
            and len(self.flushes) <= 5,
            "invalid delivery timeline",
        )
        after = self.listen
        for a, b in self.flushes:
            require(
                number(a) and number(b) and after <= a <= b <= self.wait,
                "invalid flush bracket",
            )
            after = b


def joins(x: Delivery) -> dict[str, int]:
    floor = max(x.io, x.logged, x.report + 1)
    pair = max(x.controller, x.delay, x.report + 1)
    flushed = max(pair, x.flushes[-1][1] if x.flushes else x.listen)
    analysis = max(x.processed, pair)
    if not floor <= pair <= flushed <= analysis:
        raise ArithmeticError("delivery joins out of order")
    return dict(raw_floor=floor, pair=pair, flushed=flushed, analysis=analysis)


def leader(x: Delivery) -> str:
    times = {
        "controller": x.controller,
        "observer": x.delay,
        "report_guard": x.report + 1,
    }
    winners = [k for k, v in times.items() if v == max(times.values())]
    return winners[0] if len(winners) == 1 else "tie"


def intervals(x: Delivery) -> list[tuple[str, int, int]]:
    parts = [
        ("io", x.start, x.io),
        ("receipt", x.io, x.controller),
        ("listen_setup", x.controller, x.listen),
    ]
    last = x.listen
    for a, b in x.flushes:
        parts.extend([("wait_other", last, a), ("flush", a, b)])
        last = b
    return parts + [
        ("wait_other", last, x.wait),
        ("finish", x.wait, x.processed),
        ("late_group", x.processed, joins(x)["analysis"]),
    ]


def components(x: Delivery) -> dict[str, int]:
    parts = dict.fromkeys(STAGES, 0)
    for stage, a, b in intervals(x):
        parts[stage] += b - a
    if sum(parts.values()) != joins(x)["analysis"] - x.start:
        raise ArithmeticError("controller conservation failed")
    return parts


def observer(x: Delivery) -> dict[str, int]:
    marks = joins(x)
    parts = dict(
        report=x.report - x.start,
        log_tail=x.logged - x.report,
        delivery=x.delay - x.logged,
        pair_tail=marks["pair"] - x.delay,
        processing_tail=marks["analysis"] - marks["pair"],
    )
    if sum(parts.values()) != marks["analysis"] - x.start:
        raise ArithmeticError("observer conservation failed")
    return parts


def exposure(rows: Sequence[Delivery], cut: int) -> dict:
    """Assign the first late tick once and split every late suffix by elapsed stage."""
    require(bool(rows) and number(cut), "invalid threshold")
    crossing = dict.fromkeys(STAGES, 0)
    excess = dict.fromkeys(STAGES, 0)
    misses = dict.fromkeys(JOINS, 0)
    rejected = dict.fromkeys(JOINS, 0)
    total = 0
    for x in rows:
        limit = x.start + cut
        times = joins(x)
        for name, t in times.items():
            if t > limit:
                misses[name] += 1
                rejected[name] += int(not x.ok)
        total += max(0, times["analysis"] - limit)
        for stage, a, b in intervals(x):
            crossing[stage] += int(a <= limit < b)
            excess[stage] += max(0, b - max(a, limit))
    if sum(excess.values()) != total or sum(crossing.values()) != misses["analysis"]:
        raise ArithmeticError("tail conservation failed")
    return dict(
        cut_ticks=cut,
        misses=misses,
        rejected_misses=rejected,
        recoverable_vs_analysis={k: misses["analysis"] - v for k, v in misses.items()},
        crossings=crossing,
        excess=excess,
        excess_ticks=total,
    )


def stats(values: list[int]) -> dict[str, int]:
    require(
        bool(values) and all(number(v) for v in values), "empty or invalid distribution"
    )
    y = sorted(values)
    return {
        k: y[(q * len(y) - 1) // 1000]
        for k, q in (
            ("p50", 500),
            ("p95", 950),
            ("p99", 990),
            ("p999", 999),
            ("maximum", 1000),
        )
    }


def budget(peak: int) -> dict:
    """Strict age test with a whole tick for arrival. Also honor the read-window end."""
    require(number(peak), "invalid peak")
    return dict(
        period_possible=peak <= CAP,
        minimum_period_ticks=peak,
        maximum_period_ticks=max(-1, REACH + 1 - peak),
        max_placement_ns=min(
            c.max_placement(PERIOD + peak - 1, 200),
            c.requirements(HZ)["immediate"]["max_placement_ns_at_200"],
        ),
    )


def play(rows: Sequence[Delivery], join: str, holes: bool, fixed: bool) -> dict:
    """Either reschedule at a shorter cost, or hold submitted slots through A.

    On a fixed timeline encode all unavailable slots as explicit skips, including busy
    slots. Earlier hypothetical data may serve before the cut, never across it.
    """
    require(
        bool(rows) and join in JOINS and type(holes) is bool and type(fixed) is bool,
        "invalid service simulation",
    )
    costs = []
    inherited = busy = 0
    previous_busy = 0
    for x in rows:
        marks = joins(x)
        hold = marks["analysis"] - x.start
        duration = hold if fixed and not x.ok else marks[join] - x.start
        if join == "raw_floor":
            duration = max(duration, 250)
        require(
            250 <= duration <= hold,
            "service shorter than placement or longer than occupancy",
        )
        lost = x.skipped if holes else 0
        inherited += lost
        if fixed:
            busy += max(0, previous_busy - lost)
            lost = max(lost, previous_busy)
        costs.append(c.Service(duration, x.ok, lost))
        # At exactly one period the controller is free on the next slot.
        previous_busy = (hold - 1) // PERIOD
    result = c.response(HZ, costs, True)
    if fixed:
        if result["busy"] or result["inherited"] != inherited + busy:
            raise ArithmeticError("fixed submission schedule changed")
        result.update(busy=busy, inherited=inherited)
    return result


def _metrics(x: Delivery) -> dict[str, int]:
    t = joins(x)
    wait = x.flushes
    before = wait[0][0] - x.listen if wait else 0
    between = sum(b[0] - a[1] for a, b in zip(wait, wait[1:]))
    after = x.wait - (wait[-1][1] if wait else x.listen)
    stages = components(x)
    if before + between + after != stages["wait_other"]:
        raise ArithmeticError("wait conservation failed")
    return {
        **{k: v - x.start for k, v in t.items()},
        **{"controller_" + k: v for k, v in stages.items()},
        **{"observer_" + k: v for k, v in observer(x).items()},
        "before_flush": before,
        "between_flushes": between,
        "after_flush": after,
        "controller_at": x.controller - x.start,
        "wait_mark": x.wait - x.start,
        "reader_at": x.delay - x.start,
        "report_to_delay_receipt": x.delay - x.received,
        "pair_to_flushed": t["flushed"] - t["pair"],
        "flushed_to_analysis": t["analysis"] - t["flushed"],
    }


def summary(rows: Sequence[Delivery]) -> dict:
    require(bool(rows), "no requests")
    metrics = [_metrics(x) for x in rows]
    totals = {k: stats([m[k] for m in metrics]) for k in metrics[0]}
    worst = max(range(len(rows)), key=lambda j: metrics[j]["analysis"])
    floor = max(range(len(rows)), key=lambda j: metrics[j]["raw_floor"])
    groups = {}
    for count in sorted({len(x.flushes) for x in rows}):
        indices = [i for i, x in enumerate(rows) if len(x.flushes) == count]
        groups[str(count)] = dict(
            attempts=len(indices),
            pair_late=sum(metrics[i]["pair"] > DEADLINE for i in indices),
            analysis_late=sum(metrics[i]["analysis"] > DEADLINE for i in indices),
            **{
                k: stats([metrics[i][k] for i in indices])
                for k in (
                    "pair",
                    "analysis",
                    "controller_flush",
                    "controller_wait_other",
                )
            },
        )
    margin = {}
    for cost in VALIDATION_TICKS:
        flags = [m["pair"] + cost <= DEADLINE for m in metrics]
        margin[str(cost)] = dict(
            fit=sum(flags),
            accepted_fit=sum(ok and x.ok for ok, x in zip(flags, rows, strict=True)),
        )
    return dict(
        attempts=len(rows),
        rejected=sum(not x.ok for x in rows),
        skipped=sum(x.skipped for x in rows),
        timings=totals,
        budgets={k: budget(totals[k]["maximum"]) for k in JOINS},
        worst_analysis=dict(
            ticks=metrics[worst],
            flushes=len(rows[worst].flushes),
            accepted=rows[worst].ok,
        ),
        worst_floor=dict(
            ticks=metrics[floor],
            flushes=len(rows[floor].flushes),
            accepted=rows[floor].ok,
        ),
        deadline=exposure(rows, DEADLINE),
        cap=exposure(rows, CAP),
        margin=margin,
        last_at_pair=dict(Counter(leader(x) for x in rows)),
        delay_after_processing=sum(x.delay > x.processed for x in rows),
        delay_before_last_flush_return=sum(
            bool(x.flushes) and x.delay < x.flushes[-1][1] for x in rows
        ),
        delay_during_flush=sum(
            any(a <= x.delay < b for a, b in x.flushes) for x in rows
        ),
        by_flush_count=groups,
    )


def frontier(mask: Sequence[int], include_rejected: bool) -> list[int]:
    """Best bracketed time by extra real successes. 1 present, 0 skip, -1 rejected."""
    require(
        0 < len(mask) <= 10_000
        and type(include_rejected) is bool
        and all(type(x) is int and x in (-1, 0, 1) for x in mask)
        and sum(x != 1 for x in mask) <= 256,
        "invalid or excessive gap mask",
    )
    # State = replacement count, trailing run length clipped at two.
    states = {(0, 0): 0}
    for value in mask:
        after: dict[tuple[int, int], int] = {}
        for (cost, run), duration in states.items():
            if value != 1:
                after[cost, 0] = max(after.get((cost, 0), -1), duration)
            if value != -1 or include_rejected:
                key = cost + int(value != 1), min(run + 1, 2)
                extra = (0, PERIOD - 500, PERIOD)[run]
                after[key] = max(after.get(key, -1), duration + extra)
        states = after
    result = [0] * (1 + max(cost for cost, _ in states))
    for (cost, _), duration in states.items():
        result[cost] = max(result[cost], duration)
    return result


def ceiling(rows: Sequence[Delivery]) -> dict:
    """Perfect delivery can never bridge an epoch break, even in hindsight."""
    mask: list[int] = []
    busy = 0
    for x in rows:
        missing = max(x.skipped, busy)
        require(len(mask) + missing < 10_000, "virtual horizon too long")
        mask.extend([0] * missing)
        mask.append(1 if x.ok else -1)
        busy = (joins(x)["analysis"] - x.start - 1) // PERIOD
    all_gaps = frontier(mask, True)
    skips = frontier(mask, False)
    horizon = len(mask) * PERIOD

    def needed(values: list[int]) -> int | None:
        return next((i for i, v in enumerate(values) if v * 200 >= 199 * horizon), None)

    return dict(
        slots=len(mask),
        ticks=horizon,
        rejected=mask.count(-1),
        skips=mask.count(0),
        supported_ticks=all_gaps[0],
        minimum_any=needed(all_gaps),
        minimum_skips_only=needed(skips),
        ideal_by_extra_observations=all_gaps,
        ideal_by_extra_skips_filled=skips,
    )


def schedules(rows: Sequence[Delivery]) -> dict:
    return {
        mode + "_" + variant: {k: play(rows, k, holes, fixed) for k in JOINS}
        for mode, fixed in (("serial", False), ("fixed", True))
        for variant, holes in (("packed", False), ("holes", True))
    }
