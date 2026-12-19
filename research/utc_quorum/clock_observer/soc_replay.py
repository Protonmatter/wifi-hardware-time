"""Compare calibration choices on the original settlement grid, without clock writes."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import replace
from math import floor, ceil
from typing import Sequence

from . import soc_clock as sc, soc_predict as points
from .application import number, require


def width_stats(widths: list[int]) -> dict:
    # Widths here are half-spans in hundredths of a nanosecond.
    return points.summary(widths, 100)


def _targets(stats: dict) -> bool:
    return bool(
        stats["n"]
        and stats["median_ns"] <= 75_000
        and stats["p95_ns"] <= 100_000
        and stats["p99_ns"] <= 150_000
    )


def grid_report(
    rows: Sequence[sc.Tag],
    windows: Sequence[sc.Span],
    shift: int,
    *,
    cuts: Sequence[int] = (),
    test_from: int = 0,
) -> dict:
    """Original causal-arrival v3 envelope, restricted to serial deliveries.

    Only calibration inputs differ by lane. A full-session fit has future
    information regardless of how this function chooses the settlement time.
    """
    sc.validate(rows)
    n = len(rows)
    require(n == len(windows) and number(test_from) and test_from < n, "window count")
    require(
        all(number(c) and 0 < c < n for c in cuts) and list(cuts) == sorted(set(cuts)),
        "cuts",
    )
    starts = [0] * n
    for i, c in enumerate(cuts):
        stop = cuts[i + 1] if i + 1 < len(cuts) else n
        starts[c:stop] = [c] * (stop - c)
    left = []
    right = []
    for row, pair in zip(rows, windows, strict=True):
        require(type(pair) is tuple and len(pair) == 2, "malformed enclosure")
        a, b = pair
        require(
            number(a) and number(b) and row.lo <= a <= b <= row.hi + 1, "bad enclosure"
        )
        left.append(a)
        right.append(b)
    grid = sc.grid(rows, shift)
    widths: list[int] = []
    waits: list[int] = []
    block: list[int] = []
    training = boundary = inconsistent = 0
    convergence = None
    last_segment = -1
    for q in grid:
        before = bisect_left(right, q + 1) - 1
        after = bisect_left(left, q + 1)
        if before < 0 or after == n or starts[before] != starts[after]:
            boundary += 1
            block.clear()
            continue
        if starts[before] != last_segment:
            # At high sample rates a reset can fall between two whole grid brackets.
            block.clear()
            last_segment = starts[before]
        # Include both sides, plus every available neighbor within 10 s.
        # Original inclusive upper tick is the closed endpoint minus one.
        first = max(starts[before], min(before, bisect_left(right, q - 10 * sc.HZ + 1)))
        if first < test_from:
            training += 1
            block.clear()
            continue
        low = high = 0
        for j in range(first, after + 1):
            a = q - right[j]
            b = q - left[j]
            # Exact 0.09998 and 0.10002 us/tick. Include TSF bin and ±25 us.
            lo = (rows[j].tsf - 25) * 50_000 + 5000 * a - abs(a)
            hi = (rows[j].tsf + 26) * 50_000 + 5000 * b + abs(b)
            low = lo if j == first else max(lo, low)
            high = hi if j == first else min(hi, high)
        if low > high:
            inconsistent += 1
            block.clear()
            continue
        widths.append(high - low)
        waits.append((rows[after].ready - q) * 100)
        if convergence is None:
            block.append(high - low)
            if len(block) > 60:
                block.pop(0)
            if len(block) == 60 and _targets(width_stats(block)):
                convergence = (rows[after].ready - rows[0].lo + sc.HZ - 1) // sc.HZ
    stats = width_stats(widths)
    return dict(
        planned=len(grid),
        training=training,
        boundary=boundary,
        inconsistent=inconsistent,
        settled=len(widths),
        convergence_s=convergence,
        wait_p95_ns=points.summary(waits, 1)["p95_ns"],
        meets_thresholds=(
            not test_from
            and not inconsistent
            and 1000 * len(widths) >= 995 * len(grid)
            and _targets(stats)
            and convergence is not None
            and convergence <= 300
        ),
        **stats,
    )


def _info(region: sc.Region) -> dict:
    lo, hi = region.rates
    return dict(
        vertices=len(region.vertices),
        low_ppt=floor((lo / 10 - 1) * points.PPT),
        high_ppt=ceil((hi / 10 - 1) * points.PPT),
    )


def evaluate(rows: Sequence[sc.Tag]) -> dict:
    groups = sc.segments(rows)
    require(len(rows) >= 4, "short recording")
    grids: dict[str, dict] = {}
    raw = [r.window for r in rows]

    def score(
        label: str, spans: list[sc.Span], cuts: Sequence[int] = (), test: int = 0
    ) -> None:
        grids[label] = {
            key: grid_report(rows, spans, phase, cuts=cuts, test_from=test)
            for key, phase in (("aligned", 0), ("shifted", sc.HZ // 2))
        }
        grids[label]["capture"] = points.summary(
            [(u - lower) * 50 for lower, u in spans[test:]], 1
        )

    score("original", raw)
    full = sc.fit(rows)
    score("full", [full.narrow(r) for r in rows])
    score("skew_10us", [full.narrow(r, 100) for r in rows])
    flex = sc.fit(rows, 50)
    score("wander_5us", [flex.narrow(r, 50) for r in rows])
    score("prefix", sc.prefix(rows))
    mid = len(rows) // 2
    first = sc.fit(rows[:mid])
    score("held_out", raw[:mid] + [first.narrow(r) for r in rows[mid:]], test=mid)
    score("held_out_raw", raw, test=mid)

    restarts = []
    past: list[sc.Span] = []
    retrospective: list[sc.Span] = []
    for group in groups:
        if past:
            restarts.append(len(past))
        past.extend(sc.prefix(group))
        fit = sc.fit(group) if len(group) > 1 else None
        retrospective.extend(fit.narrow(r) if fit else r.window for r in group)
    score("reset", past, restarts)
    score("reset_full", retrospective, restarts)
    direct = None
    if all(b.tsf - a.tsf > 1 for a, b in zip(rows, rows[1:])):
        try:
            direct = _info(sc.fit([replace(r, soc=r.tsf) for r in rows]))
        except sc.Incompatible:
            pass
    width_pass = all(
        grids["reset"][k]["meets_thresholds"] for k in ("aligned", "shifted")
    )
    return dict(
        nominal_gap_ticks=sc.nominal_gap(rows),
        soc_rate=_info(full),
        direct_tsf_rate=direct,
        segments=list(map(len, groups)),
        warmup_fallback=sum(min(2, len(g)) for g in groups),
        width_pass=width_pass,
        grids=grids,
        ambiguity=dict(
            submission=sc.ambiguity(rows, False),
            command_hypothesis=sc.ambiguity(rows, True),
        ),
    )
