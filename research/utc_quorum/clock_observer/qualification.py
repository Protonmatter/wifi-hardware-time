"""B13.3 interval comparisons. Offline projections never authorize application time."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil

from . import application as app, witness
from .model import NS, Observation
from .reference import Sample
from .consumer_report import stats

PPT = 10**12
HORIZONS = (1, 5, 10, 30, 60)
RELATIVE_PPT = (2_000_000, 5_000_000, 10_000_000, 20_000_000, 50_000_000, 54_594_800)
Interval = tuple[int, int]


def classify(interval: Interval, tolerance: int) -> str:
    a, b = interval
    app.require(
        a <= b and type(tolerance) is int and tolerance >= 0, "invalid tolerance"
    )
    if -tolerance <= a and b <= tolerance:
        return "covered"
    if a > tolerance or b < -tolerance:
        return "violated"
    return "unresolved"


def displacement_band(
    first: Interval, last: Interval, duration: int, motion: int
) -> Interval:
    app.require(
        first[0] <= first[1] and last[0] <= last[1] and duration > 0,
        "invalid holdout interval",
    )
    return last[0] - first[1] - duration - motion, last[1] - first[
        0
    ] - duration - motion


def resolution(radius: int, rate_ppt: int) -> int:
    """Minimum duration for the continuous allowance to absorb two endpoint radii."""
    app.require(
        app.number(radius) and app.number(rate_ppt) and rate_ppt > 0, "bad sensitivity"
    )
    return ceil(F(2 * radius * PPT, rate_ppt))


@dataclass(frozen=True)
class Event:
    wall: Observation
    reply: app.Reply
    status: str
    station: dict | None
    forecast: int | None = None

    @property
    def q(self) -> int:
        return self.reply.event


def labels(events: list[Event | None], samples: list[Sample]) -> list[int]:
    """Reset on every gap. No limit on the QPC-to-reference rate under test."""
    marks = []
    for i, (e, r) in enumerate(zip(events, samples, strict=True)):
        if e is None or r.reason != "ok" or e.wall.power == "unknown":
            marks.append(0)
            continue
        prev = events[i - 1] if i else None
        contiguous = False
        if prev and marks[-1] and samples[i - 1].segment == r.segment:
            awake = e.wall.unbiased - prev.wall.unbiased
            contiguous = (
                prev.wall.power == e.wall.power
                and 0 < e.q - prev.q <= NS
                and awake >= 0
                and abs(e.q - prev.q - awake) <= 100_000_000
            )
        marks.append(marks[-1] if contiguous else i + 1)
    return marks


def paired_phase(events: list[Event | None], samples: list[Sample]) -> dict:
    errors: dict[str, list[dict]] = {"windows": [], "application": [], "adjustment": []}
    verdicts: Counter[str] = Counter()
    coverage: Counter[str] = Counter()
    for e, r in zip(events, samples, strict=True):
        if e is None or r.reason != "ok":
            verdicts["unavailable"] += 1
            continue
        a, b = r.interval
        wall = witness.envelope(e.wall.best[2], a - 100, b + 100)
        errors["windows"].append(wall)
        if e.forecast is not None:
            errors["adjustment"].append(witness.envelope(e.forecast, a, b))
        if e.status != "ok":
            verdicts["abstained"] += 1
            continue
        v = e.reply.value
        if v is None:
            raise ArithmeticError("release without prediction")
        stamp = witness.envelope(v.utc, a, b)
        errors["application"].append(stamp)
        coverage[classify((stamp["signed_low"], stamp["signed_high"]), v.guard)] += 1
        # Each value may pertain to a different instant inside the enclosure.
        if stamp["absolute_high"] < wall["absolute_low"]:
            verdicts["application"] += 1
        elif wall["absolute_high"] < stamp["absolute_low"]:
            verdicts["windows"] += 1
        else:
            verdicts["unresolved"] += 1
    return dict(
        outcomes=dict(verdicts),
        application_band=dict(coverage),
        errors_ns={k: witness.describe(v) for k, v in errors.items()},
    )


def horizon(
    events: list[Event | None], samples: list[Sample], marks: list[int], seconds: int
) -> dict:
    """Use the immutable starting rate, even if the application later refreshed."""
    lag = 4 * seconds
    planned = max(0, len(events) - lag)
    nominal: Counter[str] = Counter()
    counters: dict[int, Counter[str]] = {p: Counter() for p in RELATIVE_PPT}
    fit_upper = []
    nominal_upper = []
    starts = []
    elapsed = []
    station_limits = []
    for i in range(planned):
        j = i + lag
        if not marks[i] or marks[i] != marks[j]:
            nominal["gap"] += 1
            continue
        a, b = events[i], events[j]
        if a is None or b is None:
            raise ArithmeticError("unmarked gap")
        start, end = samples[i].interval, samples[j].interval
        d = b.q - a.q
        elapsed.append(d)
        band = displacement_band(start, end, d, 0)
        nominal[classify(band, app.growth(d))] += 1
        nominal_upper.append(max(map(abs, band)))
        if (
            a.station
            and b.station
            and a.station["epoch"] == b.station["epoch"]
            and b.station["sequence"] - a.station["sequence"] == lag
            and all(item and item.station for item in events[i : j + 1])
        ):
            tsf = (b.station["tsf_us"] - a.station["tsf_us"]) * 1000
            station_limits.append(
                max(abs(end[0] - start[1] - tsf), abs(end[1] - start[0] - tsf)) + 1000
            )
        if a.status != "ok":
            continue
        pub = a.reply.publication
        v = a.reply.value
        if not pub or v is None or pub.snapshot.rate is None:
            raise ArithmeticError("missing starting fit")
        s = pub.snapshot
        starts.append(v.guard)
        # Difference of rounded projections. No intermediate publication can enter.
        change = app.project(s, b.q).offset - v.offset
        residual = displacement_band(start, end, d, change)
        fit_upper.append(max(map(abs, residual)))
        for rate, tally in counters.items():
            tolerance = ceil(F(rate * d, PPT))
            tally[classify(residual, tolerance)] += 1
            proposed = v.guard + tolerance
            if proposed <= app.CAP:
                tally["within_cap"] += 1
                projected = v.utc + d + change
                outcome = classify((projected - end[1], projected - end[0]), proposed)
                tally["phase_" + outcome] += 1
    return dict(
        seconds=seconds,
        planned=planned,
        nominal_counts=dict(nominal),
        elapsed_ns=stats(elapsed),
        nominal_upper_ns=stats(nominal_upper),
        station_change_upper_ns=stats(station_limits),
        station_exclusions=planned - len(station_limits),
        no_released_start=len(elapsed) - len(fit_upper),
        starting_guard_ns=stats(starts),
        fit_upper_ns=stats(fit_upper),
        hypotheses=[dict(rate_ppt=r, counts=dict(c)) for r, c in counters.items()],
    )


def assess(events: list[Event | None], samples: list[Sample]) -> dict:
    mark = labels(events, samples)
    usable = [r for r in samples if r.reason == "ok"]
    # Optional longer recordings can evaluate the post-plan 2 ppm design.
    # Keep the five original horizons and their sufficiency rule unchanged.
    lengths = HORIZONS + ((120,) if len(events) > 480 else ())
    return dict(
        planned=len(events),
        references=len(usable),
        disposition=dict(Counter(r.reason for r in samples)),
        segments=len(set(mark) - {0}),
        radius_ns=stats([r.radius for r in usable]),
        aperture_ns=stats([r.aperture for r in usable]),
        hardware_growth_ns=stats([r.growth for r in usable]),
        phase=paired_phase(events, samples),
        horizons=[horizon(events, samples, mark, h) for h in lengths],
        resolution_at_100us=[
            dict(rate_ppt=r, minimum_span_ns=resolution(100_000, r))
            for r in RELATIVE_PPT
        ],
    )
