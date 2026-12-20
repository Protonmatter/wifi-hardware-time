"""Independent B14.23A serial replay of generated application transactions."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import NamedTuple

from clock_observer.station_handoff import require

TICK = 100
HORIZON = 900_000_000
LEASE = 500_000_000


class Op(NamedTuple):
    lane: int
    due: int
    kind: str
    x: int = 0
    y: int = 0
    z: int = 0
    pause: int = 0


@dataclass(frozen=True)
class Job:
    mode: str
    operations: tuple[Op, ...]
    hidden: int | None = None

    def request(self) -> str:
        return f"{self.mode} {len(self.operations)}\n" + "".join(
            " ".join(map(str, op)) + "\n" for op in self.operations
        )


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


class Frame(NamedTuple):
    number: int
    era: int
    q: int
    cutoff: int


class Work(NamedTuple):
    owner: int
    request: int
    frame: Frame
    deadline: int

    @property
    def limit(self) -> int:
        return min(HORIZON, self.frame.q + LEASE, self.deadline, self.frame.cutoff)


def decode(job: Job, raw: str, physical: bool = False) -> list[Row]:
    lines = raw.split("\n")
    require(len(lines) == len(job.operations) + 1 and lines[-1] == "", "row count")
    rows = []
    serial: dict[int, Row] = {}
    last: dict[int, Row] = {}
    fence = seal = None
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
            and r.order not in serial
            and r.blocked in (0, 1),
            "operation identity",
        )
        require(
            op.due
            <= r.call
            <= r.locked
            <= r.validate
            <= r.checked
            <= r.release
            <= r.reply
            <= 60_000_000_000,
            "counter order",
        )
        if physical:
            require(all(t % TICK == 0 for t in r[2:10]), "physical tick")
        if op.lane in last:
            prior = last[op.lane]
            require(prior.reply <= r.call and prior.order < r.order, "worker order")
        last[op.lane] = r
        if op.kind == "fence":
            fence = r
        if op.kind == "seal":
            seal = r
        serial[r.order] = r
        rows.append(r)
    result = [serial[i] for i in range(1, len(rows) + 1)]
    latest = 0
    for r in result:
        op = job.operations[r.number - 1]
        require(r.locked + TICK >= latest, "overlapping critical sections")
        latest = max(latest, r.release)
        if job.mode != "sim" and op.lane:
            require(
                last[0].reply <= r.call + TICK and last[0].order < r.order,
                "producer join",
            )
    if job.mode == "blocked":
        require(
            fence is not None
            and seal is not None
            and seal.blocked == 1
            and fence.order < seal.order
            and fence.checked <= seal.call + TICK
            and seal.call <= fence.release + TICK
            and (not fence.before or seal.call <= fence.before + TICK),
            "blocked revoke",
        )
    return result


class Model:
    def __init__(self) -> None:
        self.owner = 1
        self.frame: Frame | None = None
        self.generation = self.token = self.value = 0
        self.stopped = self.lost = False
        self.slots: dict[int, Work] = {}
        self.requests: set[tuple[int, int]] = set()
        self.used: set[tuple[int, int]] = set()
        self.checked: int | None = None

    def verdict(self, item: Work, time: int) -> str:
        if item.owner != self.owner:
            return "incarnation"
        if self.frame != item.frame:
            return "replaced"
        if self.lost or self.token != 2 * item.frame.era:
            return "authority"
        return "expired" if time >= item.limit else "ok"

    def advance(self, op: Op, row: Row) -> tuple[str, int]:
        _, due, kind, x, y, z, _ = op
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
        if kind == "loss":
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
        if kind == "hold":
            return "held", 0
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
        require(kind in ("take", "fence", "unsafe", "probe"), "operation")
        if x not in self.slots:
            return "absent", 0
        ticket = self.slots[x]
        key = (ticket.owner, ticket.request)
        if key in self.used:
            return "duplicate", ticket.limit
        answer = self.verdict(ticket, row.validate)
        if kind == "unsafe":
            require(self.checked == x and answer == "authority", "unsafe control")
            self.checked = None
            answer = "unsafe"
        elif answer != "ok":
            return answer, ticket.limit
        elif kind == "probe":
            self.checked = x
            return "checked", ticket.limit
        elif row.after >= ticket.limit:
            return "crossed", ticket.limit
        elif row.after + TICK >= ticket.limit:
            return "margin", ticket.limit
        else:
            answer = "committed"
        self.used.add(key)
        self.value += 41 + ticket.request
        return answer, ticket.limit


def ranks(samples: list[int]) -> dict[str, int]:
    ordered = sorted(samples)
    if not ordered:
        return {}
    return {f"p{p}": ordered[(len(samples) * p - 1) // 100] for p in (50, 95, 99)} | {
        "max": ordered[-1],
        "n": len(samples),
    }


def audit(job: Job, raw: str, physical: bool = False) -> dict:
    rows = decode(job, raw, physical)
    model = Model()
    attempts: list[Row] = []
    puts: list[Row] = []
    notices: list[Row] = []
    fences: list[Row] = []
    trace: list[str] = []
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
            raise ArithmeticError(f"state or verdict mismatch at step {r.order}")
        written = result in ("committed", "crossed", "margin", "unsafe")
        if written:
            require(
                r.checked <= r.before <= r.after - op.pause and r.after <= r.release,
                "write marks",
            )
        else:
            require(r.before == r.after == 0, "unexpected write")
        if op.kind == "hold":
            require(r.checked >= r.validate + op.pause, "short hold")
        if job.mode == "sim":
            sample = op.due + (op.y if op.kind == "take" else 0)
            release = sample + (op.pause if written or op.kind == "hold" else 0)
            require(
                r.call == op.due
                and r.locked == r.validate == sample
                and r.checked == sample + (op.pause if op.kind == "hold" else 0)
                and not r.blocked
                and (not written or (r.before, r.after) == (sample, release))
                and r.release == release
                and r.reply == release + (op.z if op.kind == "take" else 0),
                "mock timing",
            )
            trace.append(result)
        if op.kind in ("take", "fence"):
            attempts.append(r)
            if op.kind == "fence":
                fences.append(r)
        elif op.kind == "put":
            puts.append(r)
        elif op.kind in ("notice", "seal") and op.y % 2:
            notices.append(r)
    kept = [r for r in attempts if r.result == "committed"]
    staged = [r for r in attempts if r.result in ("committed", "crossed", "margin")]
    unreported = [
        r
        for r in kept
        if r.owner == 1 and job.hidden is not None and r.before > job.hidden + TICK
    ]
    last = rows[-1]
    return dict(
        operations=len(rows),
        attempts=len(attempts),
        queued=dict(Counter(r.result for r in puts)),
        outcomes=dict(Counter(r.result for r in attempts)),
        blocked=sum(r.blocked for r in attempts),
        blocked_put=sum(r.blocked for r in puts),
        unsafe=sum(r.result == "unsafe" for r in rows),
        final=dict(
            owner=last.owner,
            frame=last.frame,
            grant=last.grant,
            stopped=last.stopped,
            lost=last.lost,
            count=last.retained,
            value=last.total,
        ),
        hidden_ns=job.hidden,
        after_hidden=len(unreported),
        ambiguous_hidden=sum(
            job.hidden is not None
            and r.owner == 1
            and r.before <= job.hidden + TICK
            and r.after + TICK >= job.hidden
            for r in kept
        ),
        release_at_or_after=sum(r.release >= r.limit for r in kept),
        reply_at_or_after=sum(r.reply >= r.limit for r in kept),
        reply_margin=sum(r.reply < r.limit <= r.reply + TICK for r in kept),
        fences=[dict(r._asdict()) for r in fences],
        notifications=[
            dict(
                order=r.order,
                call=r.call,
                locked=r.locked,
                validate=r.validate,
                checked=r.checked,
                release=r.release,
                reply=r.reply,
                blocked=r.blocked,
                result=r.result,
            )
            for r in notices
        ],
        ns=dict(
            wait=ranks([r.locked - r.call for r in attempts]),
            attempt=ranks([r.reply - r.call for r in attempts]),
            put_wait=ranks([r.locked - r.call for r in puts]),
            staged=ranks([r.after - r.checked for r in staged]),
            sample_to_effect=ranks([r.after - r.validate for r in kept]),
            effect=ranks([r.after - r.checked for r in kept]),
            effect_lower=ranks([r.before - r.checked for r in kept]),
            effect_to_reply_upper=ranks([r.reply - r.before for r in kept]),
            effect_to_reply_lower=ranks([r.reply - r.after for r in kept]),
            reply=ranks([r.reply - r.checked for r in kept]),
            release=ranks([r.release - r.checked for r in kept]),
            notice_wait=ranks([r.locked - r.call for r in notices]),
        ),
        trace=trace,
    )
