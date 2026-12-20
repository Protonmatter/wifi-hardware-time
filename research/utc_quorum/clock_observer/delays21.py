"""B14.21B supplement. Exact fixed-lag optimum and earliest individual release."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from heapq import heappop, heappush
from itertools import groupby, pairwise
from . import labels21 as labels
from .clock_closure import number
from .joint_replay import windows
from .station_handoff import require
from .validation18 import Stream

# Relative issue [a,b) and target [u,v) rectangle, clipped at v <= b.
Tile = tuple[int, int, int, int]


def at(tiles: Sequence[Tile], lag: int) -> int:
    require(number(lag), "negative lag")
    return sum(max(0, min(v, b - lag) - max(u, a - lag)) for a, b, u, v in tiles)


def fixed(total: int, tiles: Sequence[Tile]) -> dict:
    # Convolution of the two indicator intervals. All changes happen at
    # integer offsets. A positive part max(0,L-k) adds one slope at k.
    changes: Counter[int] = Counter()
    for a, b, u, v in tiles:
        changes[a - v] += 1
        changes[a - u] -= 1
        changes[b - v] -= 1
        changes[b - u] += 1
    points = sorted({0, total, *(k for k in changes if 0 < k < total)})
    value = at(tiles, 0)
    slope = sum(n for k, n in changes.items() if k < 0)
    best, lag = 0, 0
    goal = (199 * total + 199) // 200
    passing: list[tuple[int, int]] = []
    for start, stop in pairwise(points):
        slope += changes[start]
        # Include the next vertex in the maximum test, never beyond the
        # domain for qualifying intervals. The far sentinel has zero credit.
        if value > best:
            best, lag = value, start
        a, b = start, stop
        if slope > 0:
            a += max(0, -((value - goal) // slope))
        elif slope < 0:
            b = min(b, start + (value - goal) // (-slope) + 1)
        elif value < goal:
            continue
        if a < b:
            if passing and passing[-1][1] == a:
                passing[-1] = (passing[-1][0], b)
            else:
                passing.append((a, b))
        value += slope * (stop - start)
    if value or best != at(tiles, lag) or (best >= goal) != bool(passing):
        raise ArithmeticError("fixed-lag sweep")
    return dict(
        fixed=best,
        lag=lag,
        passing=passing,
        needed=goal,
        grid=[at(tiles, k) for k in labels.LAGS],
    )


def percentiles(events: Counter[int], served: int) -> dict | None:
    """Nearest ranks of a latency histogram encoded as count changes."""
    if not served:
        return None
    result = {}
    points = sorted(events)
    count = seen = 0
    for a, b in pairwise(points):
        count += events[a]
        if not count:
            continue
        n = count * (b - a)
        for key, p in (("p50", 50), ("p95", 95), ("p99", 99), ("max", 100)):
            index = (p * served - 1) // 100
            if seen <= index < seen + n:
                result[key] = a + (index - seen) // count
        seen += n
    if seen != served or count + events[points[-1]] or len(result) != 4:
        raise ArithmeticError("release histogram")
    return result


def variable(total: int, tiles: Sequence[Tile]) -> dict:
    """The earliest eligible issue for x in each active tile is max(a,x)."""
    ordered = sorted((u, v, a) for a, _, u, v in tiles)
    changes = sorted({0, total, *(x for u, v, _ in ordered for x in (u, v))})
    pending: list[tuple[int, int]] = []
    weights: Counter[int] = Counter()
    index = served = last = gap = immediate = 0
    for left, right in pairwise(changes):
        while index < len(ordered) and ordered[index][0] == left:
            _, end, start = ordered[index]
            heappush(pending, (start, end))
            index += 1
        while pending and pending[0][1] <= left:
            heappop(pending)
        if not pending:
            continue
        ready = pending[0][0]
        gap = max(gap, left - last)
        last = right
        served += right - left
        # For x < ready, delay decreases one tick at a time.
        top = min(ready, right)
        if top > left:
            weights[ready - top + 1] += 1
            weights[ready - left + 1] -= 1
        immediate += max(0, right - max(left, ready))
    weights[0] += immediate
    weights[1] -= immediate
    return dict(
        credited=served,
        gap=max(gap, total - last),
        immediate=immediate,
        unserved=total - served,
        latency=percentiles(weights, served),
    )


def analyze(total: int, tiles: list[Tile]) -> dict:
    require(number(total) and total > 0, "time axis")
    previous = None
    for a, b, u, v in tiles:
        require(
            all(number(k) for k in (a, b, u, v)) and a < b <= total and u < v <= b,
            "rectangle",
        )
        if previous:
            first, end, _, last = previous
            require(end <= a or (a == first and end == b and last <= u), "overlap")
        previous = a, b, u, v
    f = fixed(total, tiles)
    v_score = variable(total, tiles)
    if not f["fixed"] <= v_score["credited"] <= total:
        raise ArithmeticError("release ceiling")
    v_score["deficit"] = max(0, f["needed"] - v_score["credited"])
    f["fixed_deficit"] = max(0, f["needed"] - f["fixed"])
    return dict(ticks=total, **f, variable=v_score)


def rectangles(s: Stream, model: labels.Design) -> list[Tile]:
    result: list[Tile] = []
    previous_stop = s.start
    for _, items in groupby(windows(s.start, s.end, s.events), key=lambda w: w.epoch):
        block = list(items)
        start = max(block[0].p.hi, previous_stop)
        previous_stop = block[-1].stop
        for a, b, anchors in labels._slices(block, s.start, model):
            if b <= start:
                continue
            spans = labels.runs(anchors, start, b, model.phase, (100,))["capped"]
            require(not spans[0], "contradictory label model")
            result.extend(
                (a - s.start, b - s.start, u - s.start, v - s.start)
                for u, v in spans[100]
            )
    return result


def evaluate(s: Stream, model: labels.Design) -> dict:
    tiles = rectangles(s, model)
    return analyze(s.end - s.start, tiles)


def compare(hours: dict[str, Stream], design: labels.Design) -> dict:
    require(len(hours) == 2, "expected pair")
    sets = {k: rectangles(s, design) for k, s in hours.items()}
    results = {k: analyze(s.end - s.start, sets[k]) for k, s in hours.items()}
    a, b = hours
    for name, trained in ((a, b), (b, a)):
        item = results[name]
        lag = results[trained]["lag"]
        item.update(other_lag=lag, transfer=at(sets[name], lag))
    return results
