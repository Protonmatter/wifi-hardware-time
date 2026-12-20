"""B14.22B. Independent eligibility, affine certificates and an ordered FIFO oracle."""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Iterator
from dataclasses import dataclass

from . import labels21 as exact
from .capture import sha
from .clock_closure import number
from .station_handoff import require
from .validation18 import LIMIT, Stream

LAG = 5_000_000
DELAY = 250_000
TTL = 30_000_000
STATES = (
    "tail",
    "unsupported",
    "unverified",
    "contradiction",
    "wide",
    "ok",
    "overload",
)
MASK = 2**64 - 1


def check(ok: bool, reason: str) -> None:
    if not ok:
        raise ArithmeticError(reason)


@dataclass(frozen=True)
class Job:
    stream: Stream
    targets: tuple[int, ...] = ()
    lag: int = LAG
    delay: int = DELAY
    radius: int = 500
    capacity: int = 16

    def __post_init__(self) -> None:
        s = self.stream
        require(
            isinstance(s, Stream)
            and number(self.lag)
            and self.lag <= TTL
            and number(self.delay)
            and self.delay <= TTL
            and number(self.radius)
            and 1 <= self.radius <= 1_000_000
            and number(self.capacity)
            and 1 <= self.capacity <= 65536
            and s.end <= LIMIT - max(self.lag, self.delay + 1)
            and type(self.targets) is tuple
            and len(self.targets) <= 100000
            and all(number(x) and s.start <= x < s.end for x in self.targets)
            and self.targets == tuple(sorted(self.targets)),
            "label schedule",
        )
        expiry: deque[int] = deque()
        reset = -1
        for event in s.events:
            require(event.p is None or event.p.lo > reset, "capture straddles reset")
            while expiry and expiry[0] <= event.q:
                expiry.popleft()
            if event.p is None or event.p.lo + TTL <= event.q:
                expiry.clear()
                reset = event.q
            else:
                expiry.append(event.p.lo + TTL)
                require(len(expiry) <= 16, "observation storage")

    def request(self, timed: bool = False) -> str:
        require(
            type(timed) is bool and (not timed or bool(self.targets)), "request mode"
        )
        s = self.stream
        mode = "B22" if timed else "L22"
        lines = [
            f"{mode} {s.start} {s.end} {len(s.events)} {self.lag} "
            f"{self.delay} {self.radius} {self.capacity} {len(self.targets)}"
        ]
        for e in s.events:
            p = e.p
            payload = "0 0 0 0" if p is None else f"{p.lo} {p.hi} {p.tsf} 1"
            lines.append(f"{e.q} {payload}")
        lines.extend(map(str, self.targets))
        text = "\n".join(lines) + "\n"
        require(len(text) <= 2_000_000, "oversize request")
        return text


@dataclass(frozen=True)
class Slice:
    start: int
    stop: int
    state: str
    ids: tuple[int, ...] = ()
    anchors: tuple[exact.Anchor, ...] = ()
    first_q: int = 0


def _epochs(s: Stream) -> Iterator[tuple[int, int, list[int]]]:
    """Independent of joint_replay.windows and labels21._slices. IDs start at 1."""
    first = stop = s.start
    ids: list[int] = []
    for i, e in enumerate(s.events, 1):
        p = e.p
        if p is None or e.q >= p.lo + TTL or e.q >= stop:
            if ids:
                stop = min(stop, e.q)
                yield first, stop, ids
                ids = []
            if p is None or e.q >= p.lo + TTL:
                continue
        if not ids:
            first = max(stop, p.hi)
        ids.append(i)
        stop = min(s.end, p.lo + TTL)
    if ids:
        yield first, stop, ids


def slices(job: Job) -> Iterator[Slice]:
    """Partition target space by support and every change of eligible observations."""
    s = job.stream
    cursor = s.start
    tail = max(cursor, s.end - job.lag)
    for first, stop, ids in _epochs(s):
        end = stop - job.lag
        if first >= end:
            continue
        if cursor < first:
            yield Slice(cursor, first, "unsupported")
        cursor = end
        changes: dict[int, list[int]] = {first: [], end: []}
        for i in ids:
            e = s.events[i - 1]
            p = e.p
            if p is None:
                raise ArithmeticError("epoch member")
            left = max(first, e.q + job.delay + 1 - job.lag)
            right = min(end, p.lo + TTL - job.lag)
            if left < right:
                changes.setdefault(left, []).append(i)
                changes.setdefault(right, []).append(-i)
        active: dict[int, exact.Anchor] = {}
        start = first
        for x in sorted(changes):
            if start < x:
                members = tuple(sorted(active))
                yield Slice(
                    start,
                    x,
                    "active" if members else "unverified",
                    members,
                    tuple(active[k] for k in members),
                    s.events[ids[0] - 1].q,
                )
            for k in changes[x]:
                if k < 0:
                    del active[-k]
                else:
                    a = s.events[k - 1].p
                    if a is None:
                        raise ArithmeticError("missing point")
                    active[k] = exact.Anchor(2 * a.lo, 2 * a.hi, a.tsf)
            start = x
    if cursor < tail:
        yield Slice(cursor, tail, "unsupported")
    if tail < s.end:
        yield Slice(tail, s.end, "tail")


def _point(s: Slice, x: int, radius: int) -> tuple[str, int, int, int, int]:
    """Recover the two witnesses independently, including on crossed intervals."""
    if not s.ids:
        return s.state, 0, 0, 0, 0
    lowers = []
    uppers = []
    for a in s.anchors:
        u, v = x - a.hi // 2, x - a.lo // 2
        lowers.append((a.word - 25) * 1_000_000 + u * (99980 if u >= 0 else 100020))
        uppers.append((a.word + 26) * 1_000_000 + v * (100020 if v >= 0 else 99980))
    lo, hi = max(lowers), min(uppers)
    ref = exact.interval(s.anchors, x, "intersection")
    check(
        (ref is None and lo > hi)
        or (ref is not None and ref[0] * exact.US == lo and ref[1] * exact.US == hi),
        "signed reference",
    )
    state = (
        "contradiction"
        if lo > hi
        else "wide"
        if hi - lo >= (2 * radius - 1) * exact.US
        else "ok"
    )
    return state, s.ids[lowers.index(lo)], s.ids[uppers.index(hi)], lo, hi


def certificate(job: Job, lines: Iterator[str], score: dict) -> dict:
    """Two endpoint tests suffice only after excluding *all* interior kinks."""
    counts = Counter(dict.fromkeys(STATES[:-1], 0))
    cursor = last_ok = job.stream.start
    longest = pieces = peak = 0
    for s in slices(job):
        check(cursor == s.start, "reference partition")
        peak = max(peak, len(s.ids))
        while cursor < s.stop:
            line = next(lines, "")
            cols = line.split(" ")
            check(
                len(cols) == 12
                and cols[2].isascii()
                and cols[2].isdecimal()
                and len(cols[2]) <= 19,
                "piece shape",
            )
            stop = int(cols[2])
            check(pieces < 200000 and cursor < stop <= s.stop, "eligibility boundary")
            check(
                not any(
                    2 * cursor < k < 2 * (stop - 1)
                    for a in s.anchors
                    for k in (a.lo, a.hi)
                ),
                "interior kink",
            )
            state, low, high, left, right = _point(s, cursor, job.radius)
            end_state, low2, high2, u, v = _point(s, stop - 1, job.radius)
            check((state, low, high) == (end_state, low2, high2), "interior switch")
            first, last = (s.ids[0], s.ids[-1]) if s.ids else (0, 0)
            check(
                len(s.ids) == (last - first + 1 if first else 0),
                "noncontiguous evidence",
            )
            check(
                line
                == f"P {cursor} {stop} {state} {first} {last} {low} {high} {left} {right} {u} {v}",
                "piece identity or endpoints",
            )
            counts[state] += stop - cursor
            if state == "ok":
                longest = max(longest, cursor - last_ok)
                last_ok = stop
            cursor = stop
            pieces += 1
    longest = max(longest, job.stream.end - last_ok)
    expected = score["methods"]["intersection"][str(job.radius)]
    check(
        cursor == job.stream.end
        and sum(counts.values()) == score["ticks"]
        and score["lag_ticks"] == job.lag
        and all(score[k] == counts[k] for k in ("tail", "unsupported", "unverified"))
        and score["exposed"] == counts["contradiction"] + counts["wide"] + counts["ok"]
        and expected
        == dict(
            credited=counts["ok"],
            longest=longest,
            contradiction=counts["contradiction"],
            too_wide=counts["wide"],
            target=not counts["contradiction"]
            and 200 * counts["ok"] >= 199 * score["ticks"],
        ),
        "B14.21 parity",
    )
    return dict(
        ticks=score["ticks"],
        counts=dict(counts),
        longest=longest,
        pieces=pieces,
        peak_active=peak,
        target=expected["target"],
    )


def _delivery(job: Job) -> Iterator[tuple[int, int, str, int, int, int]]:
    """Emit actual delivery order, interleaving immediate overflow acknowledgements."""
    parts = iter(slices(job))
    s = next(parts)
    pending: deque[tuple[int, int]] = deque()
    for i in range(len(job.targets) + 1):
        close = i == len(job.targets)
        now = job.stream.end if close else job.targets[i]
        while pending and (close or pending[0][1] + job.lag <= now):
            index, x = pending.popleft()
            while x >= s.stop:
                s = next(parts)
            state, _, _, lo, hi = _point(s, x, job.radius)
            # The retrospective schedule backdates support to first H. The
            # online consumer cannot know that support before its first Q.
            if state == "unverified" and x + job.lag < s.first_q:
                state = "unsupported"
            if state != "ok":
                lo = hi = 0
            yield index, x, state, lo, hi, len(pending) + 1
        if not close:
            if len(pending) == job.capacity:
                yield i + 1, now, "overload", 0, 0, len(pending)
            else:
                pending.append((i + 1, now))


def fifo(job: Job, lines: Iterator[str] | None = None) -> dict:
    counts = Counter(dict.fromkeys(STATES, 0))
    checksum = peak = 0
    last_drop = recovered = None
    for i, x, state, lo, hi, occupancy in _delivery(job):
        ack = state == "overload"
        if ack:
            last_drop = i
            recovered = None
        elif (
            last_drop is not None
            and i > last_drop
            and state == "ok"
            and recovered is None
        ):
            recovered = i
        peak = max(peak, occupancy)
        counts[state] += 1
        for value in (i, x, STATES.index(state) + 1, lo, hi):
            checksum = (checksum * 1000003 + value) & MASK
        if lines is not None:
            row = f"R {i} {x}" if ack else f"E {i} {x} {state} {lo} {hi}"
            check(next(lines, "") == row, "event identity, payload or delivery order")
    total = len(job.targets)
    rejected = counts["overload"]
    check(sum(counts.values()) == total, "FIFO accounting")
    if lines is not None:
        check(
            next(lines, "") == f"S {total-rejected} {rejected} {peak}"
            and next(lines, None) is None,
            "queue summary",
        )
    return dict(
        inputs=total,
        accepted=total - rejected,
        peak=peak,
        capacity=job.capacity,
        counts=dict(counts),
        checksum=checksum,
        last_drop=last_drop,
        recovered=recovered,
    )


def audit(job: Job, wire: str, score: dict | None = None) -> dict:
    check(
        0 < len(wire) <= 80_000_000 and wire.isascii() and wire.endswith("\n"), "frame"
    )
    if score is None:
        score = exact.score(
            job.stream, exact.Design(delay=job.delay), (job.lag,), (job.radius,)
        )[0]
    lines = iter(wire[:-1].split("\n"))
    return dict(
        request=sha(job.request().encode("ascii")),
        response=sha(wire.encode("ascii")),
        coverage=certificate(job, lines, score),
        queue=fifo(job, lines),
    )
