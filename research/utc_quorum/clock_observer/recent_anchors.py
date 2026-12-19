"""Causal projection from unexpired station observations. No clock access."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from . import correction_motion as motion
from . import joint_replay as joint
from .clock_closure import number
from .current_projection import HZ, US
from .joint_fit import Envelope, Point, Policy
from .joint_replay import Window
from .ordered_transfer import Exposure
from .progression import Law, MODES
from .station_handoff import require

CAPS = (100, 250, 500)
SOURCES = ("latest", "recent", "full")
TTL = 3 * HZ


@dataclass(frozen=True)
class Piece:
    start: int
    stop: int
    active: tuple[Point, ...]
    latest: Envelope
    recent: Envelope
    full: Envelope


def fitted(rows: Sequence[Window], jump: int, mode: str) -> Law:
    require(bool(rows), "no evidence")
    fit = Law(200, jump, mode)
    for v in rows:
        require(fit.advance(v.p), "inconsistent active history")
    return fit


def pieces(
    rows: Sequence[Window], jump: int, mode: str, validation: int
) -> Iterator[Piece]:
    """End the old output at Q, even when validation makes the next one unusable."""
    motion.check(rows)
    require(
        number(validation) and number(jump) and jump in (0, 25) and mode in MODES,
        "scenario",
    )
    epoch = 0
    active: list[Window] = []
    for v in rows:
        require(v.stop <= v.p.lo + TTL, "past expiry")
        if v.epoch != epoch:
            active.clear()
            epoch = v.epoch
            prefix = Law(200, jump, mode)
        ready = v.q + validation
        if ready >= v.stop:
            continue
        require(prefix.advance(v.p), "inconsistent earlier prefix")
        active = [x for x in active if x.p.lo + TTL > ready]
        active.append(v)
        newest = fitted([v], jump, mode)
        while ready < v.stop:
            until = min(v.stop, active[0].p.lo + TTL)
            require(ready < until, "invalid timeline")
            latest = newest.bound(ready)
            full = prefix.bound(ready)
            recent = (
                latest if len(active) == 1 else fitted(active, jump, mode).bound(ready)
            )
            if not (
                latest.scale == recent.scale == full.scale
                and latest.growth == recent.growth == full.growth
                and latest.lo
                <= recent.lo
                <= full.lo
                <= full.hi
                <= recent.hi
                <= latest.hi
            ):
                raise ArithmeticError("anchor containment")
            # Equal affine slopes preserve nesting through this entire piece.
            yield Piece(ready, until, tuple(x.p for x in active), latest, recent, full)
            ready = until
            if ready < v.stop:
                active.pop(0)


class Scores:
    def __init__(self, start: int):
        self.start = start
        self.state = {m: Exposure(start) for m in CAPS}
        self.guard = dict.fromkeys(CAPS, 0)

    def add(self, m: int, start: int, ticks: int, guard: int) -> None:
        require(0 <= guard <= ticks, "publication margin")
        self.state[m].add(start, start + ticks)
        self.guard[m] += guard

    def result(self, end: int) -> dict:
        return {
            str(m): dict(**x.summary(self.start, end), guard=self.guard[m])
            for m, x in self.state.items()
        }


def last_passing(lengths: list[int], total: int, first_stop: int) -> dict:
    """For a fixed validation cost, clip each zero-delay support prefix once."""
    require(
        number(total)
        and total > 0
        and number(first_stop)
        and first_stop > 0
        and all(number(n) for n in lengths)
        and sum(lengths) <= total,
        "exposure lengths",
    )

    def credit(delay: int) -> int:
        return sum(max(0, n - delay) for n in lengths)

    lo, hi = -1, max(lengths, default=0)
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if 200 * credit(mid) >= 199 * total:
            lo = mid
        else:
            hi = mid
    return dict(
        last=lo if lo >= 0 else None,
        at=credit(lo) if lo >= 0 else None,
        next=credit(hi),
        exact=lo < first_stop,
        one_ms=credit(10000),
    )


def replay(
    rows: Sequence[Window], start: int, end: int, jump: int, mode: str, validation: int
) -> dict:
    require(
        bool(rows)
        and number(start)
        and number(end)
        and start <= rows[0].q
        and rows[-1].stop <= end,
        "session",
    )
    scores = {k: Scores(start) for k in SOURCES}
    population: Counter[str] = Counter()
    tighter = retained = 0
    cuts = 0
    lengths: dict[str, list[int]] = {"ticks": [], "guard": []}
    seen: Point | None = None
    elapsed = 0
    for part in pieces(rows, jump, mode, validation):
        n = part.stop - part.start
        if not validation:
            if seen != part.active[-1]:
                seen = part.active[-1]
                elapsed = 0
                for seq in lengths.values():
                    seq.append(0)
            for key, seq in lengths.items():
                cap = (1000 - int(key == "guard")) * US * part.recent.scale
                count = part.recent.below(cap, n)
                if count and seq[-1] != elapsed:
                    raise ArithmeticError("support re-entry")
                seq[-1] += count
            elapsed += n
        population[str(len(part.active))] += n
        cuts += 1
        tighter += n * int(part.latest != part.recent)
        retained += n * int(part.recent != part.full)
        for name in SOURCES:
            band: Envelope = getattr(part, name)
            for m in CAPS:
                cap = 2 * m * US * band.scale
                scores[name].add(
                    m,
                    part.start,
                    band.below(cap, n),
                    band.below(cap - US * band.scale, n),
                )
    allowed = sum(population.values())
    output = {k: v.result(end) for k, v in scores.items()}
    threshold = None
    if not validation:
        threshold = {}
        first_stop = min(w.stop - w.q for w in rows)
        for key, seq in lengths.items():
            if len(seq) != len(rows) or sum(seq) != output["recent"]["500"][key]:
                raise ArithmeticError("deadline denominator")
            threshold[key] = last_passing(seq, end - start, first_stop)
    if validation == 0 and jump == 25 and mode == "simultaneous":
        old = joint.coverage(rows, start, end, Policy())
        for m in CAPS:
            before = old["thresholds"][str(m)]
            current = output["full"][str(m)]
            if (before["midpoint"], before["guard"], before["longest_miss"]) != (
                current["ticks"],
                current["guard"],
                current["gap"],
            ):
                raise ArithmeticError("B14.12A comparator mismatch")
    return dict(
        mode=mode,
        jump_us=jump,
        validation_ticks=validation,
        total=end - start,
        exposed=allowed,
        unavailable=end - start - allowed,
        active_ticks=dict(population),
        pieces=cuts,
        deadline=threshold,
        tighter_ticks=tighter,
        retention_ticks=retained,
        **output,
    )


def fault() -> dict:
    # A 70 us low word. In each world the event is at tick zero and the
    # counter value is its bin center. This tests an intentionally false premise.
    fit = Law(200, 25, "host")
    require(fit.advance(Point(0, 0, 1930, 1000)), "fault setup")

    def outside(q: int) -> bool:
        env = fit.bound(q)
        return (2000 * US + US // 2 + q * motion.TICK) * env.scale > env.hi

    first = joint.first_true(HZ, lambda t: not outside(t))
    if not first or not outside(first - 1) or outside(first):
        raise ArithmeticError("fault crossing")
    return dict(excluded_truth=outside(0), outside_ticks=first)
