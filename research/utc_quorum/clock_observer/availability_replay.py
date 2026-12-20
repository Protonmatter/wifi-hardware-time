"""Combine completed diagnostic and controller receipts, never future slot labels."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Sequence

from . import current_projection as cp, evidence_stages as es
from .clock_closure import number
from .station_handoff import require


@dataclass(frozen=True)
class Terminal:
    lower: int
    io: int
    received: int

    def __post_init__(self) -> None:
        require(
            all(number(v) for v in (self.lower, self.io, self.received))
            and self.lower <= self.io <= self.received,
            "terminal receipt",
        )


@dataclass(frozen=True)
class Join:
    group: es.Group
    receipt: Terminal
    q: int
    valid: bool


class Pairer:
    """One outstanding operation. Candidate at Q only under an ownership premise."""

    def __init__(self) -> None:
        self.terminal: Terminal | None = None
        self.group: es.Group | None = None
        self.seen = 0
        self.last = 0
        self.failed = False

    def push(self, x: Terminal | es.Group) -> Join | None:
        require(not self.failed, "latched join failure")
        self.failed = True
        at = x.received if isinstance(x, Terminal) else x.delay.received
        require(at >= self.seen, "receipt order")
        self.seen = at
        if isinstance(x, Terminal):
            require(
                self.terminal is None and x.lower > self.last, "overlapping receipt"
            )
            self.terminal = x
        elif x.candidate is not None:
            require(self.group is None, "two candidate groups")
            self.group = x
        a, g = self.terminal, self.group
        result = None
        if a is not None and g is not None:
            c = g.candidate
            require(
                c is not None
                and a.lower <= c.at <= a.io
                and c.received <= g.report.received,
                "command outside operation",
            )
            self.last = max(at, g.report.at + 1)
            result = Join(g, a, self.last, g.report.at - a.lower <= 20_000)
            self.terminal = self.group = None
        self.failed = False
        return result

    def finish(self) -> None:
        require(
            not self.failed and self.group is None and self.terminal is None,
            "pending operation",
        )


def join(receipts: Sequence[Terminal], groups: Sequence[es.Group]) -> list[Join]:
    """Stable merge by observed receipt, with terminal first on a cross-channel tie."""
    require(
        all(x.received <= y.received for x, y in zip(receipts, receipts[1:]))
        and all(
            x.delay.received <= y.delay.received for x, y in zip(groups, groups[1:])
        ),
        "per-channel disorder",
    )
    p = Pairer()
    matched = []
    i = 0
    for g in groups:
        while i < len(receipts) and receipts[i].received <= g.delay.received:
            item = p.push(receipts[i])
            if item:
                matched.append(item)
            i += 1
        item = p.push(g)
        if item:
            matched.append(item)
    for v in receipts[i:]:
        item = p.push(v)
        if item:
            matched.append(item)
    p.finish()
    return matched


def projection(
    joins: Sequence[Join],
    other: Sequence[es.Group],
    processing: dict[int, int],
    begin: int,
    end: int,
    reference: Any,
) -> dict:
    # Eligibility is frozen by the receipt-only join. Vary return time only.
    updates: dict[str, list[cp.Update]] = {
        k: []
        for k in (
            "close",
            "floor",
            "report",
            "soc",
            "pair",
            "analysis",
            "plus10",
            "plus100",
        )
    }
    nominal = []
    drift = []
    phase = []
    command = []
    for j in joins:
        r, g, a = j.group.report, j.group, j.receipt
        tt = dict(
            close=r.at + 1,
            floor=max(a.io, g.delay.at, r.at + 1),
            report=max(a.received, r.received, r.at + 1),
            soc=max(a.received, g.soc.received, r.at + 1),
            pair=j.q,
            analysis=max(processing[r.at], j.q),
            plus10=j.q + 100,
            plus100=j.q + 1000,
        )
        x = cp.Anchor(a.lower, r.at + 1, r.value) if j.valid else None
        c = g.candidate
        if c is None or not a.lower <= c.at <= min(a.io, r.at) or c.received > j.q:
            raise ValueError("command timing")
        command.append(
            cp.Update(
                j.q, cp.Anchor(c.at, r.at + 1, r.value, a.lower) if j.valid else None
            )
        )
        for name, when in tt.items():
            # All scenarios revoke a late result at the actual observable Q.
            updates[name].append(cp.Update(when if x else j.q, x))
        if x:
            band = x.band()
            # Width is twice the radius in ps. 200 ppm applies once.
            diff = band.width(j.q) - band.width(x.upper)
            if diff != cp.GROWTH * (j.q - x.upper):
                raise ArithmeticError("delivery growth")
            drift.append(diff)
            delta = j.q * 2 - x.lower - x.upper
            nominal.append(delta * cp.TICK)
            lo, hi = band.values(j.q)
            phase.append(lo - x.tsf * cp.US - cp.US // 2)
    events = updates["pair"]
    spans, summary = cp.sweep(begin, end, events)
    # Independent complete-history check on delivered points using the pinned
    # causal provider on each epoch, without settlement or offline labels.
    oracle = reference.CausalProvider(
        cp.HZ, rate_prior_ppm=200, threshold_us=100, jump_us=25
    )
    prior = 0
    verified = 0
    for i, v in enumerate(spans, 1):
        if v.epoch != prior:
            oracle.reset()
        x = v.sample
        result = oracle.ingest(
            reference.AvailableSample(i, x.tsf, x.lower, x.upper - 1, v.start)
        )
        if not result.compatible:
            raise ArithmeticError("provider conflict")
        for q in (v.start, v.stop - 1):
            value = oracle.estimate(q)
            lo, hi = v.band.values(q)
            if value.low_us * cp.US != lo or value.high_us * cp.US != hi:
                raise ArithmeticError("frozen projection mismatch")
            verified += 1
        prior = v.epoch
    lanes = {"pair": dict(**summary, **cp.coverage(spans, begin, end))}
    for k, stream in updates.items():
        if k != "pair":
            lanes[k] = cp.evaluate(begin, end, stream)
    lanes["one_second"] = cp.evaluate(begin, end, events, cp.HZ)
    lanes["command_bound"] = cp.evaluate(begin, end, command)
    # An extra is only observed as a complete group at its final receipt.
    reset = sorted(
        [*events, *(cp.Update(g.delay.received, None) for g in other)],
        key=lambda u: u.at,
    )
    lanes["reset_extra"] = cp.evaluate(begin, end, reset)
    latest = {"observed": cp.coverage(spans, begin, end, latest=True)}
    for us in (0, 10, 25, 50):
        latest[str(us)] = cp.coverage(
            spans, begin, end, latest=True, placement_ns=us * 1000
        )
    return dict(
        lanes=lanes,
        latest=latest,
        oracle_checks=verified,
        added_width_ps=es.stats(drift),
        twice_nominal_age_ps=es.stats(nominal),
        naive_minimum_lag_ps=es.stats(phase),
        prefix_width_ps=es.stats([v.band.width(v.start) for v in spans]),
        witness_width_ps=es.stats(
            [v.band.width(v.start) - 2 * cp.JUMP - cp.US for v in spans if v.witness]
        ),
        latest_width_ps=es.stats([v.sample.band().width(v.start) for v in spans]),
    )


def decompose(joins: Sequence[Join], rows: Sequence[Any], delivery: Any) -> dict:
    positions: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    ctrl: Counter[str] = Counter()
    splits: Counter[str] = Counter()
    overlap = []
    last_to_first = []
    r_gain = []
    s_gain = []
    joins_at = []
    for j, x in zip(joins, rows, strict=True):
        g = j.group
        require(
            x.report == g.report.at
            and x.logged == g.delay.at
            and x.received == g.report.received
            and x.delay == g.delay.received
            and j.valid == x.ok
            and x.start == j.receipt.lower
            and x.io == j.receipt.io
            and x.controller == j.receipt.received,
            "ledger disagreement",
        )
        bounds = delivery.joins(x)
        fields = es.partition(g, x.start, x.controller, x.processed)
        require(
            bounds["pair"] == j.q
            and sum(fields.values()) == bounds["analysis"] - x.start,
            "join mismatch",
        )
        totals.update(fields)
        ctrl.update(delivery.components(x))
        location, weights = es.flush_partition(x.report, x.received, x.flushes)
        positions[location] += 1
        splits.update(weights)
        overlap.append(max(0, g.delay.at - x.received))
        last_to_first.append(fields["after_last_log_before_first"])
        r_gain.append(j.q - max(x.controller, x.received, x.report + 1))
        s_gain.append(j.q - max(x.controller, g.soc.received, x.report + 1))
        joins_at.append(
            [
                max(x.controller, v.received, x.report + 1) <= x.processed
                for v in (g.report, g.soc, g.delay)
            ]
        )
    if (
        sum(ctrl.values()) != sum(totals.values())
        or sum(splits.values())
        != totals["logging_until_first"] + totals["after_last_log_before_first"]
    ):
        raise ArithmeticError("partition disagreement")
    return dict(
        assigned=len(joins),
        flushes=sum(len(x.flushes) for x in rows),
        controller_ticks=dict(ctrl),
        observer_ticks=dict(totals),
        flush_region_ticks=dict(splits),
        receipt_region=dict(positions),
        last_log_after_first=es.stats(overlap),
        blind_ticks=es.stats(last_to_first),
        lead_join_report=es.stats(r_gain),
        lead_join_soc=es.stats(s_gain),
        by_processing=[sum(v) for v in zip(*joins_at)],
    )
