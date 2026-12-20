"""Exploratory relative stability of the prespecified 225–275 us state."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction as F
from hashlib import sha256
from itertools import groupby
from math import ceil, floor

from .placement_states import A, B, HZ, TICK, Sample, exposure
from .station_handoff import require

Band = tuple[int, int]
TARGET = 50_000_000
HORIZONS = (3, 5, 10, 20, 30)


def _sweep(boxes: Sequence[Band], edges: Sequence[Band]) -> list[Band]:
    walk: list[Band] = []
    for i, (lo, hi) in enumerate(boxes):
        if i:
            a, b = edges[i - 1]
            lo = max(lo, walk[-1][0] + a)
            hi = min(hi, walk[-1][1] + b)
        require(lo <= hi, "unreachable trajectory")
        walk.append((lo, hi))
    for j in reversed(range(len(edges))):
        a, b = edges[j]
        lo, hi = walk[j]
        walk[j] = max(lo, walk[j + 1][0] - b), min(hi, walk[j + 1][1] - a)
    return walk


def _path(
    boxes: Sequence[Band], edges: Sequence[Band], limits: dict[int, Band]
) -> list[int]:
    bounds = list(boxes)
    for i, (lo, hi) in limits.items():
        bounds[i] = max(lo, bounds[i][0]), min(hi, bounds[i][1])
    earliest = [a for a, b in _sweep(bounds, edges)]
    if not all(
        lo <= t <= hi for (lo, hi), t in zip(bounds, earliest, strict=True)
    ) or not all(
        a <= earliest[i + 1] - earliest[i] <= b for i, (a, b) in enumerate(edges)
    ):
        raise ArithmeticError("trajectory verification")
    return earliest


def ranges(boxes: Sequence[Band], edges: Sequence[Band], marks: dict[int, int]) -> dict:
    """Tight simultaneous center extrema, including all intervening records."""
    require(
        len(boxes) == len(edges) + 1
        and bool(marks)
        and all(0 <= j < len(boxes) for j in marks)
        and all(a <= b for a, b in edges),
        "path shape",
    )
    bounds = _sweep(boxes, edges)
    lower = [0]
    upper = [0]
    for a, b in edges:
        lower.append(lower[-1] + a)
        upper.append(upper[-1] + b)
    q = min(bounds[j][1] - z for j, z in marks.items())
    smallest = max(0, max(bounds[i][0] - z for i, z in marks.items()) - q)
    largest = 0
    witness: dict[int, Band] = {}
    ids = sorted(marks)
    first = ids[0]
    after = []
    # The pair projection is the elapsed band intersected with endpoint marginals.
    for offset, j in enumerate(ids):
        left, right = bounds[j]
        z = marks[j]
        after.append(
            min(right - left, upper[j] - upper[first] - lower[j] + lower[first])
        )
        for i in ids[:offset]:
            a, b = lower[j] - lower[i], upper[j] - upper[i]
            dz = z - marks[i]
            smallest = max(smallest, a - dz, dz - b)
            lo, hi = bounds[i]
            up = min(b, right - lo)
            down = max(a, left - hi)
            if up - dz > largest:
                largest = up - dz
                witness = {i: (lo, lo), j: (lo + up, lo + up)}
            if dz - down > largest:
                largest = dz - down
                witness = {i: (hi, hi), j: (hi + down, hi + down)}

    def actual(limits: dict[int, Band]) -> int:
        path = _path(boxes, edges, limits)
        offsets = [path[i] - v for i, v in marks.items()]
        return max(offsets) - min(offsets)

    if (
        actual({i: (v + q, v + q + smallest) for i, v in marks.items()}) != smallest
        or actual(witness) != largest
    ):
        raise ArithmeticError("placement span disagreement")
    # These two complete paths have the same first selected time.
    worst = max(after)
    j = ids[after.index(worst)]
    # Clamp to the first marginal as a later low edge need not be reachable
    # by extending at the minimum duration alone.
    x = min(bounds[first][1], bounds[j][0] - lower[j] + lower[first])
    for y in (bounds[j][0], bounds[j][0] + worst):
        _path(boxes, edges, {first: (x, x), j: (y, y)})
    return dict(min_span=smallest, max_span=largest, after_first=after)


def epoch_range(rows: Sequence[Sample]) -> dict:
    marks = {i: x.mark("mid") for i, x in enumerate(rows) if x.state() == 2}
    if not marks:
        return dict(selected=0)
    boxes = [(x.w.p.lo * TICK, x.w.p.hi * TICK) for x in rows]
    edges = []
    for prev, cur in zip(rows, rows[1:]):
        a, b = prev.w.p, cur.w.p
        ds, dt = b.soc - a.soc, b.tsf - a.tsf
        require(
            prev.w.epoch == cur.w.epoch
            and ds > 0
            and A * ds * 1000200 >= dt * 10**12
            and B * ds * 999800 <= dt * 10**12,
            "center rate hypothesis",
        )
        edges.append((A * ds, B * ds))
    v = ranges(boxes, edges, marks)
    widths = v.pop("after_first")
    return dict(
        selected=len(marks),
        **v,
        worst_after_first=max(widths),
        excluded_after_first=sum(w >= TARGET for w in widths),
    )


def transfer(
    rows: Sequence[Sample], start: int, end: int, p: int, seconds: int | None
) -> dict:
    """Pure design sensitivity. No tie is present in the original files."""
    require(p in (0, 5) and seconds in (None, 5, 10, 20), "design")
    anchor = None
    decisions = []
    ties = 0
    for s in rows:
        w = s.w
        if s.state() != 2:
            decisions.append(False)
            continue
        if (
            anchor is None
            or w.epoch != anchor.epoch
            or (seconds is not None and w.q - anchor.q >= seconds * HZ)
        ):
            anchor = w
            ties += 1
            radius = p * 10**6
        else:
            ds = w.p.soc - anchor.p.soc
            require(ds > 0, "bad transfer")
            radius = p * 10**6 + ds + 1_000_038
        decisions.append(radius < 25_000_000)
    return dict(ties=ties, **exposure(rows, start, end, decisions))


def _class(v: Sample) -> int:
    width = v.w.p.hi - v.w.p.lo
    if v.io < v.w.p.hi or not 1750 < width <= 3750:
        return -1
    return 175 + 50 * ((width - 1751) // 500)


def _bounds(a: Sample, b: Sample) -> Band:
    ds = b.w.p.soc - a.w.p.soc
    z = b.mark("mid") - a.mark("mid")
    lo = max(A * (ds - 1), (b.w.p.lo - a.w.p.hi) * TICK) - z
    hi = min(B * (ds + 1), (b.w.p.hi - a.w.p.lo) * TICK) - z
    require(ds > 1 and lo <= hi, "empty local band")
    return lo, hi


def _differences(values: list[tuple[int, int, int, int]]) -> dict:
    if not values:
        return dict(
            pairs=0, epochs=0, lower_span=None, upper_span=None, nominal_span=None
        )
    return dict(
        pairs=len(values),
        epochs=len({v[0] for v in values}),
        lower_span=max(0, max(v[1] for v in values) - min(v[2] for v in values)),
        upper_span=max(v[2] for v in values) - min(v[1] for v in values),
        nominal_span=max(v[3] for v in values) - min(v[3] for v in values),
    )


def local(rows: Sequence[Sample]) -> dict:
    stats = {
        str(w): {
            str(h): dict(pairs=0, supported=0, excluded=0, low_ps=0, high_ps=0)
            for h in HORIZONS
        }
        for w in (175, 225, 275, 325)
    }
    slopes = {w: [0, 0, 0, 0] for w in stats}
    inter: list[tuple[int, int, int, int]] = []
    split: list[tuple[int, int, int, int]] = []
    hashes = [
        sha256(f"B14.14A/split/{i}".encode()).digest()[0] & 1 for i in range(len(rows))
    ]
    seq = [_class(v) for v in rows]
    for j, b in enumerate(rows):
        if seq[j] < 0:
            continue
        for i in range(j - 1, -1, -1):
            a = rows[i]
            age = b.w.q - a.w.q
            if age > 30 * HZ or b.w.epoch != a.w.epoch:
                break
            if seq[i] < 0:
                continue
            lo, hi = _bounds(a, b)
            nominal = 1_000_038 * (b.w.p.soc - a.w.p.soc) - (
                b.mark("mid") - a.mark("mid")
            )
            if age <= 5 * HZ:
                for target, labels, classes in (
                    (inter, (seq[i], seq[j]), (225, 275)),
                    (split, (hashes[i], hashes[j]), (0, 1)),
                ):
                    if target is split and not (seq[i] == seq[j] == 225):
                        continue
                    if labels == classes:
                        target.append((a.w.epoch, lo, hi, nominal))
                    elif labels == classes[::-1]:
                        target.append((a.w.epoch, -hi, -lo, -nominal))
            if seq[i] != seq[j]:
                continue
            key = str(seq[i])
            for h in HORIZONS:
                if age <= h * HZ:
                    v = stats[key][str(h)]
                    v["pairs"] += 1
                    lower = max(0, lo, -hi)
                    upper = max(hi, -lo)
                    v["supported"] += int(upper <= TARGET)
                    v["excluded"] += int(lower > TARGET)
                    v["low_ps"] = max(v["low_ps"], lower)
                    v["high_ps"] = max(v["high_ps"], upper)
            if age <= 5 * HZ:
                dx = ((b.w.p.hi - b.w.p.lo) - (a.w.p.hi - a.w.p.lo)) * TICK
                total = slopes[key]
                total[0] += dx * dx
                total[1] += dx * nominal
                total[2] += min(dx * lo, dx * hi)
                total[3] += max(dx * lo, dx * hi)
    result: dict = dict(stats)
    for key, (den, c, lwr, upr) in slopes.items():
        result[key]["5"]["slope_micro"] = (
            None
            if not den
            else [
                round(F(c * 10**6, den)),
                floor(F(lwr * 10**6, den)),
                ceil(F(upr * 10**6, den)),
            ]
        )
    return dict(**result, interleaved=_differences(inter), split=_differences(split))


def study(rows: Sequence[Sample], start: int, end: int) -> dict:
    return dict(
        epochs=[
            epoch_range(list(r)) for _, r in groupby(rows, key=lambda x: x.w.epoch)
        ],
        local=local(rows),
        ties=[
            dict(uncertainty=p, refresh=h, **transfer(rows, start, end, p, h))
            for p in (0, 5)
            for h in (None, 5, 10, 20)
        ],
    )
