"""B14.11A. Prefix evidence stages and exact observer-side partitions."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from . import arrival_screen as ar
from .clock_closure import number
from .station_handoff import require


@dataclass(frozen=True)
class Mark:
    index: int
    stage: int
    proximity: int
    residual: int
    elapsed: int

    def words(self) -> tuple[int, ...]:
        return self.index, self.stage, self.proximity, self.residual, self.elapsed

    @property
    def publishable(self) -> bool:
        return False


@dataclass(frozen=True)
class Group:
    """All four records on an otherwise untrusted diagnostic channel."""

    candidate: ar.Record | None
    report: ar.Record
    soc: ar.Record
    delay: ar.Record
    final: ar.Decision

    def __post_init__(self) -> None:
        r, s, d = self.report, self.soc, self.delay
        c = self.candidate
        require(
            (r.kind, s.kind, d.kind) == (ar.REPORT, ar.SOC, ar.DELAY)
            and r.at <= s.at <= d.at
            and r.received <= s.received <= d.received
            and all(v.at <= v.received for v in (r, s, d))
            and r.interface == d.interface
            and (r.value - s.value) & ar.MASK == d.value
            and (c is not None) == (self.final.proximity == ar.NEAR)
            and (
                c is None
                or (
                    c.kind == ar.COMMAND
                    and c.value == 4
                    and c.interface == r.interface
                    and c.at <= r.at
                    and c.at <= c.received <= r.received
                )
            )
            and self.final.elapsed == d.received - r.at,
            "inconsistent stage group",
        )


class Reader:
    """The frozen gate owns committed state. Previews never consume a command."""

    def __init__(self, ms: int):
        self.gate = ar.Screen(ms)
        self.last_command: dict[int, ar.Record] = {}
        self.candidate: ar.Record | None = None
        self.proximity = ar.NONE
        self.signal = ar.UNRESOLVED
        self.groups: list[Group] = []

    def push(self, v: ar.Record) -> Mark | None:
        g = self.gate
        before, timer = g.report, g.soc
        committed = g.push(v)
        if v.kind == ar.COMMAND:
            self.last_command[v.interface] = v
            return None
        if v.kind == ar.RESET:
            self.last_command.clear()
            self.candidate = None
            return None
        if v.kind == ar.REPORT:
            near = [
                used
                for q, used in g.commands.get(v.interface, [])
                if v.at - q <= g.width
            ]
            self.proximity = (
                ar.NONE
                if not near
                else ar.MULTIPLE
                if len(near) > 1
                else ar.REUSED
                if near[0]
                else ar.NEAR
            )
            self.candidate = (
                self.last_command[v.interface] if self.proximity == ar.NEAR else None
            )
            self.signal = ar.UNRESOLVED
            return Mark(
                g.seq + 1, v.kind, self.proximity, self.signal, v.received - v.at
            )
        if before is None:
            raise ArithmeticError("missing preceding report")
        if v.kind == ar.SOC:
            self.signal = ar.residual(g.anchors.get(before.interface), before, v)
            return Mark(
                g.seq + 1, v.kind, self.proximity, self.signal, v.received - before.at
            )
        if (
            committed is None
            or timer is None
            or (self.proximity, self.signal)
            != (committed.proximity, committed.residual)
        ):
            raise ArithmeticError("preview differs from final classification")
        self.groups.append(Group(self.candidate, before, timer, v, committed))
        return Mark(g.seq, v.kind, self.proximity, self.signal, committed.elapsed)


def replay(items: Sequence[ar.Record], ms: int) -> tuple[list[Mark], list[Group]]:
    require(0 < len(items) <= ar.LIMIT, "record count")
    reader = Reader(ms)
    marks = [m for v in items if (m := reader.push(v)) is not None]
    reader.gate.finish()
    if [v.final for v in reader.groups] != ar.replay(items, ms):
        raise ArithmeticError("B14.10A parity")
    return marks, reader.groups


def stats(items: Sequence[int]) -> dict:
    v = sorted(items)
    if not v:
        return dict(n=0)
    n = len(v)
    return dict(
        n=n,
        minimum=v[0],
        p50=v[(n - 1) // 2],
        p95=v[(95 * n - 1) // 100],
        p99=v[(99 * n - 1) // 100],
        maximum=v[-1],
        total=sum(v),
        zero=v.count(0),
    )


def lead(g: Group) -> dict[str, int]:
    r, s, d = g.report, g.soc, g.delay
    return dict(
        report=r.received - r.at,
        soc=s.received - r.at,
        complete=d.received - r.at,
        soc_own=s.received - s.at,
        delay_own=d.received - d.at,
        report_to_soc=s.received - r.received,
        soc_to_delay=d.received - s.received,
        report_to_delay=d.received - r.received,
    )


def summarize(groups: Sequence[Group], processed: dict[int, int]) -> dict:
    """P is explanatory only. It cannot retroactively validate a decision."""
    if not groups:
        return dict(n=0)
    rows = [lead(g) for g in groups]
    stats_by_stage = {k: stats([r[k] for r in rows]) for k in rows[0]}
    applicable = [g for g in groups if g.report.at in processed]
    deadlines = {}
    for attr in ("report", "soc", "delay"):

        def seen(g: Group) -> int:
            return int(getattr(g, attr).received)

        deadlines[attr] = dict(
            at_log={
                str(us): [
                    sum(seen(g) + cost * 10 <= g.report.at + us * 10 for g in groups)
                    for cost in (0, 10, 100)
                ]
                for us in (100, 2000)
            },
            processed=[
                sum(seen(g) + cost * 10 <= processed[g.report.at] for g in applicable)
                for cost in (0, 10, 100)
            ],
        )
    commands = [(g.candidate, g.report) for g in groups if g.candidate is not None]
    return dict(
        n=len(groups),
        durations=stats_by_stage,
        deadlines=deadlines,
        assigned=len(applicable),
        proximity=[sum(g.final.proximity == i for g in groups) for i in range(4)],
        residual=[sum(g.final.residual == i for g in groups) for i in range(4)],
        command_own=stats([c.received - c.at for c, r in commands]),
        command_after_log=stats([c.received - r.at for c, r in commands]),
        command_lead=stats([r.received - c.received for c, r in commands]),
    )


def flush_partition(
    start: int, end: int, calls: Sequence[tuple[int, int]]
) -> tuple[str, dict[str, int]]:
    """Intersect [start,end) with each controller region, classify receipt at end."""
    require(number(start) and number(end) and start <= end, "observer interval")
    totals = dict(before=0, inside=0, between=0, after=0, no_flush=0)
    if not calls:
        totals["no_flush"] = end - start
        return "no_flush", totals
    last = 0
    location = "after"
    for i, (a, b) in enumerate(calls):
        require(number(a) and number(b) and last <= a <= b, "flush order")
        region = "between" if i else "before"
        totals[region] += max(0, min(a, end) - max(last, start))
        totals["inside"] += max(0, min(b, end) - max(a, start))
        if last <= end < a:
            location = region
        if a <= end < b:
            location = "inside"
        last = b
    totals["after"] = max(0, end - max(last, start))
    if sum(totals.values()) != end - start:
        raise ArithmeticError("flush time counted twice")
    return location, totals


def partition(g: Group, start: int, controller: int, processed: int) -> dict[str, int]:
    """Observer path only. Never add intervals from the parallel controller."""
    r, s, d = g.report, g.soc, g.delay
    require(
        number(start)
        and number(controller)
        and number(processed)
        and start <= r.at
        and start <= controller <= processed,
        "assigned marks",
    )
    q = max(controller, d.received, r.at + 1)
    a = max(q, processed)
    v = dict(
        to_log=r.at - start,
        logging_until_first=min(r.received, d.at) - r.at,
        after_last_log_before_first=max(0, r.received - d.at),
        report_to_soc=s.received - r.received,
        soc_to_delay=d.received - s.received,
        waiting_for_pair=q - d.received,
        analysis=a - q,
    )
    if sum(v.values()) != a - start or min(v.values()) < 0:
        raise ArithmeticError("observer accounting")
    return v
