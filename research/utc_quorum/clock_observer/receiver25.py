"""Independent receiver decision and ordering audit for the B14.25A fixture."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import NamedTuple

from .clock_closure import number
from .labels22 import check
from .pace23 import _distribution, _numbers
from .station_handoff import require

TICK = 100
MS = 1_000_000
CASES = (
    "fresh",
    "before",
    "during",
    "after",
    "loss",
    "receiver",
    "source",
    "frame",
    "duplicate",
    "overflow",
    "timeout",
    "crossing",
    "damaged",
    "renewed",
    "unavailable",
    "hidden",
    "stale",
    "margin",
    "equality",
    "early",
    "over",
    "width",
    "era",
    "restart_replay",
)
VIRTUAL = {"margin": -100, "equality": 0, "early": -200, "over": 100}
DENIED = {"receiver", "source", "frame", "era"}


@dataclass(frozen=True)
class Job:
    live: bool
    guard: bool
    repeats: int = 1

    def request(self) -> str:
        require(
            type(self.live) is bool
            and type(self.guard) is bool
            and number(self.repeats)
            and 1 <= self.repeats <= 96,
            "receiver job",
        )
        return f"{int(self.live)} {int(self.guard)} {self.repeats}\n"


class Mark(NamedTuple):
    slot: int
    request: int
    limit: int
    queued: int
    ack: int
    depth: int
    taken: int
    head: int
    first: int
    before: int
    after: int
    decision: int
    tail: int
    closed: int
    released: int
    reply: int
    retained: int
    total: int
    status: str


def _fields(it, kind: str, n: int) -> list[str]:
    words = next(it, "").split(" ")
    check(len(words) == n + 1 and words[0] == kind, "receiver row shape")
    return words[1:]


def _role(case: str, i: int, row: Mark, guard: bool, seen: set[int]) -> str:
    if case in ("damaged", "renewed"):
        return "binding"
    if row.request in seen:
        return "duplicate"
    if guard:
        if case in DENIED:
            return {"frame": "replaced", "receiver": "restart"}.get(case, case)
        if case in ("before", "stale"):
            return "withdrawn"
        if case == "loss":
            return "loss"
        if row.first + TICK >= row.limit:
            return "expired"
        expired = row.closed + TICK >= row.limit
        if case == "during":
            return "both" if expired else "cancel"
        if expired:
            return "rollback"
    return "committed"


def audit(job: Job, wire: str) -> dict:
    check(
        0 < len(wire) <= 4_000_000 and wire.isascii() and wire.endswith("\n"),
        "receiver frame",
    )
    lines = iter(wire[:-1].split("\n"))
    check(next(lines, "") == "S25 " + job.request().strip(), "receiver header")
    outcomes: dict[str, Counter[str]] = {}
    counts: Counter[str] = Counter()
    residence = []
    effects = []
    latency = []
    for repeat in range(job.repeats):
        for code, case in enumerate(CASES):
            if case in VIRTUAL and job.live:
                continue
            stats = outcomes.setdefault(case, Counter())
            (
                cycle,
                idx,
                n,
                handoff,
                pub_start,
                publication,
                pub_end,
                count,
                value,
                gate,
            ) = _numbers(_fields(lines, "B", 10))
            expected = (
                6
                if case == "overflow"
                else 2
                if case in ("duplicate", "restart_replay")
                else 1
            )
            check(
                (cycle, idx, n) == (repeat, code, expected), "wrong order or population"
            )
            check(max(handoff, pub_end) < 60_000 * MS, "unbounded trial")
            if not job.live:
                check(handoff == pub_start == pub_end == 0, "virtual producer")
            original = 2 * MS if case in {"timeout", "crossing", *VIRTUAL} else 420 * MS
            early = case in ("before", "loss", "stale")
            signal = 2 if case == "loss" else 1
            if early:
                check(
                    publication == 4 + signal and pub_start <= pub_end <= handoff,
                    "pre-delivery signal",
                )
            elif case not in ("during", "after"):
                check(
                    pub_start == publication == pub_end == 0, "unrequested publication"
                )
            ordinal = 2 if case == "stale" else int(early)
            mark = signal if early else 0
            seen: set[int] = set()
            depth = total = ack = 0
            reply = handoff
            injected = False
            for i in range(1, n + 1):
                cols = _fields(lines, "R", 19)
                r = Mark._make([*_numbers(cols[:-1]), cols[-1]])
                actual = _numbers(_fields(lines, "T", 15))
                request = 1 if case in ("duplicate", "restart_replay") else i
                check(
                    (r.slot, r.request, r.limit) == (i, request, original)
                    and ack <= r.ack <= handoff
                    and (r.queued == 0 or ack <= r.queued <= r.ack),
                    "request binding",
                )
                if early:
                    check(r.ack <= pub_start, "revocation before acknowledgment")
                if case == "width":
                    expected_state = "wide"
                elif depth == 4 and ack + TICK < original and r.status == "overflow":
                    # Capacity was checked before the ack. The initial clock
                    # sample is absent, so the final ack can cross expiry.
                    expected_state = "overflow"
                elif r.ack + TICK >= original:
                    expected_state = "sender_expired"
                elif depth == 4:
                    expected_state = "overflow"
                else:
                    check(ack <= r.queued, "queue time before previous offer")
                    depth += 1
                    expected_state = (
                        "unavailable" if case == "unavailable" else "queued"
                    )
                if depth == 4 and expected_state == "sender_expired":
                    check(not r.queued, "admission into full queue")
                ack = r.ack
                check(depth == r.depth, "bounded queue")
                counts["offered"] += 1
                if expected_state != "queued":
                    check(not any(actual), "payload on refusal")
                    check(
                        r.status == expected_state and not any(r[6:18]),
                        "invalid admission refusal",
                    )
                    if expected_state in ("wide", "overflow"):
                        check(not r.queued, "unadmitted timestamp")
                    stats[r.status] += 1
                    continue
                lo = 1_000_000_000_000 + 1_000_000 * request
                expected_ticket = [
                    1,
                    1,
                    1,
                    1,
                    request,
                    0,
                    450 * MS,
                    original + int(case == "renewed"),
                    lo + int(case == "damaged"),
                    lo + 498_000_000,
                    250,
                    1
                    + int(case == "receiver" or (case == "restart_replay" and i == 2)),
                    1 + int(case == "source"),
                    1 + int(case == "era"),
                    1 + int(case == "frame"),
                ]
                check(
                    actual == expected_ticket, "receiver ticket or authority mismatch"
                )
                check(
                    r.ack <= r.taken
                    and reply <= r.taken + (TICK if reply == handoff and i == 1 else 0)
                    and r.taken <= r.first <= r.released <= r.reply <= 60_000 * MS,
                    "handoff order",
                )
                if case == "timeout":
                    check(r.taken >= 3 * MS, "timeout bypass")
                if case == "overflow":
                    check(r.taken >= MS, "slow worker bypass")
                if not job.live:
                    expected_now = (
                        3 * MS if case == "timeout" else MS if case == "overflow" else 0
                    )
                    check(
                        handoff == r.ack == r.queued == 0
                        and r.taken == r.first == expected_now,
                        "virtual arrival",
                    )
                ordinal += 1
                check(r.head == 4 * ordinal + mark, "first observation")
                state = _role(case, i, r, job.guard, seen)
                check(state == r.status, "receiver verdict")
                staged = state in ("committed", "both", "cancel", "rollback")
                if staged:
                    check(
                        r.first
                        <= r.before
                        <= r.after
                        <= r.decision
                        <= r.closed
                        <= r.released,
                        "staging interval",
                    )
                    if case == "crossing":
                        check(r.decision >= original + 1, "no forced crossing")
                    if case == "during":
                        ordinal += 1
                        mark = 1
                        check(
                            r.after <= pub_start + TICK
                            and pub_start <= pub_end <= r.decision + TICK
                            and publication == 4 * ordinal + mark,
                            "withdrawal before decision",
                        )
                        injected = True
                    ordinal += 1
                    check(r.tail == 4 * ordinal + mark, "final observation")
                    if case == "after":
                        ordinal += 1
                        mark = 1
                        check(
                            r.decision <= pub_start + TICK
                            and pub_start <= pub_end <= r.closed + TICK
                            and publication == 4 * ordinal + mark,
                            "withdrawal after decision",
                        )
                        injected = True
                    if not job.live:
                        close = (
                            original + 1
                            if case == "crossing"
                            else original + VIRTUAL[case]
                            if case in VIRTUAL
                            else r.first
                        )
                        check(
                            r.before == r.after == r.first
                            and r.decision
                            == r.closed
                            == r.released
                            == r.reply
                            == close,
                            "virtual write",
                        )
                else:
                    check(not any(r[9:14]), "refused operation mutated")
                    if not job.live:
                        check(r.released == r.reply == r.first, "virtual refusal")
                if state == "committed":
                    check(r.request not in seen, "duplicate effect")
                    seen.add(r.request)
                    total += 41 + r.request
                    counts["committed"] += 1
                    known = (
                        case in DENIED or r.tail % 4 != 0 or r.closed + TICK >= r.limit
                    )
                    counts["obsolete"] += int(known)
                    counts["hidden"] += int(case == "hidden")
                    counts["after_final"] += int(case == "after")
                    counts["reply_after_deadline"] += int(r.reply >= r.limit)
                    effects.append(r.closed - r.first)
                if state in ("both", "cancel", "rollback"):
                    counts["rolled_back"] += 1
                check((len(seen), total) == (r.retained, r.total), "private state")
                reply = r.reply
                stats[state] += 1
                latency.append(r.reply - r.ack)
                residence.append(r.taken - r.ack)
                counts["dequeued"] += 1
            if not injected and case in ("during", "after"):
                check(not (publication or pub_start or pub_end), "orphan notice")
            check(
                (gate, value, count) == (4 * ordinal + mark, total, len(seen)),
                "terminal state",
            )
    check(
        next(lines, None) is None and (not job.guard or counts["obsolete"] == 0),
        "extra record or stale effect",
    )
    return dict(
        guard=job.guard,
        repeats=job.repeats,
        totals=dict(counts),
        cases={k: dict(v) for k, v in outcomes.items()},
        queue_ns=_distribution(residence),
        check_to_close_ns=_distribution(effects),
        ack_to_reply_ns=_distribution(latency),
    )
