"""B14.7 exact reference for one isolated, offline solicited operation."""

from __future__ import annotations

from dataclasses import astuple, dataclass
from typing import Sequence


def require(condition: bool, reason: str) -> None:
    """Keep this pure reference usable without the Windows clock bindings."""
    if not condition:
        raise ValueError(reason)


BEGIN, TERMINAL, REPORT, SOC, DELAY, MARK, GATE, READ, LOSS, CANCEL, RESET = range(
    1, 12
)
PROOFS = {
    k: 1 << i
    for i, k in enumerate(
        (
            "screen",
            "schema",
            "station",
            "mapping",
            "owned",
            "continuous",
            "fresh",
            "same_event",
            "calibrated",
            "identity",
            "loss_free",
            "health",
            "durable",
            "flush",
            "source_valid",
        )
    )
}
REQUIRED = sum(PROOFS.values())
CURRENT = 15  # current identity, continuity, health and publication validity
LIMIT = 4_000_000_000_000_000
CAPACITY = 16
REASONS = (
    "control",
    "overflow",
    "orphan",
    "order",
    "identity",
    "terminal",
    "integrity",
    "incomplete",
    "unqualified",
    "late",
    "proof",
    "placement",
    "expired",
    "replaced",
    "budget",
    "loss",
    "cancel",
    "reset",
    "reversed",
)


@dataclass(frozen=True)
class Event:
    kind: int
    at: int
    epoch: int
    seq: int
    a: int = 0
    b: int = 0
    c: int = 0
    d: int = 0

    def words(self) -> tuple[int, ...]:
        fields = astuple(self)
        require(
            all(type(v) is int and -LIMIT <= v <= LIMIT for v in fields)
            and BEGIN <= self.kind <= RESET
            and min(self.at, self.epoch, self.seq) >= 0,
            "event out of domain",
        )
        return fields


@dataclass(frozen=True)
class Result:
    reason: str
    pending: bool
    center_ns: int = 0
    placement_ns: int = 0
    radius_units: int = 0  # numerator, denominator 5000 ns


def _bounds(
    start: Event, report: Event, soc: Event, delay: Event
) -> tuple[int, int] | None:
    """Add signed skew and residual error to the calibrated SoC bracket."""
    if not (start.at < soc.b <= soc.c < soc.at and delay.b <= delay.c and delay.d >= 0):
        return None
    lo = 100 * soc.b + delay.b - delay.d
    hi = 100 * soc.c + delay.c + delay.d
    if not start.at * 100 < lo <= hi < report.at * 100:
        return None
    center = (lo + hi) // 2
    return center, hi - center


def _evaluate(seen: dict[int, Event], archive: bool) -> Result:
    issue, _, report, soc, delay, _, gate, read = (
        seen[k] for k in range(BEGIN, READ + 1)
    )

    def fail(reason: str) -> Result:
        return Result(reason, False)

    if archive:
        return fail("unqualified" if gate.a & PROOFS["screen"] else "late")
    if (
        report.b != issue.a
        or report.c != issue.c
        or report.d < 0
        or report.d != soc.d
        or report.d != gate.d
        or read.c != issue.c
    ):
        return fail("identity")
    if gate.a != REQUIRED or read.b != CURRENT or read.d:
        return fail("proof")
    if gate.b != issue.b or read.a != issue.b:
        return fail("replaced")
    if read.at >= min(gate.c, issue.d):
        return fail("expired")
    bounds = _bounds(issue, report, soc, delay)
    if bounds is None or bounds[1] > 25_000:
        return fail("placement")
    center, p = bounds
    units = (25_500 + p) * 5_000 + read.at * 100 - center + p
    if units >= 100_000 * 5_000:
        return fail("budget")
    return Result("control", False, center, p, units)


def decide(events: Sequence[Event], *, archive: bool = False) -> Result:
    """A fault is permanent. Only a matching terminal can discharge pending I/O."""
    require(
        type(archive) is bool and 1 <= len(events) <= 32, "bad trace length or mode"
    )
    for e in events:
        require(type(e) is Event, "invalid event")
        e.words()
    if len(events) > CAPACITY:
        return Result("overflow", True)
    seen: dict[int, Event] = {}
    pending = False
    last = -1
    error = ""
    for e in events:
        k = e.kind
        if e.at < last:
            error = error or "reversed"
            continue
        last = e.at
        origin = seen.get(BEGIN)
        if origin is not None and (e.epoch, e.seq) != (origin.epoch, origin.seq):
            error = error or "identity"
            continue
        if origin is not None and k == TERMINAL and e.a in (1, 2):
            pending = False
        if error:
            continue
        if origin is None:
            if k != BEGIN:
                error = "orphan"
            elif min(e.epoch, e.seq, e.a, e.b, e.c) <= 0 or e.d <= e.at:
                error = "identity"
            else:
                pending = True
                seen[k] = e
            continue
        if k in (LOSS, CANCEL, RESET):
            error = {LOSS: "loss", CANCEL: "cancel", RESET: "reset"}[k]
        elif k in seen or READ in seen:
            error = "order"
        elif k == TERMINAL and (e.a, e.b, e.c, e.d) != (1, 1, 1, 1):
            error = "terminal"
        elif (
            (k == MARK and (TERMINAL not in seen or any((e.a, e.b, e.c, e.d))))
            or (k == SOC and REPORT not in seen)
            or (k == DELAY and SOC not in seen)
        ):
            error = "order"
        elif k in (REPORT, SOC) and e.a < 0:
            error = "integrity"
        elif k == DELAY and (seen[REPORT].a - seen[SOC].a) & 0xFFFFFFFF != e.a:
            error = "integrity"
        elif (k == GATE and len(seen) != 6) or (k == READ and GATE not in seen):
            error = "incomplete"
        else:
            seen[k] = e
    if error or READ not in seen:
        return Result(error or "incomplete", pending)
    return _evaluate(seen, archive)
