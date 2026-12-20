"""B14.20B conditional station evidence. All inputs are synthetic or offline."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction as F
from itertools import groupby, pairwise

from . import correction_motion as motion, event_evidence18 as evidence
from .clock_closure import number
from .current_projection import HZ, TICK, US
from .joint_replay import Window
from .physical19 import Edge, PERIOD, PS
from .station_handoff import require

MS = PS // 1000
CAP = 200
K = 800


@dataclass(frozen=True)
class Latch:
    """One generated shared-counter observation. Signed skew is latch minus event, ps."""

    event: Edge
    word_edge: Edge
    records: tuple[Edge, ...]
    lower: int = 100 * US
    upper: int = 300 * US
    mapped: int = 202 * US
    skew_low: int = -2 * US
    skew_high: int = 6 * US
    quantization: int = US
    bias: int = US
    mapping: int = 3 * US
    drift_ppm: int = 1
    age_limit: int = PS
    reference_ready: int = 350 * US
    mapping_ready: int = 400 * US
    word_ready: int = 500 * US
    decision: int = 550 * US
    action: int = 600 * US
    valid_from: int = 0
    expiry: int = 700 * US
    source: str = "independent_mapping"


def placement(x: Latch) -> tuple[F, F]:
    """Invert signed skew, intersect with the host and enforce the design bound."""
    require(
        isinstance(x, Latch) and type(x.records) is tuple and len(x.records) == 1,
        "ambiguous latch",
    )
    for e in (x.event, x.word_edge, *x.records):
        require(
            isinstance(e, Edge)
            and e.direction == "tx"
            and all(
                number(n) and n > 0
                for n in (
                    e.challenge,
                    e.frame,
                    e.attempt,
                    e.link,
                    e.bank,
                    e.epoch,
                    e.sequence,
                )
            ),
            "edge shape",
        )
    require(
        x.event == x.word_edge == x.records[0] and x.source == "independent_mapping",
        "unbound latch",
    )
    require(
        all(
            number(n)
            for n in (
                x.lower,
                x.upper,
                x.mapped,
                x.quantization,
                x.bias,
                x.mapping,
                x.drift_ppm,
                x.age_limit,
                x.reference_ready,
                x.mapping_ready,
                x.word_ready,
                x.decision,
                x.action,
                x.valid_from,
                x.expiry,
            )
        )
        and all(type(n) is int for n in (x.skew_low, x.skew_high))
        and -PS <= x.skew_low <= x.skew_high <= PS,
        "latch bounds",
    )
    error = x.quantization + x.bias + x.mapping + F(x.age_limit * x.drift_ppm, US)
    a, b = x.mapped - error, x.mapped + error
    lo = max(F(x.lower), a - x.skew_high)
    hi = min(F(x.upper), b - x.skew_low)
    require(
        x.valid_from <= a <= b <= x.reference_ready
        and x.valid_from <= lo <= hi <= x.upper <= x.word_ready
        and max(x.word_ready, x.reference_ready, x.mapping_ready)
        < x.decision
        <= x.action
        < x.expiry,
        "latch chronology",
    )
    require(hi - lo <= 20 * US, "placement exceeds ten microseconds")
    return lo, hi


def latch_control() -> dict:
    e = Edge(1, 2, 1, 3, 4, 5, 6)
    x = Latch(e, e, (e,))
    lo, hi = placement(x)
    for bad in [
        replace(x, bias=x.bias + 1),
        replace(x, records=()),
        replace(x, source="same_clock"),
        replace(x, expiry=x.action),
        replace(x, mapping_ready=x.decision),
        replace(x, records=(e, replace(e, attempt=2))),
    ]:
        try:
            placement(bad)
        except ValueError:
            continue
        raise ArithmeticError("bad latch accepted")
    return dict(lower_ps=str(lo), upper_ps=str(hi), negative_controls=6)


def trajectory(duration: int, residual: int, initial: int) -> tuple[tuple[int, F], ...]:
    """Alternating endpoints. Return (elapsed ps, rate ppm) at every linear knot."""
    require(
        number(duration)
        and duration >= PS // 2
        and type(residual) is int
        and type(initial) is int
        and abs(initial) <= CAP,
        "invalid alternating interval",
    )
    # Equal magnitudes and opposite endpoints make both extremal areas symmetric.
    limit = F(CAP * duration, PS) - F(CAP**2 + initial**2, K)
    target = F(residual, US)
    require(abs(target) <= limit, "alternating profile infeasible")
    alpha = (target + limit) / (2 * limit) if limit else F(1, 2)
    rise = (CAP - initial) * PS // K
    fall = (CAP + initial) * PS // K
    knots = sorted({0, rise, fall, duration - rise, duration - fall, duration})

    def value(t: int) -> F:
        up = min(F(CAP), initial + F(K * t, PS), -initial + F(K * (duration - t), PS))
        down = max(
            F(-CAP), initial - F(K * t, PS), -initial - F(K * (duration - t), PS)
        )
        return down + alpha * (up - down)

    path = tuple((t, value(t)) for t in knots)
    area = F(0)
    for (t, v), (u, w) in pairwise(path):
        if max(abs(v), abs(w)) > CAP or abs(w - v) * PS > K * (u - t):
            raise ArithmeticError("slope or cap")
        area += (v + w) * (u - t) / (2 * PS)
    if path[0] != (0, initial) or path[-1] != (duration, -initial) or area != target:
        raise ArithmeticError("trajectory integral or endpoints")
    return path


def histories(rows: Sequence[Window]) -> dict:
    motion.check(rows)
    margins: list[tuple[F, int]] = []
    widths: list[int] = []
    failed = 0
    index = 0
    for _, block in groupby(rows, key=lambda w: w.epoch):
        group = list(block)
        times, width = evidence._history(group)
        widths.append(width)
        index += 1
        rates = (71, -71)
        for (x, y), (a, b) in zip(pairwise(group), pairwise(times), strict=True):
            index += 1
            duration = b - a
            residual = (y.p.tsf - x.p.tsf) * US - duration
            margin = F(CAP * duration, PS) - F(abs(residual), US)
            margins.append((margin, index))
            # Carry the actual terminal rate across each event, resetting only at epochs.
            left, right = (trajectory(duration, residual, r) for r in rates)
            rates = (int(left[-1][1]), int(right[-1][1]))
            if rates not in ((71, -71), (-71, 71)):
                raise ArithmeticError("rate continuity")
            if margin < F(CAP**2 + 72**2, K):
                failed += 1
            else:
                for r in (-72, 72):
                    trajectory(duration, residual, r)
    require(bool(margins), "no within-epoch gaps")
    floor, endpoint = min(margins)
    return dict(
        accepted=index,
        epochs=len(widths),
        gaps=len(margins),
        minimum_translation_ps=min(widths),
        limiting_end_ordinal=endpoint,
        min_cap_slack_us=str(floor),
        margin71_us=str(floor - F(CAP**2 + 71**2, K)),
        margin72_us=str(floor - F(CAP**2 + 72**2, K)),
        failures72=failed,
        separation_ppm=142,
    )


@dataclass(frozen=True)
class Gate:
    """Estimated change and nominal duration in ps. Alignment covers true center or end."""

    duration: int
    centered: bool
    change: int
    quantization: int
    elapsed_error: int = 0
    calibration: int = 0
    correction: int = 0
    alignment: int = 0
    readout: int = 0


def meter(g: Gate) -> dict:
    require(
        isinstance(g, Gate)
        and type(g.centered) is bool
        and all(
            number(x)
            for x in (
                g.duration,
                g.change,
                g.elapsed_error,
                g.quantization,
                g.calibration,
                g.correction,
                g.alignment,
                g.readout,
            )
        )
        and g.duration > g.elapsed_error,
        "gate bounds",
    )
    lo, hi = g.duration - g.elapsed_error, g.duration + g.elapsed_error
    err = g.quantization + g.calibration + g.correction
    require(g.change >= err, "unresolved change")
    mean = F(g.change * US, g.duration) - US
    low = F((g.change - err) * US, hi) - US
    high = F((g.change + err) * US, lo) - US
    require(low <= CAP and high >= -CAP, "inconsistent meter")
    slew = F(K * hi, (4 if g.centered else 2) * PS) + F(K * g.alignment, PS)
    radius = max(mean - low, high - mean) + slew
    ready = F(hi, 2) if g.centered else F(0)
    return dict(
        center_ppm=str(mean),
        error_ppm=str(radius),
        passes=radius <= 10,
        ready_after_ps=str(ready + g.alignment + g.readout),
    )


def phase(known: int, covered: int, action: int, unseen: int | None) -> int:
    """All times and phase bounds in ps. The optional bound is cumulative to action."""
    require(
        all(number(n) for n in (known, covered, action))
        and (unseen is None or number(unseen)),
        "phase evidence",
    )
    if covered >= action:
        return known
    # A short lag does not shrink the existing 25 us step allowance.
    return known + (25 * US if unseen is None else unseen)


def crossing(p: int, j: int, e: int) -> int:
    """First failing 100 ns center age. P and J in ps, e in ppm."""
    require(
        all(number(x) for x in (p, j, e)) and max(p, j) <= 25 * US and e <= 25,
        "design domain",
    )
    # In this domain the symmetric pair has saturated before the crossing.
    # Concavity in rate center and zero slope there make it worst for any center.
    root = (99 - F(p + j, US) + F((CAP - e) ** 2, 2 * K)) * HZ / CAP
    tick = -(-root.numerator // root.denominator)
    if (tick - 1) * TICK - p < (CAP - e) * PS // K:
        raise ArithmeticError("unsaturated crossing")
    return tick


def service(
    p: int = 10 * US,
    j: int = 5 * US,
    e: int = 10,
    delivery: int = 230000,
    fit: int = 0,
    action: int = 0,
    retry: int = 0,
    mode: str = "regular",
) -> dict:
    """Two source periods, scored by lookup tick. Q invalidates before fit."""
    require(
        all(number(n) for n in (delivery, fit, action, retry))
        and mode in ("regular", "miss", "revoke")
        and (mode == "regular" or retry == 0)
        and delivery + fit + action + retry < PERIOD,
        "schedule",
    )
    cut = crossing(p, j, e)
    require(delivery * TICK >= p, "before bracket closes")
    end = delivery + 2 * PERIOD
    q1 = delivery + PERIOD + retry
    spans = [(0, delivery, end if mode == "miss" else q1)]
    if mode == "regular":
        spans.append((PERIOD, q1, end))
    last = delivery
    count = gap = 0
    for center, q, next_q in spans:
        start = q + fit
        stop = min(next_q, center + cut) - action
        if start < stop:
            count += stop - start
            gap = max(gap, start - last)
            last = stop
    return dict(
        placement_ps=p,
        phase_ps=j,
        rate_ppm=e,
        delivery_ticks=delivery,
        fit_ticks=fit,
        action_ticks=action,
        retry_ticks=retry,
        mode=mode,
        first_failure_tick=cut,
        guarded=count,
        ticks=2 * PERIOD,
        longest_gap_ticks=max(gap, end - last),
        target=200 * count >= 199 * 2 * PERIOD,
        uninterrupted=count == 2 * PERIOD,
    )


def controls() -> dict:
    a = Gate(MS * 25 // 2, False, MS * 25 // 2, 62500)
    b = Gate(MS * 25, True, MS * 25, 125000)
    gates = {
        name: meter(g)
        for name, g in (
            ("trailing", a),
            ("centered", b),
            ("elapsed", replace(a, elapsed_error=1)),
            ("correction", replace(b, correction=US)),
            ("bin", replace(a, quantization=US)),
            ("alignment", replace(b, alignment=US)),
            ("calibration", replace(a, calibration=1)),
        )
    }
    residual = phase(2 * US, 99, 100, 3 * US)
    hidden = phase(0, 99, 100, None)
    cases = {
        name: service(j=j) for name, j in (("bounded", residual), ("hidden", hidden))
    }
    cases.update(
        wider=service(p=15 * US),
        rate20=service(e=20),
        rate21=service(e=21),
        delivery_limit=service(delivery=353125),
        late=service(delivery=353126),
        fit=service(fit=25000),
        fit_late=service(fit=25001),
        action=service(action=25000),
        combined=service(fit=12500, action=12500),
        retry=service(retry=150000),
        miss=service(mode="miss"),
        revoke=service(mode="revoke"),
        centered_parallel=service(delivery=max(230000, 125000)),
        centered_serial=service(delivery=230000 + 125000),
    )
    # A one-second illustrative interval between the two alternating limits.
    residual = 143650000
    for r in (-71, 71):
        trajectory(PS, residual, r)
    try:
        trajectory(PS, residual, 72)
    except ValueError:
        pass
    else:
        raise ArithmeticError("alternating negative control")
    return dict(
        latch=latch_control(),
        gates=gates,
        service=cases,
        synthetic_gap=dict(
            duration_ps=PS, residual_ps=residual, passes71=True, passes72=False
        ),
    )
