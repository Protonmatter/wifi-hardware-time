"""Generated B14.20B chronology. All times are integer ticks in one trusted domain."""

from __future__ import annotations

from dataclasses import dataclass

from clock_observer.clock_closure import number
from clock_observer.station_handoff import require


@dataclass(frozen=True)
class Origin:
    station: int
    bank: int
    generation: int
    sequence: int
    tick: int


@dataclass(frozen=True)
class Change:
    origin: Origin
    sequence: int
    effect: int
    ready: int
    delta_ns: int


@dataclass(frozen=True)
class Frontier:
    """Source guarantees every change in (origin.tick, through] is included."""

    origin: Origin
    sequence: int
    through: int
    ready: int
    trusted: bool
    lost: int = 0


@dataclass(frozen=True)
class Guarantee:
    """Independent, binding advance limit over every prefix of (through, end]."""

    frontier: Frontier
    end: int
    ready: int
    cumulative_ns: int
    trusted: bool


@dataclass(frozen=True)
class Reading:
    origin: Origin
    action: int
    known_ns: int
    residual_ns: int
    retrospective: bool


def read(
    origin: Origin,
    changes: tuple[Change, ...],
    frontier: Frontier,
    decision: int,
    action: int,
    guarantee: Guarantee | None = None,
    *,
    retrospective: bool = False,
) -> Reading:
    """Evaluate only evidence available strictly before the decision.

    Reject an incomplete certificate, including known loss. A guarantee binds
    generation continuity and cumulative displacement at every point, including
    the final action. A last-seen sequence number has no such semantics.
    """
    require(
        type(origin) is Origin
        and all(
            number(v)
            for v in (
                origin.station,
                origin.bank,
                origin.generation,
                origin.sequence,
                origin.tick,
                decision,
                action,
            )
        )
        and origin.station > 0
        and origin.generation > 0
        and type(retrospective) is bool
        and origin.tick < min(decision, action)
        and (action < decision if retrospective else decision <= action),
        "invalid query",
    )
    require(
        type(frontier) is Frontier
        and frontier.origin is origin
        and frontier.trusted is True
        and all(
            number(v)
            for v in (
                frontier.sequence,
                frontier.through,
                frontier.ready,
                frontier.lost,
            )
        )
        and not frontier.lost
        and origin.tick <= frontier.through <= frontier.ready < decision
        and type(changes) is tuple
        and len(changes) <= 65536
        and frontier.sequence == origin.sequence + len(changes),
        "incomplete coverage",
    )
    effect = ready = origin.tick
    total = 0
    for seq, row in enumerate(changes, origin.sequence + 1):
        require(
            type(row) is Change
            and row.origin is origin
            and all(number(v) for v in (row.sequence, row.effect, row.ready))
            and row.sequence == seq
            and origin.tick < row.effect <= frontier.through
            and effect <= row.effect <= row.ready < decision
            and ready <= row.ready
            and type(row.delta_ns) is int
            and -(2**63) <= row.delta_ns < 2**63,
            "unbound, late or unordered change",
        )
        effect, ready = row.effect, row.ready
        if effect <= action:
            total += row.delta_ns
    if retrospective:
        require(frontier.through >= action and guarantee is None, "not finalized")
        return Reading(origin, action, total, 0, True)
    if guarantee is None:
        raise ValueError("missing protection through action")
    require(
        type(guarantee) is Guarantee
        and guarantee.frontier is frontier
        and guarantee.trusted is True
        and all(
            number(v) for v in (guarantee.end, guarantee.ready, guarantee.cumulative_ns)
        )
        and frontier.ready <= guarantee.ready < decision <= action <= guarantee.end,
        "unprotected use",
    )
    return Reading(origin, action, total, guarantee.cumulative_ns, False)


def contradicted(live: Reading, final: Reading) -> bool:
    """Compare the same query after independent finalization, without backdating."""
    require(
        live.origin is final.origin
        and live.action == final.action
        and not live.retrospective
        and final.retrospective,
        "comparison order",
    )
    return abs(final.known_ns - live.known_ns) > live.residual_ns
