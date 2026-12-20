"""B14.20A. Check point-of-use projections against an independent integer fit."""

from __future__ import annotations
from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from . import board19
from .capture import sha
from .joint_replay import windows, Window
from .progression import Law
from .station_handoff import require
from .validation18 import Stream, TTL, US, number, summary

READERS = 3
STATUSES = (*board19.STATUS, "replaced", "unpublished")
NANO = 10**9


@dataclass(frozen=True)
class Job:
    stream: Stream
    speed: int
    period: int
    policy: int
    stall: int

    def __post_init__(self) -> None:
        require(
            all(number(x) for x in (self.speed, self.period, self.policy, self.stall))
            and self.speed in (1, 200)
            and 500000 <= self.period <= NANO
            and self.policy in (0, 1)
            and self.stall in (0, 550000000)
            and (not self.stall or (self.speed == 1 and len(self.stream.events) >= 5)),
            "schedule",
        )
        require(
            self.horizon <= 45 * NANO
            and sum(self.count(i) for i in range(READERS)) <= 60000,
            "work limit",
        )

    def due(self, q: int) -> int:
        return ((q - self.stream.start) * 100 + self.speed - 1) // self.speed

    @property
    def horizon(self) -> int:
        return self.due(self.stream.end)

    def phase(self, r: int) -> int:
        return r * self.period // READERS

    def count(self, r: int) -> int:
        return (self.horizon - self.phase(r) + self.period - 1) // self.period

    def tick(self, ns: int) -> int:
        return board19.stamp(self.stream.start, ns * self.speed)

    def request(self) -> str:
        header, _, body = board19.request(self.stream, 0).partition("\n")
        return f"{header.rsplit(' ',1)[0]} {self.speed} {READERS} {self.period} {self.policy} {self.stall}\n{body}"


@dataclass(frozen=True)
class Publication:
    due: int
    wake: int
    before: int
    after: int
    visible: int
    released: int
    epoch: int
    points: tuple[Window, ...]


@dataclass(frozen=True)
class Action:
    reader: int
    slot: int
    due: int
    event: int
    returned: int
    validated: int
    action: int
    end: int
    final: int
    status: str
    generation: int
    epoch: int
    suffix: int
    cutoff: int
    low: int
    high: int


def integers(tokens: list[str]) -> list[int]:
    require(
        all(0 < len(t) <= 56 and str(int(t)) == t for t in tokens),
        "noncanonical number",
    )
    return list(map(int, tokens))


def ordered(marks: list[int]) -> bool:
    return (
        0 <= marks[0]
        and marks[-1] <= 120 * NANO
        and all(x <= y for x, y in pairwise(marks))
    )


def publications(job: Job, lines: list[str]) -> list[Publication]:
    s = job.stream
    rows = {w.q: w for w in windows(s.start, s.end, s.events)}
    commits: list[Publication] = []
    active: tuple[Window, ...] = ()
    prefix = Law(200, 25, "simultaneous")
    previous = 0
    for i, e in enumerate(s.events, 1):
        fields = lines[i - 1].split(" ")
        require(len(fields) == 10 and fields[:2] == ["P", str(i)], "producer roster")
        values = integers(fields[2:9])
        row = rows.get(e.q)
        if row is None:
            active = ()
            status = "revoked" if e.p is None else "stale"
            epoch = 0
        else:
            epoch = row.epoch
            if not active or active[-1].epoch != epoch:
                prefix = Law(200, 25, "simultaneous")
            require(prefix.advance(row.p), "inconsistent epoch")
            active = tuple(
                x for x in active if x.epoch == epoch and x.p.lo + TTL > e.q
            ) + (row,)
            status = "ok"
        require(
            fields[-1] == status
            and values[-1] == epoch
            and ordered(values[:-1])
            and values[0] == job.due(e.q)
            and values[1] >= previous,
            "publication marks or epoch",
        )
        due, wake, before, after, visible, released, serial = values
        if job.stall and i == 5:
            require(before - wake >= 1_100_000_000, "missing producer pause")
        p = Publication(due, wake, before, after, visible, released, serial, active)
        commits.append(p)
        previous = p.released
    return commits


def check_action(
    job: Job, commits: list[Publication], a: Action
) -> tuple[bool, bool, bool]:
    """Return nominally obsolete, possible transition overlap, span guard."""
    g = a.generation
    if not 1 <= g <= len(commits):
        raise ArithmeticError("unissued generation")
    p = commits[g - 1]
    e, t, u = map(job.tick, (a.event, a.action, a.end))
    if e < job.tick(p.visible) or not p.points or p.epoch != a.epoch:
        raise ArithmeticError("invisible or revoked frame")
    points = [w for w in p.points if w.p.lo + TTL > e]
    if not points or a.suffix != len(p.points) - len(points):
        raise ArithmeticError("wrong suffix")
    fit = Law(200, 25, "simultaneous")
    for w in points:
        if not fit.advance(w.p):
            raise ArithmeticError("infeasible generation")
    band = fit.bound(e)
    cap = 999 * US * band.scale
    limit = min(job.stream.end, points[0].p.lo + TTL)
    cutoff = e + band.below(cap, limit - e) if e < limit else e
    if a.cutoff != cutoff or u >= cutoff:
        raise ArithmeticError("deadline or guard crossed")
    projected = fit.bound(t)
    if (projected.lo, projected.hi) != (a.low, a.high):
        raise ArithmeticError("wrong action value")
    # Both edges increase. Credit this stronger property only if the entire
    # mapped action-to-after interval fits within one guarded interval.
    span = fit.bound(u).hi - projected.lo < cap
    early = a.event < p.visible
    if g == len(commits):
        return False, early, span
    later = commits[g]
    if later.after < a.end:
        raise ArithmeticError("confirmed stale use")
    return u >= job.stream.events[g].q, early or later.before <= a.end, span


def parse(job: Job, wire: str) -> tuple[list[Publication], list[list[Action]]]:
    require(
        0 < len(wire) <= 40_000_000 and wire.isascii() and wire.endswith("\n"),
        "transcript",
    )
    lines = wire[:-1].split("\n")
    n = len(job.stream.events)
    require(
        n + READERS
        <= len(lines)
        <= n + READERS + sum(job.count(i) for i in range(READERS)),
        "row count",
    )
    commits = publications(job, lines)
    by_reader: list[list[Action]] = [[] for _ in range(READERS)]
    prior = -1
    for line in lines[n:-READERS]:
        v = line.split(" ")
        require(len(v) == 17 and v[0] == "A" and v[10] in STATUSES, "reader record")
        x = integers(v[1:10])
        rest = integers(v[11:])
        reader, slot, due, event, returned, validated, action, end, final = x
        generation, epoch, suffix, cutoff, low, high = rest
        a = Action(
            reader,
            slot,
            due,
            event,
            returned,
            validated,
            action,
            end,
            final,
            v[10],
            generation,
            epoch,
            suffix,
            cutoff,
            low,
            high,
        )
        r = a.reader
        require(
            prior <= r
            and 0 <= r < READERS
            and 0 <= a.slot < job.count(r)
            and a.due == job.phase(r) + a.slot * job.period
            and ordered(x[2:])
            and a.event < min(a.due + job.period, job.horizon),
            "action marks",
        )
        prev = by_reader[r]
        require(
            not prev or (prev[-1].slot < a.slot and prev[-1].final <= a.event),
            "reader order",
        )
        require(a.status == "ok" or not any(rest), "reply retained on failure")
        prev.append(a)
        prior = r
    for r, records in enumerate(by_reader):
        f = lines[-READERS + r].split(" ")
        require(
            len(f) == 4 and f[:3] == ["F", str(r), str(len(records))], "reader footer"
        )
        stopped = integers(f[3:])[0]
        nxt = records[-1].slot + 1 if records else 0
        require(
            (records[-1].final if records else 0) <= stopped <= 120 * NANO
            and (nxt == job.count(r) or stopped >= job.horizon),
            "truncated reader",
        )
    return commits, by_reader


def reader_stats(
    job: Job, r: int, records: list[Action], commits: list[Publication]
) -> dict:
    n = job.count(r)
    last = -1
    finished = 0
    longest = gap = ambiguous = nominal = span = credited = late = 0
    for a in records:
        if a.status != "ok":
            continue
        old, tie, whole = check_action(job, commits, a)
        nominal += old
        ambiguous += tie
        missed_deadline = a.final >= min(a.due + job.period, job.horizon)
        late += missed_deadline
        if old or tie or missed_deadline:
            continue
        longest = max(longest, a.slot - last - 1)
        gap = max(gap, a.final - finished)
        last = a.slot
        finished = a.final
        credited += 1
        span += whole
    return dict(
        reader=r,
        scheduled=n,
        attempted=len(records),
        missed=n - len(records),
        status=dict(Counter(a.status for a in records)),
        nominal_obsolete=nominal,
        ambiguous=ambiguous,
        late_success=late,
        credited=credited,
        span=span,
        longest_lost=max(longest, n - last - 1),
        gap_ns=max(gap, job.horizon - finished),
    )


def evaluate(job: Job, wire: str) -> dict:
    commits, groups = parse(job, wire)
    readers = [reader_stats(job, i, group, commits) for i, group in enumerate(groups)]
    attempts = [a for g in groups for a in g]
    if job.stall:
        require(
            any(
                a.validated >= NANO
                and a.action - a.validated >= job.stall
                and a.status != "ok"
                for a in groups[0]
            ),
            "missing reader disturbance or unrefused paused action",
        )
    costs = {
        "producer_wake": [p.wake - p.due for p in commits],
        "invalidate": [p.after - p.due for p in commits],
        "visible": [p.visible - p.due for p in commits],
        "scheduled_to_release": [p.released - p.due for p in commits],
        "reader_wake": [a.event - a.due for a in attempts],
        "lookup": [a.returned - a.event for a in attempts],
        "validation": [a.validated - a.returned for a in attempts],
        "validation_to_action": [a.action - a.validated for a in attempts],
        "action_span": [a.end - a.action for a in attempts],
        "read_to_finish": [a.final - a.event for a in attempts],
        "scheduled_to_finish": [a.final - a.due for a in attempts],
    }
    counts = {
        k: sum(r[k] for r in readers)
        for k in (
            "scheduled",
            "attempted",
            "missed",
            "nominal_obsolete",
            "ambiguous",
            "late_success",
            "credited",
            "span",
        )
    }
    return dict(
        **counts,
        speed=job.speed,
        period_ns=job.period,
        horizon_ns=job.horizon,
        gap_ns=max(r["gap_ns"] for r in readers),
        status=dict(Counter(a.status for a in attempts)),
        sources=len(commits),
        readers=readers,
        ns={k: summary(v) if v else None for k, v in costs.items()},
        guard_995=200 * counts["credited"] >= 199 * counts["scheduled"],
        digest=sha(wire.encode("ascii")),
    )
