"""B14.9A. Exact offline source and timing hypotheses. No acquisition interfaces."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product
from typing import Sequence

from .clock_closure import TICK, SLOW, FAST, PPM, number
from .station_handoff import require

MS = 10_000
SHIFT = (-2000, -1000, 0, 1000, 2000)
GAP = (450, 550)
FIRST = (5750, 6350)
SECOND = (5150, 5900)
Band = tuple[int, int]
# lower <= time[j] - time[i] <= upper, with time[n] the fixed origin.
Edge = tuple[int, int, int, int]


@dataclass(frozen=True)
class Point:
    at: int
    tsf: int
    soc: int
    lo: int | None = None

    def __post_init__(self) -> None:
        require(
            all(number(v) for v in (self.at, self.tsf, self.soc))
            and (self.lo is None or number(self.lo) and self.lo <= self.at),
            "point",
        )


def ordered(times: Sequence[int]) -> None:
    require(
        all(number(x) for x in times) and all(x < y for x, y in zip(times, times[1:])),
        "event order or tie",
    )


def candidates(reports: Sequence[int], commands: Sequence[int], ms: int) -> list[int]:
    """No diagnostic action in the preceding closed interval. Ownership is unknown."""
    ordered(reports)
    ordered(commands)
    require(number(ms) and ms in (2, 20, 100), "exclusion window")
    return [
        t
        for t in reports
        if bisect_left(commands, t - ms * MS) == bisect_right(commands, t)
    ]


def windows(
    anchors: Sequence[int],
    events: Sequence[int],
    limits: Band,
    coverage: Band,
    shift: int = 0,
) -> list[tuple[int, int] | None]:
    """Closed windows with half-open index ranges. Never clip an incomplete window."""
    ordered(anchors)
    ordered(events)
    require(
        limits[0] <= limits[1] and coverage[0] < coverage[1] and type(shift) is int,
        "window order",
    )
    result: list[tuple[int, int] | None] = []
    for t in anchors:
        a, b = t + (limits[0] + shift) * MS, t + (limits[1] + shift) * MS
        result.append(
            None
            if a < coverage[0] or b > coverage[1]
            else (bisect_left(events, a), bisect_right(events, b))
        )
    return result


def relationships(
    anchors: Sequence[int],
    events: Sequence[int],
    limits: Band,
    coverage: Band,
    shift: int = 0,
) -> dict:
    spans = windows(anchors, events, limits, coverage, shift)
    used = [0] * (len(events) + 1)
    # Even a clipped window can compete for an observed target.
    for t in anchors:
        used[bisect_left(events, t + (limits[0] + shift) * MS)] += 1
        used[bisect_right(events, t + (limits[1] + shift) * MS)] -= 1
    for j in range(1, len(events)):
        used[j] += used[j - 1]
    unique = [
        events[v[0]] - t
        for t, v in zip(anchors, spans, strict=True)
        if v and v[1] == v[0] + 1 and used[v[0]] == 1
    ]
    missing = sum(1 for v in spans if v and v[0] == v[1])
    censored = spans.count(None)
    return dict(
        anchors=len(anchors),
        targets=len(events),
        censored=censored,
        missing=missing,
        ambiguous=len(anchors) - missing - censored - len(unique),
        unique=len(unique),
        unclaimed=sum(x == 0 for x in used[:-1]),
        reused=sum(x > 1 for x in used[:-1]),
        delay_range_ticks=[min(unique), max(unique)] if unique else None,
    )


def template(
    starts: Sequence[int],
    events: Sequence[int],
    coverage: Band,
    shift: int = 0,
    *,
    lookback: int = 0,
) -> tuple[dict, list[tuple[int, int, int]]]:
    """Match independently of callback times, TSF signs and scan completion."""
    require(number(lookback) and lookback <= 100, "command lookback")
    spans = windows(starts, events, (0, 650), coverage, shift)
    spans = [
        span if t + (shift - lookback) * MS >= coverage[0] else None
        for t, span in zip(starts, spans, strict=True)
    ]
    proposals = []
    empty = partial = ambiguous = 0
    for t, span in zip(starts, spans, strict=True):
        if span is None:
            continue
        lo, hi = span
        mark = t + shift * MS
        if hi == lo:
            empty += 1
        elif hi == lo + 1:
            partial += 1
        elif (
            hi == lo + 2
            and events[lo] - mark <= 100 * MS
            and events[lo + 1] - mark >= 400 * MS
            and (GAP[0] * MS <= events[lo + 1] - events[lo] <= GAP[1] * MS)
        ):
            proposals.append((mark, events[lo], events[lo + 1]))
        else:
            ambiguous += 1
    # Count all competing claims including those from censored windows.
    owners = [0] * (len(events) + 1)
    for t in starts:
        owners[bisect_left(events, t + shift * MS)] += 1
        owners[bisect_right(events, t + (shift + 650) * MS)] -= 1
    for i in range(1, len(events)):
        owners[i] += owners[i - 1]
    matches = [
        row
        for row in proposals
        if all(owners[bisect_left(events, q)] == 1 for q in row[1:])
    ]
    return dict(
        starts=len(starts),
        candidates=len(events),
        censored=spans.count(None),
        empty=empty,
        single=partial,
        other=ambiguous,
        shared=len(proposals) - len(matches),
        matched=len(matches),
        unmatched_candidates=len(events) - 2 * len(matches),
    ), matches


def pair(a: Point, b: Point) -> dict:
    """Observation pair only. No command time or SoC value enters the age bound."""
    gap = b.at - a.at
    dt, ds = b.tsf - a.tsf, b.soc - a.soc
    require(gap > 1 and dt > 0 and ds > 1, "pair discontinuity")
    # Minimize age of the second read by placing the first at its latest
    # possible time and allowing the longest TSF duration at the slow rate.
    age = (gap - 1) * TICK * (PPM - 200) - (dt + 26) * 10**12
    return dict(
        gap_ticks=gap,
        in_band=GAP[0] * MS <= gap <= GAP[1] * MS,
        soc_minus_tsf_us=ds - dt,
        log_minus_tsf_ticks=gap - 10 * dt,
        second_age_lower_ps=max(0, age // (PPM - 200)),
        soc_simultaneous_rejected=(dt + 26) * 10**12 < (ds - 1) * SLOW * (PPM - 200)
        or (dt - 26) * 10**12 > (ds + 1) * FAST * (PPM + 200),
    )


def path(n: int, edges: Sequence[Edge]) -> list[int] | None:
    """Exact sparse elimination of integer difference constraints.

    Eliminate vertices in time order, keeping the origin until last.
    Through k, bounds i→k and k→j imply their sum for i→j. Restore k
    in reverse by intersecting the retained one-dimensional bounds.
    """
    require(number(n) and 1 <= n <= 8000 and len(edges) <= 5 * n, "graph size")
    graph: list[dict[int, Band]] = [{} for _ in range(n + 1)]

    def join(i: int, j: int, a: int, b: int) -> bool:
        if j in graph[i]:
            x, y = graph[i][j]
            a, b = max(x, a), min(y, b)
        if a > b:
            return False
        graph[i][j] = (a, b)
        graph[j][i] = (-b, -a)
        return True

    for i, j, a, b in edges:
        require(
            number(i)
            and number(j)
            and i <= n
            and j <= n
            and i != j
            and type(a) is int
            and type(b) is int,
            "invalid difference",
        )
        if not join(i, j, a, b):
            return None
    for k in range(n):
        local = list(graph[k].items())
        require(0 < len(local) <= 16, "disconnected or dense elimination")
        for idx, (i, (a, b)) in enumerate(local):
            del graph[i][k]
            for j, (c, d) in local[idx + 1 :]:
                if not join(i, j, c - b, d - a):
                    return None
    values = [0] * (n + 1)
    for k in reversed(range(n)):
        lo = max(values[j] - b for j, (a, b) in graph[k].items())
        hi = min(values[j] - a for j, (a, b) in graph[k].items())
        if lo > hi:
            raise ArithmeticError("empty restoration")
        values[k] = (lo + hi) // 2
    if any(not a <= values[j] - values[i] <= b for i, j, a, b in edges):
        raise ArithmeticError("invalid trajectory")
    return values[:-1]


def model(
    points: Sequence[Point], alternate: frozenset[int], ppm: int, jump: int, outer: bool
) -> list[int] | None:
    """At most two independent TSF sources and one common SoC time path."""
    n = len(points)
    require(
        2 <= n <= 8000
        and points[0].lo is not None
        and points[-1].lo is not None
        and type(ppm) is int
        and ppm in (100, 200)
        and type(jump) is int
        and jump in (0, 25)
        and type(outer) is bool
        and all(number(i) and i < n and points[i].lo is None for i in alternate),
        "source model",
    )
    ordered([v.at for v in points])
    edges: list[Edge] = []
    last: dict[bool, int] = {}
    for i, v in enumerate(points):
        # An extra has no request lower bound. Its predecessor is constrained
        # only by the assumed ordered common SoC path.
        edges.append((n, i, 0 if v.lo is None else v.lo * TICK, (v.at + 1) * TICK))
        if i:
            ds = v.soc - points[i - 1].soc
            require(ds > 1, "SoC generation or order")
            edges.append((i - 1, i, (ds - int(outer)) * SLOW, (ds + int(outer)) * FAST))
        bank = i in alternate
        if bank in last:
            j = last[bank]
            dt = v.tsf - points[j].tsf
            spread = jump + int(outer)
            a, b = (dt - spread) * 10**12, (dt + spread) * 10**12
            # Outward independent difference bins give only a necessary
            # test. Inward rounding certifies a specific integer-ps path.
            low = a // (PPM + ppm) if outer else -(-a // (PPM + ppm))
            high = -(-b // (PPM - ppm)) if outer else b // (PPM - ppm)
            edges.append((j, i, max(1, low), high))
        last[bank] = i
    return path(n, edges)


def pulse(
    points: Sequence[Point],
    times: Sequence[int],
    alternate: frozenset[int],
    ppm: int,
    jump: int,
) -> list[list[int]]:
    """Construct another history with the same tags and time coordinates."""
    require(
        len(times) == len(points) and not ({0, len(points) - 1} & alternate),
        "unbracketed",
    )
    base = [F(p.tsf) for p in points]
    regular = [i for i in range(len(points)) if i not in alternate]
    for i, j in zip(regular, regular[1:]):
        for k in range(i + 1, j):
            base[k] = base[i] + (base[j] - base[i]) * F(
                times[k] - times[i], times[j] - times[i]
            )
    corrections = [F(p.tsf) - v for p, v in zip(points, base, strict=True)]
    for k, p in enumerate(points):
        if base[k] + corrections[k] != p.tsf or (k not in alternate and corrections[k]):
            raise ArithmeticError("offset reconstruction")
        if k:
            delta = times[k] - times[k - 1]
            if (
                delta <= 0
                or abs((base[k] - base[k - 1]) * 10**12 - delta * PPM)
                > delta * ppm + jump * 10**12
            ):
                raise ArithmeticError("base clock path")
    return [[x.numerator, x.denominator] for x in corrections]


def solve(
    points: Sequence[Point], first: set[int], ppm: int, jump: int, outer: bool
) -> dict:
    extras = [i for i, v in enumerate(points) if v.lo is None]
    require(len(extras) <= 8 and first <= set(extras), "assignment size")
    modes = {
        "one": set(),
        "first": first,
        "second": set(extras) - first,
        "all": set(extras),
    }
    answers: list[dict] = []
    witness = None
    for pattern in product((0, 1), repeat=len(extras)):
        alt = frozenset(i for i, bit in zip(extras, pattern, strict=True) if bit)
        times = model(points, alt, ppm, jump, outer)
        if times is None:
            continue
        changes = sum((i in alt) != (i - 1 in alt) for i in range(1, len(points)))
        answers.append(
            dict(
                mask="".join(map(str, pattern)),
                count=len(alt),
                changes=changes,
                modes=[name for name, target in modes.items() if target == alt],
            )
        )
        if not outer and alt == first and alt:
            offsets = pulse(points, times, alt, ppm, jump)
            witness = dict(
                offsets_us=[offsets[i] for i in extras],
                updates=sum(x != y for x, y in zip(offsets, offsets[1:])),
                labels=changes,
            )
    return dict(
        extras=len(extras),
        tried=1 << len(extras),
        solutions=answers,
        min_alternate=min((v["count"] for v in answers), default=None),
        min_changes=min((v["changes"] for v in answers), default=None),
        pulse=witness,
    )


def cache_context(
    live: Sequence[dict], cache: Sequence[dict], events: Sequence[int], loss: int = 0
) -> dict:
    """Cross-check private association bytes. Return no identity or absolute time."""
    import hashlib
    import re

    ordered(events)
    links = [v for v in live if v["kind"] == "connection"]
    health = [v for v in live if v["kind"] == "health"]
    require(
        bool(links)
        and bool(health)
        and number(loss)
        and all(
            v["connected"] is True
            and v["changed"] is False
            and v["query_status"] == 0
            and re.fullmatch("[0-9a-fA-F]{12}", v["association"])
            for v in links
        ),
        "link record",
    )
    ids = {hashlib.sha256(bytes.fromhex(x["association"])).hexdigest() for x in links}
    require(
        len(ids) == 1
        and all(
            v["query_status"] == 0
            and number(v["events_lost"])
            and v["events_lost"] <= loss
            and v["log_buffers_lost"] == v["real_time_buffers_lost"] == 0
            for v in health
        ),
        "association or health",
    )
    q = [v["qpc"] for v in links]
    ordered(q)
    ordered([v["qpc"] for v in health])
    begin = [v["qpc_before"] for v in cache]
    end = [v["qpc_after"] for v in cache]
    ordered(begin)
    ordered(end)
    require(
        all(
            v["bssid_sha256"] in ids
            and number(v["ap_tsf_us"])
            and v["qpc_before"] <= v["qpc_after"]
            and (not i or end[i - 1] < begin[i])
            for i, v in enumerate(cache)
        ),
        "cache identity or bracket",
    )

    def brackets(left: Sequence[int], right: Sequence[int], t: int) -> dict:
        prev = bisect_left(right, t) - 1
        nxt = bisect_right(left, t)
        return dict(
            before_ticks=t - right[prev] if prev >= 0 else None,
            after_ticks=left[nxt] - t if nxt < len(left) else None,
            overlap=nxt > prev + 1,
        )

    return dict(
        connections=len(q),
        health=len(health),
        cache=len(cache),
        same_association=True,
        nonadvancing_peer=sum(
            a["ap_tsf_us"] >= b["ap_tsf_us"] for a, b in zip(cache, cache[1:])
        ),
        max_link_gap_ticks=max((b - a for a, b in zip(q, q[1:])), default=None),
        max_cache_gap_ticks=max((b - a for a, b in zip(end, begin[1:])), default=None),
        context=[
            dict(link=brackets(q, q, t), cache=brackets(begin, end, t)) for t in events
        ],
    )


def last_health(live: Sequence[dict]) -> int:
    # The stop marker can follow deregistration. Use the last successful
    # controller check to avoid claiming observation through teardown.
    checks = [
        x["qpc"] for x in live if x["kind"] == "health" and x["query_status"] == 0
    ]
    require(bool(checks) and checks[-1] <= live[-1]["qpc"], "missing final health")
    return checks[-1]


def check_constants() -> None:
    require(
        (TICK, SLOW, FAST, PPM, MS) == (100000, 1000037, 1000039, 1000000, 10000),
        "clock constants",
    )


def notifications(
    live: Sequence[dict],
    first: Sequence[int],
    second: Sequence[int],
    controls: Sequence[int],
    *,
    loss: int = 0,
) -> dict:
    """Retrospective matches. Callback QPC is the output mark, never a predictor."""
    require(
        len(first) == len(second)
        and live[0]["kind"] == "ready"
        and live[0]["perf_frequency_hz"] == 10_000_000
        and live[-1]["kind"] == "observer_stopped"
        and live[-1]["process_status"] == 0
        and number(loss)
        and (
            (live[-1]["close_status"] == 0 and live[-1]["failed"] is False)
            or (
                loss == 425
                and live[-1]["close_status"] == 7007
                and live[-1]["failed"] is True
            )
        ),
        "incomplete observer",
    )
    coverage = (live[0]["qpc"], last_health(live))
    ordered(coverage)
    life = [x for x in live if x["kind"] == "lifecycle"]
    require(
        all(
            x["invalidates"] is False
            and number(x["source"])
            and number(x["code"])
            and number(x["qpc"])
            and coverage[0] <= x["qpc"] <= x["received_qpc"] <= live[-1]["received_qpc"]
            for x in life
        ),
        "lifecycle or epoch",
    )
    complete, refresh = (
        [x["qpc"] for x in life if x["source"] == 8 and x["code"] == k] for k in (7, 26)
    )
    ordered(complete)
    ordered(refresh)

    def check(events: Sequence[int]) -> dict:
        def compare(labels: Sequence[int], bounds: Band) -> dict:
            return {
                str(step): relationships(labels, events, bounds, coverage, step)
                for step in SHIFT
            } | {
                "earlier": relationships(
                    labels, events, (-bounds[1], -bounds[0]), coverage
                )
            }

        return dict(
            first=compare(first, FIRST),
            second=compare(second, SECOND),
            controls=relationships(controls, events, FIRST, coverage),
        )

    return dict(
        complete=len(complete),
        refresh=len(refresh),
        other=len(life) - len(complete) - len(refresh),
        completion_to_refresh=relationships(complete, refresh, (0, 1), coverage),
        completed=check(complete),
        refreshed=check(refresh),
    )


@dataclass(frozen=True)
class Evidence:
    """Synthetic observations. Tokens represent independent sources, not trust."""

    trigger: int
    echo: int
    report_class: str
    event: int
    bank: int
    generation: int
    effective: int
    until: int
    available: int
    origin: str
    offset_ps: int
    error_ps: int


def discriminate(
    v: Evidence,
    trigger: int,
    at: int,
    generation: int,
    bank: int,
    offset_ps: int,
    *,
    earliest: int,
    expected_class: str,
) -> str:
    require(
        all(
            number(x)
            for x in (
                v.trigger,
                v.echo,
                v.event,
                v.bank,
                v.generation,
                v.effective,
                v.until,
                v.available,
                v.error_ps,
                at,
                earliest,
                trigger,
                generation,
                bank,
            )
        )
        and type(v.offset_ps) is int
        and type(offset_ps) is int
        and earliest <= at
        and expected_class in ("autonomous", "solicited"),
        "evidence types",
    )
    if (
        v.trigger != trigger
        or v.echo != trigger
        or v.origin != "independent"
        or v.report_class not in ("solicited", "autonomous")
        or v.generation != generation
        or not v.event <= v.available <= at
        or not v.effective <= v.event < v.until
    ):
        return "unresolved"
    if v.report_class != expected_class:
        return "different_class"
    if v.event < earliest:
        return "stale"
    if v.bank != bank:
        return "different_bank"
    if abs(v.offset_ps - offset_ps) > v.error_ps:
        return "different_offset"
    return "compatible"
