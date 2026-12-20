"""B14.26B. Explain the first free sink slot after a bounded stall."""

from __future__ import annotations

from .labels22 import check
from .pace23 import Row
from .pace24 import LENGTH
from .station_handoff import require

STALL = 6_000_000


def free_before(push: int, push_seq: int, pop: int, pop_seq: int) -> bool:
    """At equal marks, the queue operation sequence resolves the tie."""
    require(
        all(type(x) is int and x >= 0 for x in (push, push_seq, pop, pop_seq))
        and push_seq > 0
        and pop_seq > 0
        and push_seq != pop_seq,
        "queue ordering comparison",
    )
    return (pop, pop_seq) < (push, push_seq)


def ideal_controls() -> dict:
    """Fixed push schedule with virtual sink service and one-tick boundaries."""
    push = 6_100_000
    cases = []
    for service in (5_500_000, 6_000_000, 6_500_000):
        for delta in (-1, 0, 1):
            pop = 100_000 + service + delta
            for order in ("push-first", "pop-first"):
                push_seq, pop_seq = (8, 9) if order == "push-first" else (9, 8)
                cases.append(dict(
                    service_ticks=service,
                    pop_adjustment_ticks=delta,
                    tie_order=order,
                    signed_margin=push - pop,
                    free=free_before(push, push_seq, pop, pop_seq),
                ))
    check(
        len(cases) == 18
        and cases[0]["free"] is True
        and cases[-1]["free"] is False
        and cases[8]["free"] is False
        and cases[9]["free"] is True,
        "virtual sink controls",
    )
    return dict(cases=cases)


def inspect(rows: list[Row], credited_ids: set[int], stall_ticks: int = STALL) -> dict:
    require(
        len(rows) >= 53
        and all(row.id == rows[0].id + i for i, row in enumerate(rows))
        and stall_ticks > 0,
        "recovery roster",
    )
    a, b, p = rows[40], rows[41], rows[52]
    c41, c53 = a.x + LENGTH, p.x + LENGTH
    check(c53 - c41 == 6_000_000, "grid separation")
    served = bool(a.pop_seq)
    intended = (
        served
        and all(rows[i].pop_seq for i in range(41, 45))
        and rows[44].depth == 4
        and all(not rows[i].pop_seq for i in range(45, 52))
    )
    first_accept = next((i + 1 for i in range(45, len(rows)) if rows[i].pop_seq), None)
    first_timely = next(
        (i + 1 for i in range(41, len(rows)) if rows[i].id in credited_ids), None
    )
    margin = None
    terms = None
    if served and b.pop_seq:
        producer = p.push - c53
        start = a.pop - c41
        service = a.done - a.pop - stall_ticks
        next_delay = b.pop - a.done
        margin = p.push - b.pop
        check(margin == producer - start - service - next_delay, "stall decomposition")
        dispatch = p.frontier - c53
        scan = p.begin - p.frontier
        compute = p.computed - p.begin
        enqueue = p.push - p.computed
        check(producer == dispatch + scan + compute + enqueue, "producer decomposition")
        terms = dict(
            push_minus_pop42=margin,
            push_minus_cutoff=producer,
            pop41_minus_cutoff=start,
            service_excess=service,
            pop42_minus_done41=next_delay,
            dispatch_late=dispatch,
            scan_lag=scan,
            computation=compute,
            enqueue=enqueue,
            slot_free_before_push53=free_before(
                p.push, p.push_seq, b.pop, b.pop_seq
            ),
        )
        check(
            not intended or (terms["slot_free_before_push53"] == bool(p.pop_seq)),
            "intended queue crossing",
        )
    return dict(
        intended_history=intended,
        stall_served=served,
        position53_delivered=bool(p.pop_seq),
        first_acceptance_after_overflow=first_accept,
        first_timely_valid_delivery=first_timely,
        terms=terms,
    )
