"""Independent frame tests and conditional UDP packet lag. Generated controls only."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .clock_closure import number
from .progression import PPM, UNIT
from .station_handoff import require

Span = tuple[int, int]
REQUIRED = (
    "transmit_calibrated",
    "path_bounded",
    "plane_known",
    "fresh",
    "retry_identified",
    "matched_frame",
    "continuous_epoch",
    "loss_accounted",
    "independent",
    "physical_latch",
)
ALL = (1 << len(REQUIRED)) - 1


def interval(v: Span, *, signed: bool = False) -> bool:
    return (
        type(v) is tuple
        and len(v) == 2
        and all(type(x) is int for x in v)
        and v[0] <= v[1]
        and (signed or v[0] >= 0)
    )


def compare(lo: int, hi: int, difference: int) -> str:
    """Prediction in scaled us, one full difference bin on each side."""
    require(lo <= hi, "invalid prediction")
    a, b = (difference - 1) * UNIT, (difference + 1) * UNIT
    if b < lo or a > hi:
        return "disjoint"
    return "contained" if lo <= a and b <= hi else "partial"


@dataclass(frozen=True)
class Frame:
    # tx includes independent peer clock mapping uncertainty in host ps.
    # path includes propagation and signed reference-plane correction.
    generation: int
    source: int
    bank: int
    link: int
    sequence: int
    tsf: int
    tx: Span
    path: Span
    proof: int


def frames() -> tuple[Frame, Frame]:
    a = Frame(1, 1, 1, 1, 1, 1_000_000, (10000000, 11000000), (-200000, 200000), ALL)
    return a, replace(
        a, sequence=2, tsf=2_000_000, tx=(UNIT + 10000000, UNIT + 11000000)
    )


def challenge(a: Frame, b: Frame, r: int, j: int) -> str:
    require(number(r) and r <= 10000 and number(j), "model")
    for row, i in ((a, 1), (b, 2)):
        require(
            isinstance(row, Frame)
            and all(
                number(v)
                for v in (
                    row.generation,
                    row.source,
                    row.bank,
                    row.link,
                    row.sequence,
                    row.tsf,
                    row.proof,
                )
            )
            and (row.generation, row.source, row.bank, row.link, row.sequence)
            == (1, 1, 1, 1, i)
            and row.proof == ALL
            and interval(row.tx)
            and interval(row.path, signed=True),
            "unverified source or missing event",
        )
    lo = b.tx[0] + b.path[0] - a.tx[1] - a.path[1]
    hi = b.tx[1] + b.path[1] - a.tx[0] - a.path[0]
    require(lo > 0 and b.tsf > a.tsf, "unresolved order")
    return compare(lo * (PPM - r) - j * UNIT, hi * (PPM + r) + j * UNIT, b.tsf - a.tsf)


@dataclass(frozen=True)
class Packet:
    epoch: int
    direction: str
    raw: int
    app: Span  # QPC around pre-send / post-receive application mark
    source: str
    associated: bool
    active: bool


@dataclass(frozen=True)
class Mapping:
    # Independent externally bounded conversion for this exact event only.
    epoch: int
    raw: int
    qpc: Span
    available: int
    expires: int
    independent: bool


def packet() -> Packet:
    return Packet(1, "rx", 900, (990, 1010), "software", True, True)


def lag(p: Packet, mapping: Mapping | None = None) -> Span:
    """Local application lag only. No retry, delivery or station inference."""
    require(
        isinstance(p, Packet)
        and number(p.epoch)
        and p.epoch > 0
        and number(p.raw)
        and p.raw > 0
        and p.associated is True
        and p.active is True
        and p.direction in ("rx", "tx")
        and interval(p.app)
        and number(p.app[1]),
        "source",
    )
    if p.source == "software":
        require(mapping is None, "unexpected conversion")
        lo, hi = p.raw, p.raw
    else:
        require(
            p.source == "hardware" and isinstance(mapping, Mapping), "mapping required"
        )
        if mapping is None:
            raise ValueError("unmapped clock")
        require(
            mapping.independent is True
            and number(mapping.epoch)
            and mapping.epoch == p.epoch
            and number(mapping.raw)
            and mapping.raw == p.raw
            and interval(mapping.qpc)
            and number(mapping.qpc[1])
            and number(mapping.available)
            and number(mapping.expires)
            and mapping.available <= p.app[0]
            and max(p.app[1], mapping.qpc[1]) < mapping.expires,
            "mapping unusable",
        )
        lo, hi = mapping.qpc
    result = (
        (p.app[0] - hi, p.app[1] - lo)
        if p.direction == "rx"
        else (lo - p.app[1], hi - p.app[0])
    )
    require(result[0] >= 0, "ordering")
    return result


def controls() -> dict:
    a, b = frames()
    # Paired synthetic worlds, arranged before the consumer delay. Never
    # suppose that software and hardware modes are simultaneously active.
    queued = []
    relabeled = []
    for delay in (0, 5000, 10000, 15000, 20000):
        x = replace(packet(), app=(990 + delay, 1010 + delay))
        queued.append(x.raw)
        relabeled.append(x.app[1])
    stale = replace(packet(), raw=0)
    try:
        lag(stale)
    except ValueError:
        missing = 1
    else:
        raise ArithmeticError("zero stamp accepted")
    # A second clock can exactly match sample increments yet differ in phase.
    t = [1000000, 2000000, 3000000]
    shifted = [v + 137 for v in t]
    if [v - u for u, v in zip(t, shifted, strict=True)] != [137] * 3:
        raise ArithmeticError("clock control")
    return dict(
        frame=challenge(a, b, 0, 0),
        fault=challenge(a, replace(b, tsf=b.tsf + 300), 200, 25),
        equal_increments_offset=137,
        source_identified=False,
        qualified=False,
        delayed=dict(
            queued_difference_ticks=queued[-1] - queued[0],
            relabeled_difference_ticks=relabeled[-1] - relabeled[0],
            missing=missing,
            software_lag_ticks=list(lag(packet())),
        ),
    )
