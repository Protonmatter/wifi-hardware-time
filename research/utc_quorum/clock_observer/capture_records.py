"""B14.6A literal diagnostic records and a synthetic claim checklist."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from typing import Sequence

from .application import number, require
from .capture import encode
from .capture_identity import FAST, SLOW, PPM
from .witness import identifier

FIELDS = {
    "command": {"vdev", "action"},
    "report": {"vdev", "tsf_low", "tsf_high", "tsf_raw"},
    "soc_timer": {"g_tsf_raw", "soc_timer_raw"},
    "delay": {"vdev", "tsf_delay_raw"},
}
MASK = (1 << 32) - 1


@dataclass(frozen=True)
class Command:
    at: int
    vdev: int


@dataclass(frozen=True)
class Group:
    at: int
    received: int
    soc_log: int
    end: int
    delivered: int
    vdev: int
    tsf: int
    soc: int
    global_tsf: int


def parse(
    raw: Sequence[dict], live: Sequence[dict]
) -> tuple[list[Command], list[Group]]:
    """Require the two archived views to agree, preserving order on tied ticks."""
    require(bool(raw) and len(raw) == len(live), "diagnostic count")
    previous = arrival = -1
    for a, b in zip(raw, live, strict=True):
        kind = a["kind"]
        require(
            kind in FIELDS
            and set(a) == FIELDS[kind] | {"kind", "raw_timestamp"}
            and all(number(x) for k, x in a.items() if k != "kind"),
            "unexpected diagnostic",
        )
        stamp, received = a["raw_timestamp"], b["received_qpc"]
        require(
            number(received)
            and previous <= stamp <= received
            and arrival <= received
            and encode(dict(a, received_qpc=received)) == encode(b),
            "different diagnostic copies",
        )
        previous, arrival = stamp, received
    commands = []
    groups: list[Group] = []
    i = 0
    while i < len(raw):
        report = raw[i]
        at = report["raw_timestamp"]
        if report["kind"] == "command":
            require(report["action"] == 4, "unexpected action")
            commands.append(Command(at, report["vdev"]))
            i += 1
            continue
        require(
            [v["kind"] for v in raw[i : i + 3]] == ["report", "soc_timer", "delay"]
            and (not groups or groups[-1].at < at),
            "incomplete or ambiguous report",
        )
        soc, delay = raw[i + 1 : i + 3]
        lo, hi = report["tsf_low"], report["tsf_high"]
        t, s = report["tsf_raw"], soc["soc_timer_raw"]
        require(
            max(lo, hi) <= MASK
            and (hi << 32) + lo == t
            and report["vdev"] == delay["vdev"]
            and (t - s) & MASK == delay["tsf_delay_raw"],
            "invalid word join or delay residue",
        )
        groups.append(
            Group(
                at,
                live[i]["received_qpc"],
                soc["raw_timestamp"],
                delay["raw_timestamp"],
                live[i + 2]["received_qpc"],
                report["vdev"],
                t,
                s,
                soc["g_tsf_raw"],
            )
        )
        i += 3
    require(bool(groups), "no reports")
    return commands, groups


def relation(a: Group, b: Group) -> str:
    ds, dt = b.soc - a.soc, b.tsf - a.tsf
    if ds <= 1 or dt <= 0:
        return "invalid"
    if (dt + 26) * 10**12 < (ds - 1) * SLOW * (PPM - 200):
        return "low"
    if (dt - 26) * 10**12 > (ds + 1) * FAST * (PPM + 200):
        return "high"
    return "compatible"


def contexts(groups: Sequence[Group], scheduled: set[int]) -> dict:
    "Compare each extra to assigned neighbors. Never assign the extra."
    assigned = [v for v in groups if v.at in scheduled]
    times = [v.at for v in assigned]
    counts = dict(
        unbracketed=0,
        high_then_low=0,
        low_then_high=0,
        compatible=0,
        other=0,
        scheduled_neighbors_inconsistent=0,
    )
    for v in groups:
        if v.at in scheduled:
            continue
        i = bisect_left(times, v.at)
        if i == 0 or i == len(times):
            counts["unbracketed"] += 1
            continue
        a, b = assigned[i - 1], assigned[i]
        counts["scheduled_neighbors_inconsistent"] += int(
            relation(a, b) != "compatible"
        )
        state = relation(a, v), relation(v, b)
        key = {
            ("high", "low"): "high_then_low",
            ("low", "high"): "low_then_high",
            ("compatible", "compatible"): "compatible",
        }.get(state, "other")
        counts[key] += 1
    return counts


def neighbors(groups: Sequence[Group], scheduled: set[int]) -> dict:
    """Counter-only diagnostic. Unassigned reports have no request lower bound."""
    cross = bad = negative = positive = 0
    for a, b in zip(groups, groups[1:]):
        if a.at in scheduled and b.at in scheduled:
            continue
        cross += 1
        outcome = relation(a, b)
        bad += int(outcome == "invalid")
        negative += int(outcome == "low")
        positive += int(outcome == "high")
    return dict(
        adjacent_edges=cross,
        non_increasing_or_too_short=bad,
        too_little_tsf=negative,
        too_much_tsf=positive,
        unresolved_or_compatible=cross - bad - negative - positive,
    )


@dataclass(frozen=True)
class Claim:
    """Hypothetical inputs for checking requirements, never hardware credentials."""

    profile: str
    identity: str
    timer: int
    valid: bool
    schema: bool
    kind: str
    mapping: bool
    owned: bool
    continuous: bool
    new_capture: bool
    token: int | None
    echo: int | None
    exclusive: bool
    frame: str | None
    tsf: tuple[int, int]
    soc: tuple[int, int]
    request: int | None
    ready: int
    same_event: bool
    calibrated: bool


def missing(v: Claim) -> list[str]:
    """A complete declaration is still conditional on independent evidence."""
    bad = [
        key
        for key in (
            "valid",
            "schema",
            "mapping",
            "owned",
            "continuous",
            "new_capture",
            "same_event",
            "calibrated",
        )
        if getattr(v, key) is not True
    ]
    if not identifier(v.identity) or not number(v.timer):
        bad.append("counter_or_epoch")
    if v.kind != "station-counter":
        bad.append("event_class")
    if v.profile == "solicited":
        matched = number(v.token) and number(v.echo) and v.token == v.echo
        absent = v.token is None and v.echo is None
        if (
            not number(v.request)
            or v.frame is not None
            or type(v.exclusive) is not bool
            or not (matched or (absent and v.exclusive))
        ):
            bad.append("request")
    elif v.profile == "autonomous":
        if (
            not identifier(v.frame)
            or v.request is not None
            or v.token is not None
            or v.echo is not None
            or v.exclusive is not False
        ):
            bad.append("autonomous")
    else:
        bad.append("profile")
    for name in ("tsf", "soc"):
        bracket = getattr(v, name)
        if not (
            type(bracket) is tuple
            and len(bracket) == 2
            and all(number(q) for q in bracket)
            and number(v.ready)
            and bracket[0] <= bracket[1] < v.ready
            and (v.request is None or (number(v.request) and v.request < bracket[0]))
        ):
            bad.append(name + "_bracket")
    return bad


def skew_range(claim: Claim) -> tuple[int, int]:
    """Conservative T−S range in ticks for declared, calibrated brackets."""
    require(not missing(claim), "incomplete declaration")
    return claim.tsf[0] - claim.soc[1], claim.tsf[1] - claim.soc[0]
