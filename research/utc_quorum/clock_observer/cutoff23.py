"""Exact buffered coverage as a function of the evidence cutoff, in 100 ns ticks."""

from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass
from itertools import groupby, pairwise
from . import labels21 as exact, labels22 as ref
from .clock_closure import number
from .joint_replay import windows
from .labels22 import LAG, check
from .station_handoff import require
from .validation18 import Stream

STEP = 500_000
LEADS = (0, 50_000, 200_000)
Span = tuple[int, int]


@dataclass(frozen=True)
class Tile:
    """Half-open ranges of event positions x and compatible evidence cutoffs C."""

    left: int
    right: int
    begin: int
    end: int

    def __post_init__(self) -> None:
        require(
            all(number(k) for k in (self.left, self.right, self.begin, self.end))
            and self.left < self.right
            and self.begin < self.end,
            "empty tile",
        )


def tiles(job: ref.Job) -> tuple[list[Tile], list[Tile]]:
    """Project each constant evidence set once. clip x before the original tail."""
    s = job.stream
    require(job.lag == LAG and job.radius == 500 and job.delay == ref.DELAY, "profile")
    good: list[Tile] = []
    bad: list[Tile] = []
    last = s.start
    groups = windows(s.start, s.end, s.events)
    for _, rows in groupby(groups, key=lambda w: w.epoch):
        block = list(rows)
        first = max(last, block[0].p.hi)
        last = block[-1].stop
        for begin, end, anchors in exact._slices(
            block, s.start, exact.Design(delay=ref.DELAY)
        ):
            low, high = max(first, begin - LAG), min(end, s.end - LAG)
            if low >= high:
                continue
            spans = exact.runs(anchors, low, high, 25, (500,))["intersection"]
            for intervals, target in ((spans[500], good), (spans[0], bad)):
                target.extend(Tile(a, b, begin, end) for a, b in intervals)
    return good, bad


@dataclass(frozen=True)
class Piece:
    """Integer m in [start,stop), affine tick totals and constant event count."""

    start: int
    stop: int
    ticks: int
    slope: int
    events: int
    contradictions: int
    change: int

    def at(self, m: int) -> tuple[int, int, int]:
        require(number(m) and self.start <= m < self.stop, "lead")
        d = m - self.start
        return (
            self.ticks + d * self.slope,
            self.events,
            self.contradictions + d * self.change,
        )


def sweep(
    good: list[Tile], bad: list[Tile], start: int, end: int, lag: int, step: int
) -> list[Piece]:
    """Sum the diagonal sections of disjoint tiles. C=x+lag-m, 0 <= m <= lag."""
    require(
        all(number(x) for x in (start, end, lag, step))
        and start < end
        and step > 0
        and (end - start - 1) // step < 100000,
        "grid",
    )
    # Each breakpoint changes a slope, an intercept or the sampled event count.
    changes: dict[int, list[int]] = defaultdict(lambda: [0] * 5)
    changes[0] = [0] * 5
    changes[lag + 1] = [0] * 5
    for offset, rectangles in ((0, good), (2, bad)):
        for t in rectangles:
            require(
                start <= t.left
                and t.right <= end
                and start <= t.begin
                and t.end <= end,
                "tile outside session",
            )
            # |[l,r) intersect [a+m,b+m)| is the alternating sum of four
            # positive parts (m-k)+. The integer half-open lengths are exact.
            a, b = t.begin - lag, t.end - lag
            for k, sign in (
                (t.left - b, 1),
                (t.right - b, -1),
                (t.left - a, -1),
                (t.right - a, 1),
            ):
                if k <= lag:
                    diff = changes[max(0, k)]
                    diff[offset] += sign
                    diff[offset + 1] -= k * sign
            if not offset:
                first = t.left + (start - t.left) % step
                for x in range(first, t.right, step):
                    left, stop = max(0, x - b + 1), min(lag + 1, x - a + 1)
                    if left < stop:
                        changes[left][4] += 1
                        changes[stop][4] -= 1
    values = [0] * 5
    result = []
    for lo, hi in pairwise(sorted(changes)):
        values = [x + y for x, y in zip(values, changes[lo], strict=True)]
        p, q, r, s, n = values
        piece = Piece(lo, hi, p * lo + q, p, n, r * lo + s, r)
        for m in (lo, hi - 1):
            covered, served, crossed = piece.at(m)
            check(
                min(covered, served, crossed) >= 0
                and covered + crossed <= end - start
                and served <= (end - start - 1) // step + 1,
                "invalid section",
            )
        result.append(piece)
    return result


def passes(pieces: list[Piece], ticks: int, events: int) -> list[Span]:
    """Inclusive integer lead ranges meeting both thresholds with zero contradiction."""
    require(
        number(ticks) and number(events) and ticks > 0 and events > 0, "denominators"
    )
    result = []
    for p in pieces:
        if 200 * p.events < 199 * events:
            continue
        left, right = 0, p.stop - p.start - 1
        for slope, need in (
            (p.slope, ticks - ticks // 200 - p.ticks),
            (-p.change, p.contradictions),
        ):
            if slope > 0:
                left = max(left, -((-need) // slope))
            elif slope < 0:
                right = min(right, need // slope)
            elif need > 0:
                right = -1
        if left <= right:
            result.append((p.start + left, p.start + right + 1))
    return [(a, b - 1) for a, b in exact._merge(result)]


def intersect(a: list[Span], b: list[Span]) -> list[Span]:
    """Inputs are sorted disjoint inclusive ranges."""
    i = j = 0
    out = []
    while i < len(a) and j < len(b):
        lo, hi = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if lo <= hi:
            out.append((lo, hi))
        if a[i][1] <= b[j][1]:
            i += 1
        else:
            j += 1
    return out


def count(rectangles: list[Tile], start: int, end: int, lag: int) -> tuple[int, int]:
    total = gap = 0
    last = start
    for tile in rectangles:
        left, right = max(tile.left, tile.begin - lag), min(tile.right, tile.end - lag)
        if left < right:
            check(last <= left < right <= end, "chronology")
            total += right - left
            gap = max(gap, left - last)
            last = right
    return total, max(gap, end - last)


def profile(s: Stream, *, boundaries: bool = False) -> dict:
    good, bad = tiles(ref.Job(s))
    curve = sweep(good, bad, s.start, s.end, LAG, STEP)
    total, n = s.end - s.start, len(range(s.start, s.end, STEP))
    passing = passes(curve, total, n)
    leads = set(LEADS)
    if boundaries:
        for _, last in passing:
            leads.update(m for m in (last - 1, last, last + 1) if 0 <= m <= LAG)
    samples = {}
    for lead in sorted(leads):
        row = next(p for p in curve if p.start <= lead < p.stop)
        ticks, events, contradictions = row.at(lead)
        covered, longest = count(good, s.start, s.end, LAG - lead)
        check(
            ticks == covered
            and contradictions == count(bad, s.start, s.end, LAG - lead)[0],
            "section accounting",
        )
        samples[str(lead)] = dict(
            ticks=ticks, events=events, longest=longest, contradictions=contradictions
        )
    return dict(
        ticks=total,
        events=n,
        tiles=len(good),
        pieces=len(curve),
        passing=passing,
        selected=samples,
    )
