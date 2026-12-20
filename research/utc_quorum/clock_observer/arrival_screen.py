"""Portable causal diagnostic. No identity or publication authority."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .clock_closure import FAST, PPM, SLOW, number
from .station_handoff import require

COMMAND, REPORT, SOC, DELAY, RESET = range(1, 6)
NONE, NEAR, MULTIPLE, REUSED = range(4)
UNRESOLVED, COMPATIBLE, HIGH, LOW = range(4)
WIDTHS = (2, 20, 100)
MS = 10_000
MASK = 2**32 - 1
LIMIT = 100_000


@dataclass(frozen=True)
class Record:
    kind: int
    at: int
    received: int
    interface: int
    value: int
    companion: int = 0

    def words(self) -> tuple[int, ...]:
        return (
            self.kind,
            self.at,
            self.received,
            self.interface,
            self.value,
            self.companion,
        )


@dataclass(frozen=True)
class Decision:
    sequence: int
    proximity: int
    residual: int
    elapsed: int

    def words(self) -> tuple[int, ...]:
        return self.sequence, self.proximity, self.residual, self.elapsed

    @property
    def qualified(self) -> bool:
        return False


def records(live: Iterable[dict]) -> Iterable[Record]:
    """Yield in reader order. No log-time sorting or retrospective joins."""
    for r in live:
        kind = r["kind"]
        if kind not in ("command", "report", "soc_timer", "delay"):
            continue
        at, t = r["raw_timestamp"], r["received_qpc"]
        if kind == "command":
            yield Record(COMMAND, at, t, r["vdev"], r["action"])
        elif kind == "report":
            a, b = r["tsf_low"], r["tsf_high"]
            require(
                number(a)
                and number(b)
                and max(a, b) <= MASK
                and (b << 32) + a == r["tsf_raw"],
                "word join",
            )
            yield Record(REPORT, at, t, r["vdev"], r["tsf_raw"])
        elif kind == "soc_timer":
            yield Record(SOC, at, t, 0, r["soc_timer_raw"], r["g_tsf_raw"])
        else:
            yield Record(DELAY, at, t, r["vdev"], r["tsf_delay_raw"])


def residual(anchor: tuple[int, int, int] | None, report: Record, soc: Record) -> int:
    if anchor is None or not 0 < report.at - anchor[0] <= 3000 * MS:
        return UNRESOLVED
    dt, ds = report.value - anchor[1], soc.value - anchor[2]
    if not (0 < dt <= 10**7 and 1 < ds <= 10**7):
        return UNRESOLVED
    if (dt - 26) * 10**12 > (ds + 1) * FAST * (PPM + 200):
        return HIGH
    if (dt + 26) * 10**12 < (ds - 1) * SLOW * (PPM - 200):
        return LOW
    return COMPATIBLE


class Screen:
    """Consume one ordered channel. Discard the instance after any error."""

    def __init__(self, width_ms: int):
        require(type(width_ms) is int and width_ms in WIDTHS, "width")
        self.width = width_ms * MS
        self.seq = 0
        self.last = 0
        self.log = 0
        self.report: Record | None = None
        self.soc: Record | None = None
        self.commands: dict[int, list[tuple[int, bool]]] = {}
        self.anchors: dict[int, tuple[int, int, int]] = {}
        self.failed = False

    def push(self, e: Record) -> Decision | None:
        require(not self.failed, "failed stream")
        self.failed = True
        result = self._accept(e)
        self.failed = False
        return result

    def _accept(self, e: Record) -> Decision | None:
        require(
            isinstance(e, Record)
            and all(number(v) for v in e.words())
            and 1 <= e.kind <= RESET
            and e.interface < 256
            and 0 < e.at <= e.received
            and self.last <= e.received
            and (e.kind == SOC or not e.companion),
            "record",
        )
        self.last = e.received
        if e.kind == RESET:
            require(
                not e.interface and not e.value and self.report is None,
                "reset during group",
            )
            self.commands.clear()
            self.anchors.clear()
            self.report = self.soc = None
            self.log = 0
            return None
        require(e.at >= self.log, "log disorder")
        self.log = e.at
        if e.kind == COMMAND:
            require(e.value == 4 and self.report is None, "action or interleaving")
            items = self.commands.setdefault(e.interface, [])
            items.append((e.at, False))
            del items[:-2]
            return None
        if e.kind == REPORT:
            require(self.report is None, "interleaved report")
            self.report = e
            return None
        if e.kind == SOC:
            require(
                self.report is not None and self.soc is None and e.interface == 0,
                "timer order",
            )
            self.soc = e
            return None
        r, s = self.report, self.soc
        if r is None or s is None:
            raise ValueError("incomplete group")
        require(
            r.interface == e.interface and (r.value - s.value) & MASK == e.value,
            "group identity or residue",
        )
        items = self.commands.get(r.interface, [])
        near = [
            i for i, (stamp, used) in enumerate(items) if r.at - stamp <= self.width
        ]
        if not near:
            state = NONE
        elif len(near) > 1:
            state = MULTIPLE
        else:
            i = near[0]
            state = REUSED if items[i][1] else NEAR
        for i in near:
            items[i] = (items[i][0], True)
        signal = residual(self.anchors.get(r.interface), r, s)
        if state == NEAR:
            self.anchors[r.interface] = (r.at, r.value, s.value)
        self.report = self.soc = None
        self.seq += 1
        return Decision(self.seq, state, signal, e.received - r.at)

    def finish(self) -> None:
        require(not self.failed and self.report is None, "truncated or invalid stream")


def replay(events: Iterable[Record], ms: int) -> list[Decision]:
    gate = Screen(ms)
    decisions = []
    count = 0
    for count, e in enumerate(events, 1):
        require(count <= LIMIT, "record count")
        d = gate.push(e)
        if d is not None:
            decisions.append(d)
    require(count > 0, "empty stream")
    gate.finish()
    return decisions
