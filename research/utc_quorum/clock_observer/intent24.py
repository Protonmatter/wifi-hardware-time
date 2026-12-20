"""B14.24A. Reconstruct atomic intent order independently of transaction order."""

from __future__ import annotations

from collections import Counter
from typing import NamedTuple

from clock_observer.commit23 import Frame, Job, Op, TICK, Work, ranks
from clock_observer.station_handoff import require


class Row(NamedTuple):
    number: int
    order: int
    call: int
    locked: int
    validate: int
    checked: int
    before: int
    after: int
    release: int
    reply: int
    blocked: int
    result: str
    limit: int
    owner: int
    frame: int
    grant: int
    stopped: int
    lost: int
    retained: int
    total: int
    pub_start: int
    pub_end: int
    publication: int
    head: int
    closing: int
    tail: int
    closed: int


def withdrawal(op: Op) -> bool:
    return op.kind == "loss" or (op.kind in ("notice", "seal") and op.y % 2 == 1)


def parse(job: Job, raw: str, physical: bool) -> list[Row]:
    require(
        job.mode in ("sim-on", "sim-off", "timed-on", "timed-off")
        and bool(job.operations),
        "mode",
    )
    lines = raw.split("\n")
    require(len(lines) == len(job.operations) + 1 and not lines[-1], "row count")
    ordered: dict[int, Row] = {}
    last: dict[int, Row] = {}
    for i, (op, line) in enumerate(zip(job.operations, lines[:-1], strict=True), 1):
        parts = line.split(" ")
        require(len(parts) == len(Row._fields) and line.isascii(), "row format")
        require(
            all(
                s.isdecimal() and len(s) <= 19 and str(int(s)) == s
                for j, s in enumerate(parts)
                if j != 11
            ),
            "integer",
        )
        r = Row._make(int(s) if j != 11 else s for j, s in enumerate(parts))
        require(
            r.number == i
            and 1 <= r.order <= len(job.operations)
            and r.order not in ordered
            and r.blocked in (0, 1),
            "operation identity",
        )
        marks = [
            r.call,
            r.locked,
            r.validate,
            r.checked,
            r.closing,
            r.closed,
            r.release,
            r.reply,
        ]
        require(
            op.due <= r.call and marks == sorted(marks) and r.reply <= 60_000_000_000,
            "counter order",
        )
        if physical:
            require(
                all(
                    t % TICK == 0
                    for t in [*marks, r.before, r.after, r.pub_start, r.pub_end]
                ),
                "physical tick",
            )
        if op.lane in last:
            prev = last[op.lane]
            require(prev.reply <= r.call and prev.order < r.order, "worker order")
            require(
                max(prev.tail, prev.publication) < min(r.head, r.publication or r.head),
                "worker intent order",
            )
        ordered[r.order] = last[op.lane] = r
    rows = [ordered[i] for i in range(1, len(ordered) + 1)]
    latest = previous = 0
    for r in rows:
        op = job.operations[r.number - 1]
        require(
            latest <= r.locked + TICK and previous < r.head >> 32 < r.tail >> 32,
            "critical sections",
        )
        previous = r.tail >> 32
        latest = max(latest, r.release)
        if op.lane:
            require(
                0 in last
                and last[0].order < r.order
                and last[0].tail < (r.publication or r.head)
                and last[0].reply <= r.call + TICK,
                "producer join",
            )
    return rows


def atomic_order(job: Job, rows: list[Row]) -> int:
    # Each tuple carries a bracket, original packed mark and expected transition.
    events: list[tuple[int, int, int, int, int]] = []
    sim = job.mode.startswith("sim-")
    fence = seal = None
    for r in rows:
        op = job.operations[r.number - 1]
        events.extend(
            (
                (r.head, r.validate, r.checked, -int(op.kind == "restart"), 0),
                (r.tail, r.closing, r.closed, 0, 0),
            )
        )
        if withdrawal(op):
            require(
                r.call <= r.pub_start <= r.pub_end <= r.locked
                and 0 < r.publication >> 32 < r.head >> 32,
                "publication bracket",
            )
            events.append(
                (
                    r.publication,
                    r.pub_start,
                    r.pub_end,
                    op.x,
                    65535 if op.kind == "loss" else op.y,
                )
            )
            if op.kind == "seal":
                seal = r
        elif op.kind == "fence" and sim:
            expected = {
                1: r.locked,
                2: r.checked,
                3: r.closing,
                4: r.closing,
                5: r.closed,
            }[op.y]
            require(
                r.pub_start == r.pub_end == expected
                and (r.publication < r.head) == (op.y == 1)
                and (r.publication > r.tail) == (op.y >= 4),
                "virtual phase",
            )
            events.append((r.publication, expected, expected, 1, 3))
        else:
            require(
                r.pub_start == r.pub_end == r.publication == 0, "unexpected publication"
            )
            if op.kind == "fence":
                fence = r
    if seal or fence:
        require(
            seal is not None
            and fence is not None
            and seal.blocked == 1
            and fence.head < seal.publication < fence.tail < seal.head
            and fence.checked <= seal.call + TICK
            and seal.pub_end <= (fence.before or fence.closing) + TICK,
            "forced order",
        )
    owner, mark, latest, advanced = 1, 0, 0, 0
    for i, (observed, lo, hi, target, value) in enumerate(sorted(events), 1):
        require(latest <= hi + TICK, "impossible atomic timing")
        latest = max(latest, lo)
        if target == -1:
            owner += 1
            mark = 0
        elif target == owner and value > mark:
            mark = value
            advanced += 1
        if observed != (i << 32) + owner * 65536 + mark:
            raise ArithmeticError(f"intent mismatch at observation {i}")
    return advanced


class Model:
    def __init__(self, guarded: bool) -> None:
        self.guarded = guarded
        self.owner = 1
        self.frame: Frame | None = None
        self.generation = self.token = self.value = 0
        self.stopped = self.lost = False
        self.slots: dict[int, Work] = {}
        self.requests: set[tuple[int, int]] = set()
        self.used: set[tuple[int, int]] = set()
        self.pending = False

    def verdict(self, item: Work, time: int) -> str:
        if item.owner != self.owner:
            return "incarnation"
        if self.frame != item.frame:
            return "replaced"
        if self.lost or self.token != 2 * item.frame.era:
            return "authority"
        if self.pending:
            return "pending"
        return "expired" if time >= item.limit else "ok"

    def advance(self, op: Op, row: Row) -> tuple[str, int]:
        _, due, kind, x, y, z, _ = op
        self.pending = self.guarded and (row.head & 65535) > self.token
        if kind == "frame":
            if self.stopped:
                return "stopped", 0
            self.generation += 1
            self.frame = Frame(self.generation, x, due, y)
            return "published", 0
        if kind == "stop":
            self.stopped = True
            return "stopped", 0
        if kind == "invalidate":
            self.frame = None
            return "invalidated", 0
        if kind == "restart":
            self.owner += 1
            self.frame = None
            self.stopped = self.lost = False
            self.generation = self.token = 0
            return "restarted", 0
        if withdrawal(op) and (row.publication >> 16) & 65535 != x:
            return "foreign", 0
        if kind == "loss":
            if x != self.owner:
                return "foreign", 0
            if self.lost:
                return "ignored", 0
            self.lost = True
            return "lost", 0
        if kind in ("notice", "seal"):
            if x != self.owner:
                return "foreign", 0
            if self.lost:
                return "lost", 0
            if y <= self.token:
                return "ignored", 0
            self.token = y
            return "delivered", 0
        if kind == "put":
            if (self.owner, y) in self.requests:
                return "duplicate", 0
            self.requests.add((self.owner, y))
            if x in self.slots:
                return "duplicate", 0
            if self.frame is None:
                return "empty", 0
            w = Work(self.owner, y, self.frame, z)
            answer = self.verdict(w, row.validate)
            if answer == "ok":
                self.slots[x] = w
                answer = "queued"
            return answer, w.limit
        require(kind in ("take", "fence"), "operation")
        if x not in self.slots:
            return "absent", 0
        ticket = self.slots[x]
        key = (ticket.owner, ticket.request)
        if key in self.used:
            return "duplicate", ticket.limit
        answer = self.verdict(ticket, row.validate)
        if answer != "ok":
            return answer, ticket.limit
        signal = self.guarded and (row.tail & 65535) > self.token
        if row.closed + TICK >= ticket.limit:
            if signal:
                return "both", ticket.limit
            return ("crossed" if row.closed >= ticket.limit else "margin"), ticket.limit
        if signal:
            return "rollback", ticket.limit
        self.used.add(key)
        self.value += 41 + ticket.request
        return "committed", ticket.limit


def progress(rows: list[Row], begin: int, end: int) -> dict:
    if not rows:
        return {}
    stamps = [begin, *(r.reply for r in rows), end]
    return dict(
        completed=len(rows),
        blocked=sum(r.blocked for r in rows),
        missed_deadline=sum(bool(r.limit) and r.reply >= r.limit for r in rows),
        wait=ranks([r.locked - (r.pub_end if r.publication else r.call) for r in rows]),
        latency=ranks([r.reply - r.call for r in rows]),
        completion_gap=ranks([y - x for x, y in zip(stamps, stamps[1:])]),
    )


def audit(job: Job, raw: str, physical: bool = False) -> dict:
    rows = parse(job, raw, physical)
    sim = job.mode.startswith("sim-")
    guard = job.mode.endswith("-on")
    advanced = atomic_order(job, rows)
    model = Model(guard)
    attempts = []
    puts = []
    notices = []
    for r in rows:
        op = job.operations[r.number - 1]
        result, limit = model.advance(op, r)
        if (
            r.result,
            r.limit,
            r.owner,
            r.frame,
            r.grant,
            r.stopped,
            r.lost,
            r.retained,
            r.total,
        ) != (
            result,
            limit,
            model.owner,
            model.frame.number if model.frame else 0,
            model.token,
            int(model.stopped),
            int(model.lost),
            len(model.used),
            model.value,
        ):
            raise ArithmeticError(f"state mismatch at operation {r.number}")
        staged = result in ("committed", "rollback", "both", "margin", "crossed")
        if staged:
            require(
                r.checked <= r.before <= r.after - op.pause and r.after <= r.closing,
                "write bracket",
            )
        else:
            require(r.before == r.after == 0, "unexpected write")
        if op.kind in ("notice", "seal"):
            require(r.closing >= r.checked + op.pause, "notifier pressure")
        if sim:
            locked = op.due + (op.y if op.kind == "take" else 0)
            closing = locked + (op.pause if staged else 0)
            closed = closing + (op.z if op.kind == "fence" else 0)
            require(
                r.call == op.due
                and r.locked == r.validate == r.checked == locked
                and not r.blocked
                and (not staged or (r.before, r.after) == (locked, closing))
                and r.closing == closing
                and r.closed == r.release == closed
                and r.reply == closed + (op.z if op.kind == "take" else 0)
                and (not withdrawal(op) or r.pub_start == r.pub_end == op.due),
                "virtual clock",
            )
        if op.kind in ("fence", "take"):
            attempts.append(r)
        elif op.kind == "put":
            puts.append(r)
        elif withdrawal(op):
            notices.append(r)
    kept = [r for r in attempts if r.result == "committed"]
    staged_rows = [
        r
        for r in attempts
        if r.result in ("committed", "rollback", "both", "margin", "crossed")
    ]
    pending = [r for r in kept if (r.tail & 65535) > r.grant]
    if guard and pending:
        raise ArithmeticError("retained after withdrawal intent")
    workers: dict[str, dict] = {}
    active = [
        r
        for r in rows
        if job.operations[r.number - 1].lane
        or job.operations[r.number - 1].kind in ("put", "take", "fence")
    ]
    begin = min((job.operations[r.number - 1].due for r in active), default=0)
    end = max((r.reply for r in active), default=begin)
    if not sim:
        for lane in range(3):
            group = [r for r in active if job.operations[r.number - 1].lane == lane]
            if group:
                workers[str(lane)] = progress(group, begin, end)
    return dict(
        guard=guard,
        operations=len(rows),
        attempts=len(attempts),
        queued=dict(Counter(r.result for r in puts)),
        outcomes=dict(Counter(r.result for r in attempts)),
        rolled_back=len(staged_rows) - len(kept),
        signal_advances=advanced,
        applied=sum(
            r.result == "delivered"
            or (r.result == "lost" and job.operations[r.number - 1].kind == "loss")
            for r in notices
        ),
        intent_at_validation=sum((r.head & 65535) > r.grant for r in attempts),
        intent_between_observations=sum(
            (r.head & 65535) <= r.grant < (r.tail & 65535) for r in staged_rows
        ),
        pending_retained=len(pending),
        hidden_ns=job.hidden,
        after_hidden=sum(
            job.hidden is not None and r.owner == 1 and r.closing > job.hidden + TICK
            for r in kept
        ),
        ambiguous_hidden=sum(
            job.hidden is not None
            and r.owner == 1
            and r.closing <= job.hidden + TICK
            and r.closed + TICK >= job.hidden
            for r in kept
        ),
        release_at_or_after=sum(r.release >= r.limit for r in kept),
        reply_at_or_after=sum(r.reply >= r.limit for r in kept),
        reply_margin=sum(r.reply < r.limit <= r.reply + TICK for r in kept),
        forced=[
            dict(r._asdict())
            for r in attempts
            if job.operations[r.number - 1].kind == "fence"
        ],
        notifications=[dict(r._asdict()) for r in notices],
        window_ns=end - begin,
        retained_per_second=len(kept) * 1_000_000_000 // (end - begin)
        if end > begin and not sim
        else None,
        workers=workers,
        ns=dict(
            attempt=ranks([r.reply - r.call for r in attempts]),
            wait=ranks([r.locked - r.call for r in attempts]),
            stage=ranks([r.after - r.checked for r in staged_rows]),
            check_to_close=ranks([r.closed - r.checked for r in kept]),
            close_to_reply=ranks([r.reply - r.closed for r in kept]),
            call_to_publication_upper=ranks([r.pub_end - r.call for r in notices]),
            publication_to_lock_upper=ranks([r.locked - r.pub_start for r in notices]),
            publication_to_application_upper=ranks(
                [r.checked - r.pub_start for r in notices]
            ),
            publication_to_application_lower=ranks(
                [r.validate - r.pub_end for r in notices]
            ),
        ),
        final=dict(
            owner=model.owner,
            grant=model.token,
            count=len(model.used),
            value=model.value,
        ),
        trace=[r.result for r in rows] if sim else [],
    )
