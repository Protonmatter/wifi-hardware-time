"""Conditional event placement only. No hardware binding or timestamp publication."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from . import short_protocol as sp
from .clock_closure import number
from .correction_motion import A, B, HZ, TICK
from .station_handoff import require

Span = tuple[int, int]
US = 1_000_000
MODES = ("same", "first", "last", "either", "one_way", "signed")


def _interval(v: Span) -> bool:
    return (
        type(v) is tuple
        and len(v) == 2
        and all(type(x) is int for x in v)
        and 0 <= v[0] <= v[1]
    )


def coordinates(s: int, d: int, kind: str) -> Span:
    """Continuous timer coordinate at the T latch, including its enclosing bin."""
    require(number(s) and number(d) and kind in MODES[:4], "unknown count endpoint")
    lo = s - d if kind in ("last", "either") else s
    hi = s + d if kind in ("first", "either") else s
    require(number(lo) and number(hi), "counter wrap")
    return lo, hi + 1


def travel(x: Span, y: Span) -> Span:
    require(
        _interval(x) and _interval(y) and x[1] <= y[0] and y[1] <= 2**64,
        "counter order",
    )
    return (y[0] - x[1]) * A, (y[1] - x[0]) * B


def duration(n: int, d: int, kind: str, from_s: bool = False) -> Span:
    """Elapsed time given a count difference. No shared bins for free time skew."""
    require(
        number(n) and n > 0 and number(d) and kind in MODES and type(from_s) is bool,
        "elapsed inputs",
    )
    if kind in ("signed", "one_way"):
        extent = (d + 1) * B
        lower = 0 if from_s and kind == "one_way" else extent
        upper = extent if from_s or kind == "one_way" else 2 * extent
        lo = (n - 1) * A - (2 * extent if kind == "signed" and not from_s else lower)
        require(lo >= 0, "unordered reads")
        return lo, (n + 1) * B + upper
    # Relative coordinates, with a common translation to avoid negative values.
    return travel(
        coordinates(d, d, "same" if from_s else kind), coordinates(d + n, d, kind)
    )


def project(tie: Span, elapsed: Span, host: Span) -> Span:
    require(
        _interval(tie) and _interval(elapsed) and _interval(host),
        "invalid time interval",
    )
    lo = max(host[0], tie[0] + elapsed[0])
    hi = min(host[1], tie[1] + elapsed[1])
    require(lo <= hi, "reference conflicts with host")
    return lo, hi


def accurate(phase: Span, estimate: int | None = None) -> bool:
    """Exact midpoint or an explicitly supplied integer-ps placement."""
    require(
        _interval(phase) and (estimate is None or type(estimate) is int), "placement"
    )
    if estimate is None:
        return phase[1] - phase[0] < 50 * US
    return max(estimate - phase[0], phase[1] - estimate) < 25 * US


def opposed(send: int, receive: int, a: int, b: int, target: Span) -> Span:
    """Two causal inequalities at different counts, projected to a later latch."""
    require(
        _interval((send, receive))
        and number(a)
        and number(b)
        and a < b
        and _interval(target)
        and b + 1 <= target[0]
        and target[1] <= 2**64,
        "edge order",
    )
    require(receive - send >= (b - a - 1) * A, "impossible edge travel")
    return send + (target[0] - a - 1) * A, receive + (target[1] - b) * B


@dataclass(frozen=True)
class Domain:
    producer: int
    mac: int
    clock: int
    conversion: int
    report_class: int

    def __post_init__(self) -> None:
        require(all(number(x) and x > 0 for x in vars(self).values()), "clock binding")


# The following identifiers and proof assertions belong to a generated roster only.
EXPECTED = Domain(1, 1, 1, 1, 1)


@dataclass(frozen=True)
class Record:
    domain: Domain
    word: sp.Triple
    original: int
    commit: int


def fixtures() -> list[Record]:
    return [
        Record(EXPECTED, w, 700 + i, w.hi + 1)
        for i, w in enumerate(sp.generated(5, 180000, 3))
    ]


def admit(
    records: Sequence[Record], expected: Domain, expected_count: int | None = None
) -> list[Span]:
    """Validate a generated prefix or a complete roster. Never infer a proof from fit."""
    require(
        expected == EXPECTED
        and bool(records)
        and (
            expected_count is None
            or (number(expected_count) and expected_count == len(records))
        ),
        "fixture roster",
    )
    result = []
    # At every prior S1+1 the clock has reached L. At S2 it cannot
    # exceed H. Retain both restrictions for every later host window.
    floor = ceiling = 0
    prev = None
    for i, r in enumerate(records):
        require(
            isinstance(r, Record)
            and r.domain == expected
            and number(r.original)
            and r.original == 700 + i,
            "original event",
        )
        w = r.word
        require(
            sp.valid(w, sp.SCOPE, i)
            and number(r.commit)
            and w.hi <= r.commit <= w.received <= w.verified < w.lo + 3 * HZ,
            "unsupported or stale",
        )
        coord = (w.s1, w.s2 + 1)
        if prev is not None:
            require(
                prev.verified < w.received
                and prev.hi < w.lo
                and prev.s2 < w.s1
                and prev.tsf < w.tsf,
                "out of order or cached",
            )
            require(
                floor + A * w.s2 <= w.hi * TICK
                and ceiling + B * (w.s1 + 1) >= w.lo * TICK,
                "counter history conflicts with host",
            )
        low = w.lo * TICK - A * (w.s1 + 1)
        high = w.hi * TICK - B * w.s2
        floor = low if prev is None else max(floor, low)
        ceiling = high if prev is None else min(ceiling, high)
        result.append(coord)
        prev = w
    return result


@dataclass(frozen=True)
class Edge:
    domain: Domain
    scope: sp.Scope
    event: int
    stamp: int  # QPC ticks, outward host emission / receipt
    counter: int
    received: int
    verified: int
    plane: bool
    owner: bool
    independent: bool
    bounded: bool
    fresh: bool


def reference_fixture() -> tuple[Edge, Edge, Record]:
    record = fixtures()[1]
    w = record.word
    a = Edge(
        EXPECTED,
        sp.SCOPE,
        801,
        w.lo - 1100,
        w.s1 - 100,
        w.lo - 100,
        w.lo - 50,
        True,
        True,
        True,
        True,
        True,
    )
    b = replace(
        a,
        event=802,
        stamp=w.lo - 600,
        counter=w.s1 - 70,
        received=w.received,
        verified=w.verified,
    )
    return a, b, record


def paired(a: Edge, b: Edge, target: Record, expected: Domain, now: int) -> Span:
    """Two different, externally identified packet events. Times returned in ps."""
    require(
        expected == EXPECTED
        and number(now)
        and isinstance(target, Record)
        and target.domain == expected,
        "expected target",
    )
    for edge, key in ((a, 801), (b, 802)):
        require(
            isinstance(edge, Edge)
            and edge.domain == expected
            and edge.scope == sp.SCOPE
            and all(
                number(x)
                for x in (
                    edge.event,
                    edge.stamp,
                    edge.counter,
                    edge.received,
                    edge.verified,
                )
            )
            and edge.event == key
            and edge.stamp <= edge.received <= edge.verified <= now
            and all(
                v is True
                for v in (
                    edge.plane,
                    edge.owner,
                    edge.independent,
                    edge.bounded,
                    edge.fresh,
                )
            ),
            "edge evidence",
        )
    w = target.word
    require(
        sp.valid(w, sp.SCOPE, 1)
        and number(target.original)
        and target.original == 701
        and number(target.commit)
        and w.hi <= target.commit <= w.received
        and w.verified <= now < min(w.lo + 3 * HZ, a.stamp + 5 * HZ),
        "target unavailable",
    )
    require(
        a.stamp <= b.stamp and (w.s2 + 1 - a.counter) * B <= 5 * HZ * TICK,
        "reference expiry",
    )
    band = opposed(
        a.stamp * TICK, b.stamp * TICK, a.counter, b.counter, (w.s1, w.s2 + 1)
    )

    # Host receipt of the first edge supplies an additional upper bound.
    # Require room for both physical S reads, even if X alone would fit.
    def upper(z: int) -> int:
        return min(
            a.received * TICK + B * (z - a.counter),
            b.stamp * TICK + B * (z - b.counter),
        )

    require(
        a.stamp * TICK + A * (w.s2 - a.counter - 1) <= w.hi * TICK
        and w.lo * TICK <= upper(w.s1 + 1),
        "target endpoints outside host bracket",
    )
    return project((band[0], upper(w.s2 + 1)), (0, 0), (w.lo * TICK, w.hi * TICK))


def controls() -> dict:
    good = fixtures()
    accepted = admit(good, EXPECTED, 5)
    a, b, t = reference_fixture()
    band = paired(a, b, t, EXPECTED, b.verified)
    # Counter phase can move by 140 us without changing either observed edge.
    # Use aligned integer counter coordinates to exhibit both admissible paths.
    h = 1_000_038
    span = 200 * US + 100 * h
    phase = opposed(0, span, 100, 200, (300, 300))
    paths = [delay * US + 200 * h for delay in (30, 170)]
    if not all(
        phase[0] <= x <= phase[1] and span - (x - 100 * h) == other * US
        for x, other in zip(paths, (170, 30), strict=True)
    ):
        raise ArithmeticError("common bias witness")
    rejected = []
    for label, damaged in {
        "cache": replace(good[1], original=good[0].original),
        "conversion": replace(good[1], domain=replace(EXPECTED, conversion=2)),
        "era": replace(
            good[1], word=replace(good[1].word, scope=replace(sp.SCOPE, generation=2))
        ),
        "aperture": replace(
            good[1], word=replace(good[1].word, s2=good[1].word.s1 + 4)
        ),
        "order": good[2],
    }.items():
        try:
            admit([good[0], damaged], EXPECTED, 2)
        except ValueError:
            rejected.append(label)
        else:
            raise ArithmeticError("invalid evidence admitted")
    return dict(
        accepted=len(accepted),
        rejected=rejected,
        common_shift_ps=paths[1] - paths[0],
        width_ps=phase[1] - phase[0],
        paired_width_ps=band[1] - band[0],
        qualified=False,
        acquisition_authorized=False,
        publication_authorized=False,
    )
