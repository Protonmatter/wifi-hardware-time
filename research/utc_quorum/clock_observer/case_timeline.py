"""B14.14A. Separate host-only ranking from retrospective case evidence."""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction as F
from hashlib import sha256
from statistics import median_low
from typing import Any

from .clock_closure import number
from .placement_states import HZ, Sample
from .station_handoff import require

CASES = {146: (), 289: (), 297: (), 3585: (3180, 3257, 3381), 3589: (2217,)}


def score(rows: Sequence[Sample], i: int) -> F | None:
    """Readable by Q. Never use the new stop, counters, processing or suffix."""
    if i < 30 or rows[i].w.epoch != rows[i - 30].w.epoch:
        return None
    ref = [v.features() for v in rows[i - 30 : i]]
    result = F(0)
    for point, col in zip(rows[i].features(), zip(*ref, strict=True), strict=True):
        m = median_low(col)
        mad = max(10, median_low([abs(v - m) for v in col]))
        result = max(result, F(abs(point - m), mad))
    return result


def _key(purpose: str, attempts: int, index: int, c: int = 0) -> str:
    return sha256(
        f"B14.14A/{purpose}/{attempts}/{c}/{index}".encode("ascii")
    ).hexdigest()


def _order(v: dict) -> tuple[F, str]:
    return -F(*v["score"]), _key("rank", v["attempts"], v["ordinal"])


def _gap(rows: Sequence[Sample], i: int) -> int:
    gap = rows[i].w.p.lo - rows[i - 1].w.p.lo
    return -1 if gap < 9 * HZ // 10 else int(gap > 11 * HZ // 10)


def panel(rows: Sequence[Sample], targets: Sequence[int], attempts: int) -> dict:
    """Population is chosen retrospectively. Each score has prefix-only inputs."""
    eligible = [
        i for i in range(2, len(rows) - 2) if rows[i - 2].w.epoch == rows[i + 2].w.epoch
    ]
    scores = {i: v for i in eligible if (v := score(rows, i)) is not None}
    order = sorted(scores, key=lambda i: (-scores[i], _key("rank", attempts, i + 1)))
    ranks = {i: j for j, i in enumerate(order, 1)}
    require(
        len(set(targets)) == len(targets)
        and all(number(t) and t - 1 in scores for t in targets),
        "case selection",
    )
    selected: set[int] = set()
    out = []
    for t in targets:
        center = t - 1
        candidates = [
            k
            for k in order
            if k not in selected
            and all(abs(u - 1 - k) > 2 for u in targets)
            and rows[k].w.epoch == rows[center].w.epoch
            and _gap(rows, k) == _gap(rows, center)
        ]
        require(len(candidates) >= 9, "insufficient decoys")
        choices = sorted(candidates, key=lambda k: _key("decoy", attempts, k + 1, t))[
            :9
        ]
        for i in [center, *choices]:
            q = scores[i]
            selected.add(i)
            out.append(
                dict(
                    attempts=attempts,
                    ordinal=i + 1,
                    matched_to=t,
                    case=i == center,
                    score=[q.numerator, q.denominator],
                    session_rank=ranks[i],
                    host_ticks=list(rows[i].features()),
                )
            )
    return dict(
        five_word=len(eligible), ranked=len(order), panel=sorted(out, key=_order)
    )


def rank(panels: Sequence[dict]) -> dict:
    data = sorted([v for p in panels for v in p["panel"]], key=_order)
    require(
        len({(d["attempts"], d["ordinal"]) for d in data}) == len(data), "decoy reuse"
    )
    return dict(
        pool=len(data),
        hits=sum(v["case"] for v in data[:4]),
        top=data[:4],
        case_ranks=[i for i, v in enumerate(data, 1) if v["case"]],
    )


def around(
    marks: Sequence[tuple[int, int]], at: int, q: int, limits: tuple[int, int]
) -> dict:
    """Occurrence and first visibility are different clocks on the same axis."""
    require(
        number(at)
        and number(q)
        and at <= q
        and limits[0] <= limits[1]
        and all(number(a) and number(b) and a <= b for a, b in marks),
        "context clocks",
    )
    width = 10 * HZ
    dist = [(a - at, b) for a, b in marks if abs(a - at) <= width]
    return dict(
        count=len(dist),
        closest_ticks=min(
            (a for a, b in dist), key=lambda x: (abs(x), x), default=None
        ),
        known_by_q=sum(b <= q for a, b in dist),
        censored=at - width < limits[0] or at + width > limits[1],
    )


def context(
    live: list[dict],
    cache: list[tuple[int, int]],
    extra: Sequence[Any],
    late: Sequence[Any],
    skips: Sequence[Any],
) -> dict[str, list[tuple[int, int]]]:
    notices: dict[str, list[tuple[int, int]]] = {
        "extra": [(g.report.at, g.delay.received) for g in extra],
        "late": [(j.group.report.at, j.q) for j in late],
        "skips": [(x.processed, x.processed) for x in skips],
        "cache_change": [
            (t, t) for (t, v), (_, prev) in zip(cache[1:], cache) if prev != v
        ],
        "cache": [(t, t) for t, v in cache],
        "connection": [],
        "health": [],
        "scan_complete": [],
        "scan_refresh": [],
        "other_lifecycle": [],
    }
    for v in live:
        kind = v["kind"]
        if kind == "lifecycle":
            kind = {(8, 7): "scan_complete", (8, 26): "scan_refresh"}.get(
                (v["source"], v["code"]), "other_lifecycle"
            )
        elif kind not in ("health", "connection"):
            continue
        notices[kind].append((v["qpc"], v["received_qpc"]))
    return notices


def detail(
    sample: Sample,
    prior: Sample | None,
    delivery: Any,
    join: Any,
    attempt: int,
    origin: int,
) -> dict:
    p = sample.w.p
    low = p.lo
    g = join.group
    require(
        delivery.start == low
        and delivery.io == sample.io
        and delivery.report == p.hi - 1
        and delivery.controller == join.receipt.received
        and delivery.delay == g.delay.received
        and delivery.received == g.report.received
        and delivery.ok
        and sample.w.q == join.q,
        "timeline binding",
    )
    return dict(
        attempt=attempt,
        submission=low - origin,
        gap=None if prior is None else low - prior.w.p.lo,
        dt=None if prior is None else p.tsf - prior.w.p.tsf,
        ds=None if prior is None else p.soc - prior.w.p.soc,
        command=sample.command - low,
        command_seen=g.candidate.received - low,
        io=delivery.io - low,
        controller=delivery.controller - low,
        report=g.report.at - low,
        soc=g.soc.at - low,
        last_log=g.delay.at - low,
        first_seen=g.report.received - low,
        soc_seen=g.soc.received - low,
        complete=g.delay.received - low,
        ready=join.q - low,
        listen=delivery.listen - low,
        wait=delivery.wait - low,
        processed=delivery.processed - low,
        skipped=delivery.skipped,
        flushes=[[left - low, h - low] for left, h in delivery.flushes],
    )
