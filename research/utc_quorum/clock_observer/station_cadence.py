"""B14.5 offline timelines. Exact single-anchor sufficient coverage on every QPC tick."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .application import number, require
from .soc_clock import HZ

FREQUENCIES = (1, 2, 4, 5, 10, 15, 20, 40)
RATES = (200, 150, 100, 75, 50, 25, 10, 2)
PLACEMENT_NS = (0, 10_000, 25_000, 40_000, 50_000, 75_000, 125_000)
LANES = ("immediate", "settled", "retrospective")
LIMIT_NS = 100_000
FIXED_NS = 25_500
PPM = 1_000_000
TICK_NS = 100


def tick(index: int, hz: int) -> int:
    require(number(index) and number(hz) and hz in FREQUENCIES, "invalid slot")
    return index * HZ // hz


def reach(p: int, rate: int) -> int:
    """Greatest supported center distance in ticks. Subtract one before flooring."""
    require(number(rate) and 0 < rate < PPM and number(p), "invalid rate or placement")
    return max(-1, ((LIMIT_NS - FIXED_NS - p) * PPM - p * rate - 1) // (TICK_NS * rate))


def max_placement(distance: int, rate: int) -> int:
    require(number(distance) and number(rate) and 0 < rate < PPM, "invalid age or rate")
    return max(
        -1,
        ((LIMIT_NS - FIXED_NS) * PPM - TICK_NS * distance * rate - 1) // (PPM + rate),
    )


def max_rate(distance: int, p: int) -> int | None:
    require(number(distance) and number(p), "invalid age or placement")
    divisor = TICK_NS * distance + p
    if not divisor:
        return None
    return max(-1, ((LIMIT_NS - FIXED_NS - p) * PPM - 1) // divisor)


@dataclass(frozen=True)
class Service:
    ticks: int
    ok: bool = True
    skipped: int = 0


@dataclass(frozen=True)
class Anchor:
    at: int
    ready: int


@dataclass(frozen=True)
class Epoch:
    tags: tuple[Anchor, ...]
    stop: int  # first tick no longer supported


@dataclass(frozen=True)
class Timeline:
    start: int
    end: int
    epochs: tuple[Epoch, ...]


def schedule(hz: int, costs: Sequence[Service], retain: bool) -> tuple[Timeline, dict]:
    """Consume costs in order on a fixed grid. A missed slot revokes the old epoch."""
    require(bool(costs) and type(retain) is bool, "missing service sequence")
    tick(0, hz)
    epochs: list[Epoch] = []
    tags: list[Anchor] = []
    busy = inherited = rejected = discarded = 0
    previous = -1
    free = 0

    def close(stop: int) -> None:
        nonlocal discarded
        # Completion tied with the cut cannot serve any nonempty interval.
        if tags and tags[-1].ready >= stop:
            tags.pop()
            discarded += 1
        if tags:
            epochs.append(Epoch(tuple(tags), stop))
            tags.clear()

    for item in costs:
        require(
            isinstance(item, Service)
            and number(item.ticks)
            and number(item.skipped)
            and type(item.ok) is bool,
            "invalid service",
        )
        skipped = item.skipped if retain else 0
        due = previous + 1 + skipped
        # First k such that floor(k * HZ / hz) >= free.
        k = max(due, (free * hz + HZ - 1) // HZ)
        inherited += skipped
        busy += k - due
        if k > previous + 1:
            close(tick(previous + 1, hz))
        at = tick(k, hz)
        free = at + item.ticks
        if item.ok:
            tags.append(Anchor(at, free))
        else:
            rejected += 1
            close(min(free, tick(k + 1, hz)))
        previous = k
    end = tick(previous + 1, hz)
    close(end)
    return Timeline(0, end, tuple(epochs)), dict(
        slots=previous + 1,
        attempts=len(costs),
        rejected=rejected,
        busy=busy,
        inherited=inherited,
        discarded=discarded,
        retained=sum(len(e.tags) for e in epochs),
        epochs=len(epochs),
    )


def coverage(spans: list[tuple[int, int]], start: int, end: int) -> dict:
    """Measure a union of half-open intervals, including all uncovered ticks."""
    require(number(start) and number(end) and start < end, "empty horizon")
    cursor = start
    used = worst = 0
    for a, b in sorted(spans):
        require(type(a) is int and type(b) is int and a <= b, "bad interval")
        if a >= end:
            break
        if a == b or b <= cursor:
            continue
        worst = max(worst, a - cursor)
        used += min(b, end) - max(cursor, a)
        cursor = min(b, end)
    n = end - start
    return dict(
        ticks=n,
        supported_ticks=used,
        unsupported_ticks=n - used,
        longest_gap_ticks=max(worst, end - cursor),
        all=used == n,
        meets_995=used * 1000 >= 995 * n,
    )


def evaluate(line: Timeline, p: int, rate: int, deadline: int = HZ // 2) -> dict:
    """Immediate use, two-sided settlement by deadline and unrestricted settlement.

    At the first complete bracket the nearest center is either the first true
    later anchor or its predecessor, possibly an overlapping anchor.
    """
    limit = reach(p, rate)
    require(number(deadline), "invalid deadline")
    guard = (p + TICK_NS - 1) // TICK_NS
    immediate: list[tuple[int, int]] = []
    settled: list[tuple[int, int]] = []
    retrospective: list[tuple[int, int]] = []
    last_stop = 0
    for epoch in line.epochs:
        tags = epoch.tags
        require(
            bool(tags) and number(epoch.stop) and last_stop < epoch.stop, "bad epoch"
        )
        for j, x in enumerate(tags):
            require(
                number(x.at)
                and number(x.ready)
                and last_stop <= x.at
                and x.at + guard <= x.ready < epoch.stop,
                "invalid availability",
            )
            if j:
                prev = tags[j - 1]
                require(
                    prev.ready <= x.at and prev.at + 2 * guard < x.at,
                    "overlap or reorder",
                )
            if limit < 0:
                continue
            end = min(epoch.stop, x.at + limit + 1)
            if end > x.ready:
                immediate.append((x.ready, end))
            if j == 0:
                continue
            # q < x.at - p. A fractional boundary changes side at ceil(x.at-p).
            prior = tags[j - 1]
            begin = max(tags[0].at + guard, prior.at - p // TICK_NS)
            stop = x.at - p // TICK_NS
            for center in (prior.at, x.at):
                a = max(begin, center - limit)
                b = min(stop, center + limit + 1)
                if a < b:
                    retrospective.append((a, b))
                    a = max(a, x.ready - deadline)
                    if a < b:
                        settled.append((a, b))
        last_stop = epoch.stop
    return {
        key: coverage(s, line.start, line.end)
        for key, s in zip(LANES, (immediate, settled, retrospective), strict=True)
    }


def ideal(hz: int, p: int, rate: int) -> dict:
    """One exact repeating second, with a padded tag on either side."""
    delay = (p + TICK_NS - 1) // TICK_NS
    tags = tuple(Anchor(tick(j, hz), tick(j, hz) + delay) for j in range(hz * 3 + 1))
    return evaluate(Timeline(HZ, 2 * HZ, (Epoch(tags, 4 * HZ),)), p, rate)


def analytic() -> list[dict]:
    return [
        dict(
            hz=hz,
            placement_ns=p,
            rate_ppm=r,
            max_age_ticks=reach(p, r),
            **ideal(hz, p, r),
        )
        for hz in FREQUENCIES
        for p in PLACEMENT_NS
        for r in RATES
    ]


def requirements(hz: int) -> dict:
    """Invert the largest repeating gap. Charge both sides of the read window."""
    tick(0, hz)
    gap = (HZ + hz - 1) // hz
    result = {}
    for lane in LANES:

        def distance(p: int) -> int | None:
            guard = (p + TICK_NS - 1) // TICK_NS
            if lane == "immediate":
                return gap + guard - 1
            if lane == "settled" and gap + guard + p // TICK_NS > HZ // 2:
                return None
            return gap // 2

        left, right = -1, LIMIT_NS - FIXED_NS
        while right - left > 1:
            m = (left + right) // 2
            d = distance(m)
            if d is not None and max_placement(d, 200) >= m:
                left = m
            else:
                right = m
        age = distance(25_000)
        result[lane] = dict(
            max_placement_ns_at_200=left,
            max_ppm_at_25us=max_rate(age, 25_000) if age is not None else -1,
        )
    return result


def response(hz: int, costs: Sequence[Service], retain: bool) -> dict:
    timeline, counts = schedule(hz, costs, retain)
    return dict(hz=hz, **counts, **evaluate(timeline, 25_000, 200))
