"""B14.23B. Reconstruct nominal labels and audit paced producer and sink histories."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, deque
from dataclasses import dataclass
from itertools import groupby
import os

from . import labels22 as ref
from .clock_closure import number
from .labels22 import DELAY, LAG, TTL, Job, check
from .station_handoff import require
from .validation18 import LIMIT, Stream

GRID = 500_000
MARGINS = (0, 50_000, 200_000)
WAITING = 4
HZ = 10_000_000


@dataclass(frozen=True)
class Trial:
    stream: Stream
    margin: int
    first: int = 1
    count: int = 120
    stall_id: int = 0  # one-based within excerpt
    stall_ticks: int = 0
    real: bool = False

    def __post_init__(self) -> None:
        require(
            isinstance(self.stream, Stream)
            and self.stream.end <= LIMIT - LAG
            and type(self.real) is bool
            and all(
                number(v)
                for v in (
                    self.margin,
                    self.first,
                    self.count,
                    self.stall_id,
                    self.stall_ticks,
                )
            )
            and self.margin in MARGINS
            and 1 <= self.count <= 120
            and self.first >= 1
            and self.first + self.count - 1 <= len(self.grid) <= 100_000
            and (
                (self.stall_id, self.stall_ticks) == (0, 0)
                or 1 <= self.stall_id <= self.count
                and 1 <= self.stall_ticks <= 6_000_000
            ),
            "paced trial",
        )

    @property
    def grid(self) -> range:
        return range(self.stream.start, self.stream.end, GRID)

    @property
    def targets(self) -> tuple[int, ...]:
        return tuple(self.grid[self.first - 1 : self.first - 1 + self.count])

    def request(self) -> str:
        job = Job(self.stream, tuple(self.grid), lag=LAG - self.margin)
        return (
            f"{int(self.real)} {self.first} {self.count} {self.stall_id} {self.stall_ticks}\n"
            + job.request()
        )


@dataclass(frozen=True)
class Row:
    id: int
    x: int
    admission: int
    frontier: int
    prefix: int
    ready: int
    begin: int
    computed: int
    push_seq: int
    push: int
    depth: int
    state: str
    low: int
    high: int
    pop_seq: int
    pop: int
    done: int

    @property
    def deadline(self) -> int:
        return self.x + LAG

    @property
    def label(self) -> tuple[str, int, int]:
        return self.state, self.low, self.high

    @property
    def credited(self) -> bool:
        # A tick equal to D does not prove completion before D.
        return bool(self.pop_seq) and self.state == "ok" and self.done < self.deadline

    @property
    def disposition(self) -> str:
        if not self.pop_seq:
            return "overflow"
        if self.state != "ok":
            return self.state
        if self.done == self.deadline:
            return "tie"
        return "early" if self.done < self.deadline else "late"


def _numbers(tokens: list[str], signed: bool = False) -> list[int]:
    for t in tokens:
        digits = t.removeprefix("-") if signed else t
        check(
            0 < len(digits) <= 27 and digits.isdecimal() and str(int(t)) == t, "integer"
        )
    return list(map(int, tokens))


def _row(line: str) -> Row:
    parts = line.split(" ")
    check(len(parts) == 18 and parts[0] == "E", "event frame")
    idx, x, admission, frontier, prefix, ready, begin, computed, seq, push, depth = (
        _numbers(parts[1:12])
    )
    low, high = _numbers(parts[13:15], True)
    ticket, pop, done = _numbers(parts[15:])
    return Row(
        idx,
        x,
        admission,
        frontier,
        prefix,
        ready,
        begin,
        computed,
        seq,
        push,
        depth,
        parts[12],
        low,
        high,
        ticket,
        pop,
        done,
    )


def _required(t: Trial, cutoff: int, prefix: int, receipts: list[int]) -> int:
    """Scan backward to the last reset/expiry, independent of native rolling storage."""
    for i in range(prefix - 1, -1, -1):
        e = t.stream.events[i]
        if e.p is None or e.p.lo + TTL <= cutoff:
            break
        if e.q + DELAY < cutoff:
            # Effective receipts are ordered, so this is the last validation due.
            return receipts[i] + DELAY + 1
    return 0


def _labels(t: Trial, margin: int) -> list[tuple[str, int, int]]:
    # Rebuild from the entire source history. Excerpt boundaries do not clip support.
    job = Job(t.stream, t.targets, lag=LAG - margin)
    return [
        ("tail", 0, 0) if x + LAG >= t.stream.end else (state, lo, hi)
        for _, x, state, lo, hi, _ in ref._delivery(job)
    ]


def _producer(t: Trial, rows: list[Row], receipts: list[int], warm: int) -> int:
    times = [e.q for e in t.stream.events]
    # The same producer serves Q, C and x, in that order on ties.
    steps = [
        (times[i], 0, i, receipts[i], receipts[i]) for i in range(warm, len(receipts))
    ]
    nominal = _labels(t, t.margin)
    for i, (r, x) in enumerate(zip(rows, t.targets, strict=True)):
        c = min(x + LAG - t.margin, t.stream.end)
        n = bisect_right(times, c)
        ready = 0 if x + LAG >= t.stream.end else _required(t, c, n, receipts)
        check(
            (r.id, r.x, r.prefix, r.ready, r.label)
            == (i + t.first, x, n, ready, nominal[i]),
            "event identity, prefix, validation or interval",
        )
        check(
            max(r.frontier, ready) <= r.begin <= r.computed <= r.push,
            "producer timeline",
        )
        if not t.real:
            check(r.begin == r.computed == r.push == c, "simulated computation")
        steps.extend(
            ((x, 2, i, r.admission, r.admission), (c, 1, i, r.frontier, r.push))
        )
    last = peak = pending = 0
    for target, kind, _, start, end in sorted(steps):
        check(max(target, last) <= start <= end <= LIMIT, "dispatch order")
        check(t.real or start == target, "simulated dispatch")
        last = end
        pending += (0, -1, 1)[kind]
        check(0 <= pending <= 16, "pending capacity")
        peak = max(peak, pending)
    check(pending == 0, "pending events")
    return peak


def _sink(t: Trial, rows: list[Row]) -> int:
    """Linearize queue operations by their sequence, including full-queue attempts."""
    order = [(r.push_seq, r.push, r) for r in rows]
    check(all(a.push_seq < b.push_seq for a, b in zip(rows, rows[1:])), "push order")
    order.extend((r.pop_seq, r.pop, r) for r in rows if r.pop_seq)
    waiting: deque[Row] = deque()
    last = done = peak = 0
    for seq, (ticket, mark, r) in enumerate(sorted(order, key=lambda v: v[0]), 1):
        check(ticket == seq and last <= mark <= LIMIT, "queue operation order")
        last = mark
        if ticket == r.push_seq:
            if not t.real:
                check(not waiting or done > mark, "delayed simulated dequeue")
            if len(waiting) < WAITING:
                check(r.pop_seq > ticket, "missing dequeue")
                waiting.append(r)
            else:
                check((r.pop_seq, r.pop, r.done) == (0, 0, 0), "delivery on overflow")
            check(len(waiting) == r.depth, "queue depth")
            peak = max(peak, len(waiting))
        else:
            check(bool(waiting) and waiting.popleft() == r, "FIFO mismatch")
            delay = t.stall_ticks if r.id - t.first + 1 == t.stall_id else 0
            check(done <= mark and mark + delay <= r.done <= LIMIT, "sink timeline")
            if not t.real:
                check(
                    mark == max(done, r.push) and r.done == mark + delay,
                    "simulated delivery",
                )
            done = r.done
    check(not waiting, "undrained sink")
    return peak


def _distribution(ticks: list[int]) -> dict:
    if not ticks:
        return {"n": 0}
    ordered = sorted(ticks)
    n = len(ordered)
    return dict(
        n=n,
        minimum=ordered[0],
        maximum=ordered[-1],
        **{f"p{p}": ordered[(p * n - 1) // 100] for p in (50, 95, 99)},
    )


def _summary(t: Trial, rows: list[Row], slips: list[int]) -> dict:
    delivered = [r for r in rows if r.pop_seq]
    offered = len(rows)
    safe = sum(r.credited for r in rows)
    disposition = Counter(r.disposition for r in rows)
    check(
        sum(disposition.values()) == offered and disposition["early"] == safe,
        "accounting",
    )
    losses = []
    for credited, group in groupby(rows, key=lambda r: r.credited):
        if not credited:
            ids = [r.id for r in group]
            losses.append([ids[0], ids[-1]])
    stall = rows[t.stall_id - 1] if t.stall_id else None
    recovery = next(
        (r for r in rows if stall and stall.pop_seq and r.id > stall.id and r.credited),
        None,
    )
    compare = list(zip(rows, _labels(t, 0), strict=True))
    # Signed elapsed durations on the original 10 MHz grid, not physical timestamp errors.
    return dict(
        first=t.first,
        offered=offered,
        margin_ticks=t.margin,
        credited=safe,
        clears_199_of_200=safe * 200 >= offered * 199,
        labels=dict(Counter(r.state for r in rows)),
        disposition=dict(disposition),
        frozen_ok=sum(v[0] == "ok" for _, v in compare),
        changed_status=sum(r.state != v[0] for r, v in compare),
        changed_interval=sum(
            r.state == v[0] == "ok" and r.label != v for r, v in compare
        ),
        dropped=[r.id for r in rows if not r.pop_seq],
        loss_ranges_inclusive=losses,
        longest_loss_ticks=max(((b - a + 1) * GRID for a, b in losses), default=0),
        stall_id=stall.id if stall else None,
        stall_ticks=t.stall_ticks,
        stalled=bool(stall and stall.pop_seq),
        recovery_id=recovery.id if recovery else None,
        recovery_ticks=recovery.done - stall.pop if recovery and stall else None,
        completed_late=sum(r.done > r.deadline for r in delivered),
        completed_equal=sum(r.done == r.deadline for r in delivered),
        ticks=dict(
            receipt_lateness=_distribution(slips),
            admission_lateness=_distribution([r.admission - r.x for r in rows]),
            frontier_lateness=_distribution(
                [r.frontier - min(r.deadline - t.margin, t.stream.end) for r in rows]
            ),
            validation_wait=_distribution([max(0, r.ready - r.frontier) for r in rows]),
            dispatch_to_begin=_distribution([r.begin - r.frontier for r in rows]),
            computation=_distribution([r.computed - r.begin for r in rows]),
            enqueue=_distribution([r.push - r.computed for r in rows]),
            waiting=_distribution([r.pop - r.push for r in delivered]),
            service=_distribution([r.done - r.pop for r in delivered]),
            release_minus_deadline=_distribution(
                [r.done - r.deadline for r in delivered]
            ),
            target_to_release=_distribution([r.done - r.x for r in delivered]),
            between_releases=_distribution(
                [b.done - a.done for a, b in zip(delivered, delivered[1:])]
            ),
        ),
    )


def audit(t: Trial, wire: str) -> dict:
    check(
        wire.isascii() and 0 < len(wire) <= 2_000_000 and wire.endswith("\n"), "frame"
    )
    lines = wire[:-1].split("\n")
    times = [e.q for e in t.stream.events]
    warm = bisect_left(times, t.targets[0])
    stop = bisect_right(times, min(t.targets[-1] + LAG - t.margin, t.stream.end))
    check(len(lines) == stop - warm + t.count + 2, "incomplete transcript")
    header = lines[0].split(" ")
    check(len(header) == 5 and header[0] == "P23", "header")
    hz, first, count, prefix = _numbers(header[1:])
    check(
        (first, count, prefix) == (t.first, t.count, warm)
        and hz == (1_000_000_000 if t.real and os.name != "nt" else HZ),
        "schedule or counter",
    )
    receipts = times[:warm]
    for i, line in enumerate(lines[1 : 1 + stop - warm], warm):
        tokens = line.split(" ")
        check(len(tokens) == 3 and tokens[:2] == ["Q", str(i + 1)], "source identity")
        receipts.extend(_numbers(tokens[2:]))
    rows = [_row(line) for line in lines[-1 - count : -1]]
    pending = _producer(t, rows, receipts, warm)
    depth = _sink(t, rows)
    check(lines[-1] == f"S {pending} {depth}", "queue peaks")
    slips = [receipts[i] - times[i] for i in range(warm, stop)]
    return dict(
        counter_hz=hz,
        warm=warm,
        withdrawals=sum(e.p is None for e in t.stream.events[warm:stop]),
        peak_pending=pending,
        peak_waiting=depth,
        **_summary(t, rows, slips),
    )
