"""Exact B14.24B interval coverage under bounded extra positive validation time.

The independent full-record consistency check is offline. No result here is a
live deadline, or an instruction to wait for a subsequently observed problem.
"""

from __future__ import annotations
from bisect import bisect_right
from dataclasses import dataclass

from . import labels21 as exact, labels22 as ref
from .clock_closure import number
from .labels22 import check
from .station_handoff import require
from .validation18 import Stream

HARD = ref.LAG
AS_OF = HARD - 200_000
COST = ref.DELAY
TTL = ref.TTL
GRID = 500_000
MAX_EXTRA = TTL - COST
DELAYS = tuple(10_000 * j for j in (0, 5, 10, 15, 20, 25, 50, 100, 300))


@dataclass(frozen=True)
class Band:
    """For x in [start,stop), extra delay through x+offset is tolerable."""

    start: int
    stop: int
    offset: int


@dataclass(frozen=True)
class Profile:
    start: int
    end: int
    bands: tuple[Band, ...]
    conflicts: int
    maskable: int

    @property
    def population(self) -> tuple[int, int]:
        length = self.end - self.start
        return length, (length - 1) // GRID + 1

    def counts(self, extra: int) -> tuple[int, int]:
        require(number(extra) and extra <= MAX_EXTRA, "delay cost")
        ticks = events = 0
        for band in self.bands:
            lo = max(band.start, extra - band.offset)
            if lo < band.stop:
                ticks += band.stop - lo
                # Count grid points in [lo,stop) on the unchanged original phase.
                events += (band.stop - 1 - self.start) // GRID - (
                    lo - 1 - self.start
                ) // GRID
        return ticks, events

    def gap(self, extra: int) -> int:
        require(number(extra) and extra <= MAX_EXTRA, "gap cost")
        last = self.start
        gap = 0
        for band in self.bands:
            lo = max(band.start, extra - band.offset)
            if lo < band.stop:
                gap = max(gap, lo - last)
                last = band.stop
        return max(gap, self.end - last)

    def last_passing(self, population: str = "both") -> int | None:
        """No re-entry. Remove contradictory nominal positions for every cost."""
        require(population in ("both", "time", "events"), "population")

        def enough(t: int) -> bool:
            hits, events = self.counts(t)
            total, n = self.population
            return (population == "events" or 200 * hits >= 199 * total) and (
                population == "time" or 200 * events >= 199 * n
            )

        if self.conflicts or not enough(0):
            return None
        low, high = 0, MAX_EXTRA
        check(not enough(high), "retirement bound")
        while high - low > 1:
            middle = (low + high) // 2
            if enough(middle):
                low = middle
            else:
                high = middle
        return low

    def describe(self) -> dict:
        times, ids = self.population
        time_edge = self.last_passing("time")
        event_edge = self.last_passing("events")
        boundary = (
            None
            if time_edge is None or event_edge is None
            else min(time_edge, event_edge)
        )
        # The tolerated cost grows one tick per x inside a band.
        first_tick = min((p.start + p.offset + 1 for p in self.bands), default=None)
        first_event = min(
            (
                x + p.offset + 1
                for p in self.bands
                if (x := p.start + (self.start - p.start) % GRID) < p.stop
            ),
            default=None,
        )
        costs = set(DELAYS)
        checks = {0}
        for edge in (time_edge, event_edge):
            if edge is not None:
                checks.update((edge, edge + 1))
        for loss in (first_tick, first_event):
            if loss is not None:
                checks.update((loss - 1, loss))
        costs.update(checks)
        rows = {}
        for cost in sorted(costs):
            n, m = self.counts(cost)
            rows[str(cost)] = dict(
                ticks=n,
                events=m,
                gap_ticks=self.gap(cost),
                tick_spare=n - times + times // 200,
                event_spare=m - ids + ids // 200,
            )
        return dict(
            ticks=times,
            events=ids,
            nominal_conflicts=self.conflicts,
            potentially_hidden_ticks=self.maskable,
            last_passing_extra_ticks=boundary,
            last_time_extra_ticks=time_edge,
            last_event_extra_ticks=event_edge,
            first_time_loss=first_tick,
            first_event_loss=first_event,
            boundary_costs=sorted(checks),
            bands=len(self.bands),
            delays=rows,
        )


def _length(spans: list[tuple[int, int]]) -> int:
    return sum(b - a for a, b in spans)


def geometry(s: Stream) -> Profile:
    """Grow a prefix by increasing nominal Q, retaining each x only once.

    Within an unchanged eligible set, the first sufficient prefix determines
    the minimum readiness threshold. Every larger compatible prefix is tighter.
    If the complete set contradicts itself, no subset earns audit credit.
    """
    bands = []
    conflicts = maskable = 0
    for row in ref.slices(ref.Job(s, lag=AS_OF)):
        a, b = row.start, min(row.stop, s.end - HARD)
        if not row.ids or a >= b:
            continue
        full = exact.runs(row.anchors, a, b, 25, (500,))["intersection"]
        bad = full[0]
        conflicts += _length(bad)
        covered: list[tuple[int, int]] = []
        possible: list[tuple[int, int]] = []
        for k, idx in enumerate(row.ids, 1):
            spans = (
                full
                if k == len(row.ids)
                else exact.runs(row.anchors[:k], a, b, 25, (500,))["intersection"]
            )
            hit = spans[500]
            if bad:
                possible.extend(hit)
            coherent = exact._valid(hit, bad) if bad else hit
            check(not exact._valid(covered, coherent), "non-nested coherent coverage")
            offset = AS_OF - COST - 1 - s.events[idx - 1].q
            for lo, hi in exact._valid(coherent, covered):
                bands.append(Band(lo, hi, offset))
            covered = coherent
            if not bad and covered == full[500]:
                break
        check(covered == full[500], "nominal partition")
        if bad:
            union = exact._merge(possible)
            maskable += _length(union) - _length(exact._valid(union, bad))
    bands.sort(key=lambda v: v.start)
    last = s.start
    for part in bands:
        check(
            last <= part.start < part.stop <= s.end - HARD
            and 0 <= part.start + part.offset < part.stop + part.offset <= MAX_EXTRA,
            "invalid tolerance band",
        )
        last = part.stop
    return Profile(s.start, s.end, tuple(bands), conflicts, maskable)


class Lookup:
    """Point evaluations from the same nominal schedule, with arbitrary ready holes."""

    def __init__(self, s: Stream):
        self.stream = s
        self.rows = list(ref.slices(ref.Job(s, lag=AS_OF)))
        self.starts = [v.start for v in self.rows]

    def at(
        self, x: int, receipts: dict[int, int], extra: dict[int, int] | None = None
    ) -> dict:
        s = self.stream
        require(number(x) and s.start <= x < s.end, "target tick")
        block = self.rows[bisect_right(self.starts, x) - 1]
        if x + HARD >= s.end or not block.ids:
            return dict(decision="unserved")
        used = []
        anchors = []
        for idx, a in zip(block.ids, block.anchors, strict=True):
            q = s.events[idx - 1].q
            receipt = receipts.get(idx, q)
            add = (extra or {}).get(idx, 0)
            require(number(receipt) and receipt >= q and number(add), "receipt order")
            if receipt + COST + add < x + AS_OF:
                used.append(idx)
                anchors.append(a)
        before = exact.interval(block.anchors, x, "intersection")
        after = exact.interval(tuple(anchors), x, "intersection")
        if before is None:
            return dict(
                decision="hidden_conflict"
                if after and after[1] - after[0] < 999
                else "conflict"
            )
        if before[1] - before[0] >= 999:
            return dict(decision="unserved")
        check(
            after is None
            and not used
            or after is not None
            and after[0] <= before[0] <= before[1] <= after[1],
            "subset enclosure",
        )
        result = dict(
            used=used,
            original=len(block.ids),
            low=int(before[0] * exact.US),
            high=int(before[1] * exact.US),
        )
        if after is None:
            return dict(**result, decision="empty")
        change = after[1] - after[0]
        return dict(
            **result,
            decision="wide"
            if change >= 999
            else "same"
            if before == after
            else "wider",
            width_ps=int(change * exact.US),
            lower_change_ps=int((after[0] - before[0]) * exact.US),
            upper_change_ps=int((after[1] - before[1]) * exact.US),
        )


def at(
    s: Stream, x: int, receipts: dict[int, int], extra: dict[int, int] | None = None
) -> dict:
    return Lookup(s).at(x, receipts, extra)
