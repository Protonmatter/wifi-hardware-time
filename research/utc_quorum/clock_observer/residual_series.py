"""Transform historical clock series into matched, causally fitted comparisons."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from fractions import Fraction
from math import ceil
from typing import Callable, Sequence

from . import residual as r
from .application import CAP, number, require
from .capture import encode, sha
from .model import NS, SCALE, Observation
from .stability import Trace, band, describe
from .station import STALE_S, Tsf


@dataclass(frozen=True)
class Target:
    signal: r.Span
    raw: r.Span | None = None


@dataclass(frozen=True)
class Reading:
    first: int
    arrived: int
    segment: int
    adjustment: int = 0
    worker: bool | None = None


@dataclass(frozen=True)
class Release:
    event: int
    status: str
    guard: int | None
    expiry: int | None


@dataclass(frozen=True)
class Series:
    count: int
    stride: int
    step: int
    readings: dict[int, Reading]
    span: Callable[[int, int], Target]
    wall: bool
    releases: dict[int, Release] | None = None

    def supports(self, i: int, j: int) -> bool:
        # Segments have distinct increasing identities, including after gaps.
        first = i - int(self.wall)
        return (
            i < j
            and first in self.readings
            and j in self.readings
            and self.readings[first].segment != 0
            and self.readings[first].segment == self.readings[j].segment
        )


def windows(
    rows: Sequence[Observation],
    labels: Sequence[object],
    stride: int,
    count: int,
    step: int,
    *,
    arrivals: Sequence[int] | None = None,
    workers: Sequence[bool] | None = None,
    releases: dict[int, Release] | None = None,
) -> Series:
    require(
        all(number(x) and x > 0 for x in (count, stride, step))
        and all(a.slot < b.slot for a, b in zip(rows, rows[1:]))
        and (arrivals is None or len(arrivals) == len(rows))
        and (workers is None or len(workers) == len(rows)),
        "invalid local schedule",
    )
    line = Trace(rows, labels)
    idx = {v.slot: i for i, v in enumerate(rows)}
    readings = {}
    latest = 0
    for i, v in enumerate(rows):
        delivery = arrivals[i] if arrivals is not None else v.available
        require(
            number(delivery) and delivery >= v.available and v.slot < count,
            "status arrival",
        )
        latest = max(latest, delivery)
        readings[v.slot] = Reading(
            v.reads[0][0],
            latest,
            line.segment[i],
            round((line.rates[i] - 1) * r.PPT),
            workers[i] if workers is not None else None,
        )

    def span(start: int, end: int) -> Target:
        i, j = idx[start], idx[end]
        require(line.supports(i, j), "missing prior or crossed local segment")
        a, b = rows[i], rows[j]
        d = (b.q2 - a.q2) * (SCALE // 2)
        raw = (b.best[2] - a.best[2]) * SCALE - d
        residual = raw - (line.total[j] - line.total[i])
        # Rebuild the B13.2 perturbation allowance before adding the fitted
        # slope. Window.upper_ns already includes an absolute point error.
        place = a.half_fs + b.half_fs + 200 * SCALE
        variation = Fraction(line.variation[j] - line.variation[i], r.PPT)
        pad = (
            200 * SCALE
            + line.rates[i - 1] * place
            + variation * (place + 100 * SCALE)
            + (j - i)
        )
        return Target(
            r.Span(d, residual, ceil(pad), place),
            r.Span(d, raw, 200 * SCALE + place, place),
        )

    return Series(count, stride, step, readings, span, True, releases)


def station(samples: Sequence[Tsf], hz: int, requests: int) -> Series:
    require(
        type(hz) is int
        and hz == 10**7
        and number(requests)
        and requests > 0
        and bool(samples),
        "station schedule",
    )
    by_slot: dict[int, Tsf] = {}
    readings = {}
    last = latest = segment = prior_upper = 0
    for v in samples:
        require(
            all(
                number(x)
                for x in (
                    v.sequence,
                    v.tsf_us,
                    v.lower_qpc,
                    v.upper_qpc,
                    v.available_qpc,
                )
            )
            and last < v.sequence <= requests
            and prior_upper < v.lower_qpc <= v.upper_qpc < v.available_qpc,
            "station clock or sequence",
        )
        k = v.sequence - 1
        if (
            not last
            or v.sequence != last + 1
            or v.lower_qpc - by_slot[k - 1].lower_qpc > STALE_S * hz
        ):
            segment = v.sequence
        elif v.tsf_us <= by_slot[k - 1].tsf_us:
            raise ValueError("station counter reversed")
        latest = max(latest, v.available_qpc)
        by_slot[k] = v
        readings[k] = Reading(v.lower_qpc * 100, latest * 100, segment)
        last, prior_upper = v.sequence, v.upper_qpc

    def span(start: int, end: int) -> Target:
        require(
            start < end and readings[start].segment == readings[end].segment,
            "station gap",
        )
        a, b = by_slot[start], by_slot[end]
        limits = band(a, b, hz)
        # Exactly 100 ns/tick on this pinned cohort. The shortest and
        # longest durations include one counter tick of placement.
        d = (limits.shortest + limits.longest) * 50 * SCALE
        p = (limits.longest - limits.shortest) * 50 * SCALE
        return Target(
            r.Span(d, (b.tsf_us - a.tsf_us) * 1000 * SCALE - d, p + 1000 * SCALE, p)
        )

    return Series(requests, 1, 1, readings, span, False)


@dataclass(frozen=True)
class Decision:
    fit: r.Forecast
    adjustment: int
    raw_rate: int | None
    lead: int


def prepare(s: Series, counts: Counter[str] | None = None) -> dict[int, Decision]:
    """Fit before looking up any held-out value. The cut supplies time only."""
    choices = {}
    if counts is None:
        counts = Counter()
    frozen = None
    segment = 0
    for slot in range(0, s.count, s.step):
        end = slot - 1
        start = end - 30 * s.stride
        current = s.readings.get(slot)
        if current is None:
            counts["missing_cut"] += 1
            continue
        if not s.supports(start, end):
            counts["history_unavailable"] += 1
            continue
        prev = s.readings[end]
        if prev.segment != segment:
            frozen = None
        segment = prev.segment
        lead = current.first - prev.arrived
        if lead <= 0 or current.first - prev.first > (NS if s.wall else STALE_S * NS):
            counts["late" if lead <= 0 else "stale"] += 1
            continue
        width = 5 * s.stride
        blocks = [s.span(k, k + width).signal for k in range(start, end, width)]
        full = s.span(start, end)
        fit = r.learn(s.span(start, end - width).signal, full.signal, blocks, frozen)
        frozen = fit.frozen
        raw = full.raw.rate().center if full.raw is not None else None
        choices[slot] = Decision(fit, prev.adjustment, raw, lead)
        counts["ready"] += 1
    return choices


def application_budget(
    s: Series,
    start: int,
    end: int,
    allowance: int,
    counts: Counter[str],
) -> None:
    """A diagnostic on a generated release. This function never serves time."""
    if s.releases is None:
        return
    a, b = s.releases[start], s.releases[end]
    counts["end_" + b.status] += 1
    if a.status != "ok":
        counts["withheld_" + a.status] += 1
        return
    if (
        a.guard is None
        or a.expiry is None
        or not a.event < a.expiry
        or b.event <= a.event
    ):
        raise ValueError("invalid release")
    counts["released"] += 1
    counts["original_expired_at_end"] += int(b.event >= a.expiry)
    counts["endpoint_withheld"] += int(b.status != "ok")
    for name, rate in (("floor", r.FLOOR), ("empirical", allowance)):
        counts[name + "_within_cap"] += int(
            r.aged(a.guard, b.event - a.event, rate) <= CAP
        )


def horizon(s: Series, choices: dict[int, Decision], h: int) -> dict:
    open_loop, assisted = r.Comparison(), r.Comparison()
    counts: Counter[str] = Counter()
    budget: Counter[str] = Counter()
    movement: Counter[str] = Counter()
    open_check: Counter[str] = Counter()
    apps: Counter[str] = Counter()
    elapsed = []
    selections = 0
    strata = {
        k: {"open": r.Comparison(), "assisted": r.Comparison()}
        for k in ("worker", "other")
    }
    for i in range(0, s.count, s.step):
        j = i + s.stride * h
        if j >= s.count:
            counts["no_scheduled_end"] += 1
            continue
        if i not in choices:
            counts["no_ready_fit"] += 1
            continue
        if not s.supports(i, j):
            counts["missing_or_crossed"] += 1
            continue
        counts["scored"] += 1
        decision = choices[i]
        fit = decision.fit
        target = s.span(i, j)
        y = target.signal
        rates = fit.rates()
        if target.raw is not None:
            if decision.raw_rate is None:
                raise ArithmeticError("missing trailing rate")
            open_rates = dict(
                **fit.rates(decision.adjustment), raw_rolling=decision.raw_rate
            )
            open_loop.add(target.raw, open_rates)
            assisted.add(y, rates)
            # Additional negative control. Reusing an assisted rate allowance
            # with no incoming telemetry may leave the Windows forecast exposed.
            open_check[
                target.raw.score(open_rates["adaptive"], fit.allowance).state
            ] += 1
            worker = s.readings[i].worker
            if worker is not None:
                group = strata["worker" if worker else "other"]
                group["open"].add(target.raw, open_rates)
                group["assisted"].add(y, rates)
        else:
            open_loop.add(y, rates)
        selections += int(fit.switched)
        elapsed.append(round(Fraction(y.duration, SCALE)))
        empirical = y.score(fit.adaptive, fit.allowance)
        movement[empirical.state] += 1
        for name, rate in (("floor", r.FLOOR), ("empirical", fit.allowance)):
            spends = r.up(y.duration * rate, r.UNIT)
            if r.START + spends <= CAP:
                budget[name + "_within_cap"] += 1
                if (
                    empirical if name == "empirical" else y.score(fit.adaptive)
                ).state == "covered":
                    budget[name + "_both"] += 1
        application_budget(s, i, j, fit.allowance, apps)
    return dict(
        lag=h,
        planned=sum(counts.values()),
        disposition=dict(counts),
        elapsed_ns=describe(elapsed),
        fast_choices=selections,
        open=open_loop.summary(),
        assisted=assisted.summary() if s.wall else None,
        empirical_target="assisted" if s.wall else "station",
        empirical_movement=dict(movement),
        empirical_open_control=dict(open_check) if s.wall else None,
        illustrative_budget=dict(budget),
        synthetic_releases=dict(apps) if s.releases is not None else None,
        by_worker={
            k: {lane: comparison.summary() for lane, comparison in v.items()}
            for k, v in strata.items()
        }
        if any(v.worker is not None for v in s.readings.values())
        else None,
    )


def run(s: Series) -> dict:
    cuts: Counter[str] = Counter()
    choices = prepare(s, cuts)
    fits = [x.fit for x in choices.values()]
    return dict(
        unit="seconds" if s.wall else "request positions",
        slots=s.count,
        observations=len(s.readings),
        segments=len({x.segment for x in s.readings.values() if x.segment}),
        cuts=dict(cuts),
        forecasts=len(choices),
        prepared_sha256=sha(encode([[i, asdict(v)] for i, v in choices.items()])),
        lead_ns=describe([v.lead for v in choices.values()]),
        rolling_ppt=describe([v.rolling for v in fits]),
        short_correction_ppt=describe([v.adaptive - v.rolling for v in fits]),
        allowance_ppt=describe([v.allowance for v in fits]),
        fast_choices=sum(v.switched for v in fits),
        illustrative_last_valid_ns=describe(
            [r.deadline(r.START, v.allowance) - 1 for v in fits]
        ),
        illustrative_first_invalid_ns=describe(
            [r.deadline(r.START, v.allowance) for v in fits]
        ),
        horizons=[horizon(s, choices, h) for h in r.HORIZONS],
    )
