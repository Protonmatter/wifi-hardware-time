"""B14.13A. Retrospective translation at the later receipt, never a live clock."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction as F
from math import ceil

from .clock_closure import number
from .joint_fit import Point
from .joint_replay import Window
from .station_handoff import require

UNIT = 10**12  # exact integer units per microsecond
LOW = 999_800 * 1_000_037
HIGH = 1_000_200 * 1_000_039
J = 25 * UNIT
BASE = UNIT + 2 * J + HIGH + LOW


def _gap(n: int, dt: int) -> None:
    require(
        number(n)
        and n >= 2
        and number(dt)
        and dt > 0
        and LOW * (n - 1) - J - UNIT <= dt * UNIT <= HIGH * (n + 1) + J + UNIT,
        "incompatible anchor pair",
    )


def single_width(n: int) -> int:
    require(number(n) and n > 0, "event distance")
    return BASE + (HIGH - LOW) * n


def last_count(target: int) -> int:
    require(number(target) and target > 0, "target")
    return max(0, (2 * target * UNIT - BASE - 1) // (HIGH - LOW))


def bracket(n: int, dt: int, u: int) -> tuple[int, int]:
    """Two-sided interval relative to the left TSF word."""
    _gap(n, dt)
    require(number(u) and 0 < u < n, "not an interior word")
    lo = max(LOW * (u - 1) - J, dt * UNIT - J - HIGH * (n - u + 1))
    hi = min(UNIT + J + HIGH * (u + 1), (dt + 1) * UNIT + J - LOW * (n - u - 1))
    require(lo <= hi, "empty translation")
    return lo, hi


def count(n: int, dt: int, target: int) -> tuple[int, int]:
    """All N-1 interior words, with and without the opposite bound."""
    _gap(n, dt)
    near = min(n - 1, 2 * last_count(target))
    # min(hi)-max(lo) is the minimum of four differences.
    # In the two cross differences the event coordinate cancels.
    cross = min(
        UNIT + 2 * J + HIGH * (n + 2) - dt * UNIT,
        (dt + 1) * UNIT + 2 * J - LOW * (n - 2),
    )
    return near, n - 1 if cross < 2 * target * UNIT else near


def predict(left: Point, right: Point, soc: int) -> tuple[F, int, int]:
    """Estimate a masked TSF bin center using just S and the bounding pair."""
    require(number(soc) and left.hi < right.lo, "neighbor order")
    n = right.soc - left.soc
    u = soc - left.soc
    dt = right.tsf - left.tsf
    lo, hi = bracket(n, dt, u)
    return (
        left.tsf + F(1, 2) + F(dt * u, n),
        left.tsf * UNIT + lo,
        left.tsf * UNIT + hi,
    )


def _rank(values: list[int], percent: int) -> int | None:
    return sorted(values)[(len(values) * percent - 1) // 100] if values else None


def score(rows: Sequence[Window]) -> dict:
    """Diagnostic positions are counted separately from the withheld tags."""
    totals = {str(k): dict(near=0, both=0, all_gaps=0, mask_both=0) for k in (100, 250)}
    gaps = interior = misses = near_count = 0
    at_limit = 0
    errors = []
    waits = []
    distances = []
    whole_width = []
    for i, w in enumerate(rows):
        if not i:
            continue
        a = rows[i - 1]
        require(
            a.q < w.q and a.p.hi < w.p.lo and w.epoch in (a.epoch, a.epoch + 1),
            "sequence",
        )
        if a.epoch != w.epoch:
            continue
        n = w.p.soc - a.p.soc
        dt = w.p.tsf - a.p.tsf
        gaps += 1
        interior += n - 1
        for key, c in totals.items():
            one, two = count(n, dt, int(key))
            c["near"] += one
            c["both"] += two
            c["all_gaps"] += int(two == n - 1)
        if i < 2 or rows[i - 2].epoch != w.epoch:
            continue
        left = rows[i - 2].p
        guess, lo, hi = predict(left, w.p, a.p.soc)
        observed = a.p.tsf * UNIT + UNIT // 2
        misses += int(not lo <= observed <= hi)
        error = abs(guess - F(observed, UNIT))
        at_limit += int(error >= 100)
        errors.append(ceil(error * 10**9))
        distances.append(min(a.p.soc - left.soc, n))
        near_count += int(distances[-1] <= last_count(100))
        waits.append(w.q - a.q)
        whole_width.append(hi - lo)
        for key, c in totals.items():
            c["mask_both"] += int(hi - lo < 2 * int(key) * UNIT)
    return dict(
        gaps=gaps,
        interior=interior,
        thresholds=totals,
        masks=len(errors),
        mask_near100=near_count,
        min_distance=min(distances, default=None),
        center_outside=misses,
        mask_p95_nano_us=_rank(errors, 95),
        mask_max_nano_us=max(errors, default=None),
        over97=sum(t > 97 * 10**9 for t in errors),
        at_least100=at_limit,
        wait_p95_ticks=_rank(waits, 95),
        wait_max_ticks=max(waits, default=None),
        median_width=_rank(whole_width, 50),
    )


def excluded(n: int, duration: int, dt: int, target: int) -> int:
    """Closed-form count of central words with a constructive ambiguity.

    duration is in ps. Keep the event at u/n along a linear SoC path.
    Allow two base rates to change at the event. Add opposite transient
    discrepancies in separate histories, both zero at the anchors.
    """
    require(
        number(n)
        and n > 1
        and number(duration)
        and duration > 0
        and number(dt)
        and number(target)
        and target > 25,
        "witness domain",
    )
    swing = duration * 200
    shift = abs(dt * UNIT - duration * 10**6)
    require(shift <= swing, "no continuous center path")
    margin = target * UNIT - J
    if swing - shift < 2 * margin:
        return 0
    first = (n * margin + swing - 1) // swing
    return max(0, n - 2 * first + 1)


def converse(rows: Sequence[Window]) -> dict:
    """Supplementary, full-epoch construction, unavailable for live use."""
    from itertools import groupby
    from .correction_motion import translation

    result = {str(k): dict(excluded=0, gaps=0, undecided=0) for k in (100, 250)}
    for _, part in groupby(rows, key=lambda x: x.epoch):
        segment = list(part)
        times, _ = translation(segment)
        for i in range(1, len(segment)):
            x, y = segment[i - 1].p, segment[i].p
            n, dt = y.soc - x.soc, y.tsf - x.tsf
            d = times[i] - times[i - 1]
            for key, z in result.items():
                k = int(key)
                fail = excluded(n, d, dt, k)
                _, accepted = count(n, dt, k)
                # Witnesses occupy the center. Sufficient positions are
                # either both ends, or the complete gap.
                unknown = n - 1 - accepted - fail
                if unknown < 0:
                    raise ArithmeticError("witness overlaps support")
                z["excluded"] += fail
                z["gaps"] += int(fail > 0)
                z["undecided"] += unknown
    return result


def pattern(points: Sequence[Point]) -> dict:
    """Exploratory index-spacing comparison. Selection precedes rounding."""
    require(len(points) == 5, "five points")
    gaps = [b.soc - a.soc for a, b in zip(points, points[1:])]
    require(min(gaps) > 1, "nonpositive spacing")
    out = []
    c = points[2]
    for h in (1, 2):
        a, b = points[2 - h], points[2 + h]
        slope = F(b.tsf - a.tsf, b.soc - a.soc)
        error = abs(c.tsf - a.tsf - slope * (c.soc - a.soc))
        out.append((error, 1 + abs(slope)))
    (one, e1), (two, e2) = out
    selected = two >= 30
    return dict(
        regular=max(gaps) <= 1050000 and 10 * max(gaps) <= 11 * min(gaps),
        ratio_ppm=int(10**6 * one / two) if selected else None,
        error1_nano_us=ceil(one * 10**9),
        error2_nano_us=ceil(two * 10**9),
        low=selected and 5 * one <= 3 * two,
        high=selected and 5 * one >= 4 * two,
        forced=two - e2 >= 30 and 5 * (one - e1) >= 4 * (two + e2),
    )


def decimation(rows: Sequence[Window]) -> dict:
    """Never feed a masked-word label back into the prefix forecast."""
    data = []
    closest = None
    near = 0
    for i, w in enumerate(rows):
        if i and rows[i - 1].epoch == w.epoch:
            gap = w.p.soc - rows[i - 1].p.soc
            closest = gap if closest is None else min(closest, gap)
            near += int(gap <= last_count(100))
        if 2 <= i < len(rows) - 2 and rows[i - 2].epoch == rows[i + 2].epoch:
            x = pattern([z.p for z in rows[i - 2 : i + 3]])
            data.append(dict(ordinal=i + 1, **x))

    def summarize(v: list[dict]) -> dict:
        tails = [x for x in v if x["ratio_ppm"] is not None]
        high = sum(x["high"] for x in tails)
        low = sum(x["low"] for x in tails)
        decision = (
            "risk" if high else "low" if low == len(tails) >= 5 else "inconclusive"
        )
        return dict(
            tested=len(v),
            tails=tails,
            high=high,
            low=low,
            decision=decision,
            forced=sum(x["forced"] for x in tails),
        )

    return dict(
        min_distance=closest,
        near=near,
        all=summarize(data),
        short=summarize([x for x in data if x["regular"]]),
    )


def shape_control() -> dict:
    """At one-second spacings, the same word sequence can give rho=1."""
    ds = 999962
    require(1000037 * ds <= 10**12 <= 1000039 * ds, "illustrative spacing")
    rates = [0, 120, 0]
    area = (rates[0] + 2 * rates[1] + rates[2]) // 4
    smooth = [0, 0, area, area, area]
    step = [0, 0, 60, 60, 60]
    points = [
        Point(i * 10**7, i * 10**7, 10**6 * i + x, ds * i) for i, x in enumerate(smooth)
    ]
    if smooth != step or pattern(points)["ratio_ppm"] != 10**6:
        raise ArithmeticError("shape control")
    return dict(
        endpoints_us=smooth, smooth_peak_ppm=max(rates), step_exceeds_j=area * UNIT > J
    )


def explanations(points: Sequence[Point], spread_ns: int) -> dict:
    """Post-selection affine sensitivities. Group shifts are unrestricted."""
    require(
        len(points) == 5
        and number(spread_ns)
        and all(x.hi < y.lo and x.soc + 1 < y.soc for x, y in zip(points, points[1:])),
        "local timing window",
    )
    tolerance = 1 + F(spread_ns, 1000)

    def fits(labels: Sequence[object]) -> bool:
        lo, hi = F(LOW, UNIT), F(HIGH, UNIT)
        for i, b in enumerate(points):
            for j, a in enumerate(points[:i]):
                if labels[i] != labels[j]:
                    continue
                ds, dt = b.soc - a.soc, b.tsf - a.tsf
                lo = max(lo, (dt - tolerance) / (ds + 1))
                hi = min(hi, (dt + tolerance) / (ds - 1))
        return lo <= hi

    return dict(
        single=fits([0] * 5),
        cuts=[k for k in range(1, 5) if fits([i >= k for i in range(5)])],
        center=fits([0, 0, 1, 0, 0]),
    )


def localize(rows: Sequence[Window], tails: Sequence[dict]) -> list[dict]:
    """Reuse the preceding secant for both signed errors, before refitting."""
    from bisect import bisect_right
    from .current_projection import HZ

    out = []
    qs = [w.q for w in rows]
    for case in tails:
        if not case["high"]:
            continue
        i = case["ordinal"] - 1
        require(
            2 <= i < len(rows) - 2 and rows[i - 2].epoch == rows[i + 2].epoch, "tail"
        )
        pts = [w.p for w in rows[i - 2 : i + 3]]
        k = bisect_right(qs, qs[i - 1] - 60 * HZ, 0, i) - 1
        residual = None
        if k >= 0 and rows[k].epoch == rows[i].epoch:
            p = rows[k].p
            rate = F(pts[1].tsf - p.tsf, pts[1].soc - p.soc)
            residual = [
                round(10**9 * (b.tsf - a.tsf - rate * (b.soc - a.soc)))
                for a, b in ((pts[1], pts[2]), (pts[2], pts[3]))
            ]
        out.append(
            dict(
                ordinal=i + 1,
                signed_nano_us=residual,
                fits={str(ns): explanations(pts, ns) for ns in (0, 25000, 45004)},
            )
        )
    return out
