"""B14.27B. Integer cost and queue frontiers on sealed P26 event marks."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .labels22 import STATES, check
from .station_handoff import require

TICKS_PER_US = 10
US_PS = 1_000_000
HARD = 5_000_000
CUTOFF = 4_800_000
HORIZON = 4_900_000
COST_US = (0, 1, 2, 5, 10, 25, 50, 100, 250, 1_000)


def _number(token: str, *, signed: bool = False) -> int:
    pattern = r"-?[0-9]{1,38}" if signed else r"[0-9]{1,20}"
    require(bool(re.fullmatch(pattern, token)), "event number")
    return int(token)


@dataclass(frozen=True)
class Event:
    identity: int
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
    scan: int
    mask: int
    wake: int
    scan_state: str

    @property
    def deadline(self) -> int:
        return self.x + HARD

    @property
    def processing(self) -> int:
        return self.computed - self.begin

    @property
    def to_scan(self) -> int:
        return self.begin - self.frontier

    @property
    def to_push(self) -> int:
        return self.push - self.computed

    @property
    def credited(self) -> bool:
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


def parse_event(line: str) -> Event:
    """Read native columns by position, independently of the P26 row parser."""
    fields = line.split(" ")
    require(len(fields) == 22 and fields[0] == "E", "event shape")
    number = {i: _number(x, signed=i in (13, 14))
              for i, x in enumerate(fields) if i not in (0, 12, 21)}
    event = Event(
        number[1], number[2], number[3], number[4], number[5],
        number[6], number[7], number[8], number[9], number[10],
        number[11], fields[12], number[13], number[14], number[15],
        number[16], number[17], number[18], number[19], number[20],
        fields[21],
    )
    check(
        event.identity > 0
        and event.x <= event.admission <= event.frontier
        <= event.begin == event.scan <= event.computed <= event.push
        and event.push_seq > 0
        and event.depth <= 4
        and event.mask < 2**16
        and event.wake == 0
        and event.state in STATES
        and event.scan_state == event.state
        and (event.state != "ok" or event.low <= event.high)
        and (event.state == "ok" or event.low == event.high == 0)
        and (
            event.pop_seq == event.pop == event.done == 0
            or event.pop_seq > event.push_seq
            and event.push <= event.pop <= event.done
        ),
        "event chronology or projection",
    )
    return event


def interval(points: tuple[tuple[int, int, int], ...], x: int,
             radius_us: int) -> tuple[str, int, int]:
    """Independent integer cone intersection in picoseconds."""
    require(
        type(x) is int and x >= 0
        and type(radius_us) is int and 1 <= radius_us <= 500
        and all(type(a) is type(b) is type(word) is int
                and 0 <= a <= b and word >= 0 for a, b, word in points)
        and all(a[1] < b[0] for a, b in zip(points, points[1:])),
        "projection input",
    )
    if not points:
        return "unverified", 0, 0
    lowers = []
    uppers = []
    for first, last, word in points:
        u, v = x - last, x - first
        lowers.append((word - 25) * US_PS + u * (99_980 if u >= 0 else 100_020))
        uppers.append((word + 26) * US_PS + v * (100_020 if v >= 0 else 99_980))
    low, high = max(lowers), min(uppers)
    if low > high:
        return "contradiction", 0, 0
    if high - low >= (2 * radius_us - 1) * US_PS:
        return "wide", 0, 0
    return "ok", low, high


def quantiles(values: list[int]) -> dict:
    require(bool(values) and all(type(v) is int for v in values), "distribution")
    ordered = sorted(values)
    n = len(ordered)
    return dict(
        n=n, minimum=ordered[0], p50=ordered[(n - 1) // 2],
        p95=ordered[(95 * n - 1) // 100],
        p99=ordered[(99 * n - 1) // 100], maximum=ordered[-1],
    )


def credit(event: Event, state: str, added_ticks: int = 0,
           *, contradiction: bool = False) -> bool:
    require(type(added_ticks) is int and added_ticks >= 0, "added processing cost")
    return (
        bool(event.pop_seq)
        and state == "ok"
        and not contradiction
        and event.done + added_ticks < event.deadline
    )


def credit_with_saved_queue_wait(
    event: Event, state: str, added_ticks: int = 0,
    *, contradiction: bool = False,
) -> bool:
    """One-item scenario with fixed sink availability and FIFO order."""
    require(type(added_ticks) is int and added_ticks >= 0,
            "added processing cost")
    if not event.pop_seq:
        return False
    require(event.pop >= event.push, "saved queue wait")
    remainder = max(0, added_ticks - (event.pop - event.push))
    return credit(event, state, remainder, contradiction=contradiction)


def queue_margin(push: int, pop: int, producer_delay: int,
                 sink_delay: int, tie_order: str) -> tuple[int, bool]:
    require(
        all(type(v) is int and v >= 0 for v in (
            push, pop, producer_delay, sink_delay
        ))
        and tie_order in ("pop-first", "push-first"),
        "queue scenario",
    )
    margin = push - pop + producer_delay - sink_delay
    return margin, margin > 0 or margin == 0 and tie_order == "pop-first"
