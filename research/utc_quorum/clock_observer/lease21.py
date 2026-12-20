"""B14.21A. Reconstruct lease and fault decisions on the original reader grid."""

from __future__ import annotations
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, replace
from itertools import pairwise

from . import stream20 as old
from .capture import sha
from .station_handoff import require
from .validation18 import number, summary

STEP = 100  # Physical ns on the study machine, before any time compression.
HALF = 5_000_000


@dataclass(frozen=True)
class Trial(old.Job):
    lease: int
    offset: int
    fault: int
    stage: int
    delay: int

    def __post_init__(self) -> None:
        require(
            all(
                number(v)
                for v in (self.lease, self.offset, self.fault, self.stage, self.delay)
            )
            and self.lease in (0, HALF, 2 * HALF)
            and self.offset < self.period
            and not self.stall,
            "lease or phase",
        )
        super().__post_init__()
        require(
            (self.stage == self.fault == self.delay == 0)
            or (
                self.speed == 1
                and 2 <= self.fault <= len(self.stream.events)
                and (
                    (self.stage in (1, 2) and self.delay in (400000000, 650000000))
                    or (self.stage in (3, 4) and self.delay == 0)
                )
            ),
            "fault",
        )

    def phase(self, r: int) -> int:
        return (self.offset + super().phase(r)) % self.period

    def request(self) -> str:
        header, _, rows = super().request().partition("\n")
        return f"{header.rsplit(' ',1)[0]} {self.lease} {self.offset} {self.fault} {self.stage} {self.delay}\n{rows}"

    @property
    def published(self) -> int:
        return self.fault - 1 if self.stage in (3, 4) else len(self.stream.events)


@dataclass(frozen=True)
class Fault:
    wake: int
    before: int
    after: int
    final: int


def grid(*values: int) -> None:
    require(
        all(0 <= t <= 120 * old.NANO and t % STEP == 0 for t in values),
        "physical clock grid",
    )


def injection(job: Trial, record: str, pubs: list[old.Publication]) -> Fault:
    fields = record.split(" ")
    require(
        len(fields) == 7 and fields[:3] == ["X", str(job.fault), str(job.stage)],
        "fault identity",
    )
    wake, before, after, final = old.integers(fields[3:])
    grid(wake, before, after, final)
    i = job.fault - 1
    require(
        max(job.due(job.stream.events[i].q), pubs[i - 1].released) <= wake <= final,
        "fault order",
    )
    if job.stage == 3:
        require(before == after == 0, "exit had an invalidation")
    else:
        require(wake <= before <= after, "change marks")
        if job.stage == 4:
            require(after <= final, "exit before change")
        else:
            p = pubs[i]
            require(
                (wake, before, after) == (p.wake, p.before, p.after),
                "fault observation",
            )
            if job.stage == 1:
                require(wake + job.delay <= final <= before, "stall before")
            else:
                require(after + job.delay <= final <= p.visible, "stall after")
    return Fault(wake, before, after, final)


def parse(
    job: Trial, wire: str
) -> tuple[list[old.Publication], list[list[old.Action]], Fault | None]:
    require(
        0 < len(wire) <= 40000000 and wire.isascii() and wire.endswith("\n"),
        "transcript",
    )
    lines = wire[:-1].split("\n")
    n = job.published
    require(len(lines) >= n + old.READERS + bool(job.stage), "incomplete trial")
    marker = lines.pop(n) if job.stage else ""
    # Validate a real prefix. Never create receipts for rows that a stopped
    # producer did not publish. The original horizon and grid still apply.
    prefix = replace(job.stream, events=job.stream.events[:n])
    partial = replace(job, stream=prefix, fault=0, stage=0, delay=0)
    # The old parser recognizes busy as an empty refusal. Use that shape
    # only during parsing, preserving the separate lease code by row index.
    leased = set()
    for i in range(n, len(lines) - old.READERS):
        if " lease " in lines[i]:
            require(
                job.lease != 0 and lines[i].count(" lease ") == 1,
                "unexpected lease refusal",
            )
            leased.add(i - n)
            lines[i] = lines[i].replace(" lease ", " busy ")
    pubs, groups = old.parse(partial, "\n".join(lines) + "\n")
    for p in pubs:
        grid(p.wake, p.before, p.after, p.visible, p.released)
    for f in lines[-old.READERS :]:
        grid(int(f.split(" ")[-1]))
    k = 0
    for group in groups:
        for i, a in enumerate(group):
            grid(a.event, a.returned, a.validated, a.action, a.end, a.final)
            if k in leased:
                require(
                    a.status == "busy"
                    and job.tick(a.end) >= job.stream.events[0].q + job.lease,
                    "premature lease refusal",
                )
                group[i] = replace(a, status="lease")
            k += 1
    return pubs, groups, injection(job, marker, pubs) if job.stage else None


def edge(
    job: Trial, pubs: list[old.Publication], x: Fault | None, g: int
) -> tuple[int, int] | None:
    if g < len(pubs):
        return pubs[g].before, pubs[g].after
    if x and job.stage == 4:
        return x.before, x.after
    return None


def exposure(job: Trial, pubs: list[old.Publication], x: Fault | None) -> dict | None:
    if x is None:
        return None
    i = job.fault - 1
    event = job.stream.events[i]
    change = edge(job, pubs, x, i)
    # This is the outer period the software transition alone could leave
    # exposed. Width, suffix expiry and actual scheduling can shorten it.
    stop = job.horizon if change is None else min(job.horizon, change[1] + STEP)
    if job.lease:
        stop = min(stop, job.due(job.stream.events[i - 1].q + job.lease))
    return dict(
        revocation=event.p is None,
        outer_ns=max(0, stop - job.due(event.q)),
        invalidated=change is not None,
        producer_exited=job.stage >= 3,
        finish_from_due_ns=x.final - job.due(event.q),
    )


def reader(
    job: Trial,
    pubs: list[old.Publication],
    x: Fault | None,
    r: int,
    actions: list[old.Action],
) -> dict:
    n = job.count(r)
    events = job.stream.events
    ticks = [v.q for v in events]
    slots = [-1]
    marks = [0]
    passed = span = obsolete = epoch_change = visible_break = unseen = 0
    through = aged = denied = tie = late = 0
    worst = None
    recovery = None
    for a in actions:
        if a.status != "ok":
            continue
        g = a.generation
        if not 1 <= g <= len(pubs):
            raise ArithmeticError("unissued generation")
        # Numeric and suffix audit on this frame only. Evaluate inter-thread
        # order independently, including a store without a corresponding P.
        _, _, whole = old.check_action(job, [pubs[g - 1]], replace(a, generation=1))
        boundary = edge(job, pubs, x, g)
        if boundary and boundary[1] + STEP < a.end:
            raise ArithmeticError("read after invalidation")
        close = a.event - pubs[g - 1].visible <= STEP or (
            boundary is not None and boundary[0] <= a.end + STEP
        )
        start, stop = job.tick(a.action), job.tick(a.end)
        elapsed = stop - ticks[g - 1]
        if job.lease and elapsed >= job.lease:
            raise ArithmeticError("lease expired through use")
        # Re-score unleased generated calls with the same original marks.
        beyond = elapsed >= (job.lease or HALF)
        aged += beyond
        first = bisect_right(ticks, stop)
        old_generation = first > g
        obsolete += old_generation
        if old_generation:
            revoke = next((v.q for v in events[g:first] if v.p is None), None)
            # A terminal producer can have no P after the interruption.
            # Track the latent source independently of the published prefix.
            epoch_change += int(
                revoke is not None
                or any(p.epoch != pubs[g - 1].epoch for p in pubs[g:first])
            )
            visible_break += int(
                any(
                    p.epoch != pubs[g - 1].epoch and p.released + STEP < a.end
                    for p in pubs[g:first]
                )
            )
            if revoke is not None:
                through += 1
                if start >= revoke:
                    unseen += 1
                    age = start - revoke
                    worst = age if worst is None else max(age, worst)
        deadline = a.final >= min(a.due + job.period, job.horizon)
        late += deadline
        tie += close
        if old_generation or deadline or close:
            continue
        passed += 1
        denied += beyond
        span += whole
        slots.append(a.slot)
        marks.append(a.final)
        if recovery is None and job.fault and g >= job.fault:
            recovery = dict(
                id=g, from_due_ns=a.final - job.due(events[job.fault - 1].q)
            )
    slots.append(n)
    marks.append(job.horizon)
    return dict(
        reader=r,
        scheduled=n,
        attempted=len(actions),
        missed=n - len(actions),
        credited=passed,
        span=span,
        post_lease=aged,
        lease_cost_at_same_marks=denied,
        nominal=obsolete,
        source_break=epoch_change,
        after_visible_break=visible_break,
        unseen=unseen,
        through_revocation=through,
        max_unseen_age_ticks=worst,
        ambiguous=tie,
        late=late,
        recovery=recovery,
        status=dict(Counter(a.status for a in actions)),
        gap_ns=max(b - a for a, b in pairwise(marks)),
        longest_lost=max(b - a - 1 for a, b in pairwise(slots)),
    )


def evaluate(job: Trial, wire: str) -> dict:
    pubs, groups, x = parse(job, wire)
    readers = [reader(job, pubs, x, r, actions) for r, actions in enumerate(groups)]
    attempts = [a for g in groups for a in g]
    ages = [
        v["max_unseen_age_ticks"]
        for v in readers
        if v["max_unseen_age_ticks"] is not None
    ]
    costs = {
        "wake": [p.wake - p.due for p in pubs],
        "invalidate": [p.after - p.due for p in pubs],
        "release": [p.released - p.due for p in pubs],
        "reader_wake": [a.event - a.due for a in attempts],
        "calculation": [a.final - a.event for a in attempts],
        "finish": [a.final - a.due for a in attempts],
    }
    keys = (
        "scheduled",
        "attempted",
        "missed",
        "credited",
        "span",
        "post_lease",
        "lease_cost_at_same_marks",
        "nominal",
        "source_break",
        "after_visible_break",
        "unseen",
        "through_revocation",
        "ambiguous",
        "late",
    )
    counts = {key: sum(v[key] for v in readers) for key in keys}
    return dict(
        **counts,
        lease_ticks=job.lease,
        offset_ns=job.offset,
        speed=job.speed,
        period_ns=job.period,
        horizon_ns=job.horizon,
        publications=len(pubs),
        fault=exposure(job, pubs, x),
        max_unseen_age_ticks=max(ages, default=None),
        readers=readers,
        status=dict(Counter(a.status for a in attempts)),
        gap_ns=max(v["gap_ns"] for v in readers),
        ns={k: summary(values) if values else None for k, values in costs.items()},
        guard_995=200 * counts["credited"] >= 199 * counts["scheduled"],
        digest=sha(wire.encode("ascii")),
    )
