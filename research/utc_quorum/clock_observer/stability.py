"""Relative clock diagnostics. No sampler, clock-setting or UTC vote dependencies."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil

from .model import Observation, NS, SCALE
from .station import Tsf

PPT = 10**12
HORIZONS_MS = (250, 1000, 5000, 10000, 30000, 60000, 120000, 240000)
LAGS = (1, 5, 10, 30, 60, 120, 300)


def describe(values: Sequence[int]) -> dict:
    """Nearest ranks of magnitudes. Twice the signed median keeps the odd half."""
    n = len(values)
    v = sorted(values)
    absolute = sorted(map(abs, values))
    return dict(
        n=n,
        median2=v[n // 2] + v[(n - 1) // 2] if n else None,
        abs_p95=absolute[(95 * n - 1) // 100] if n else None,
        abs_max=absolute[-1] if n else None,
    )


@dataclass(frozen=True)
class Window:
    elapsed_ns: int
    observed_ppt: int
    updated_ppt: int
    residual_ppt: int
    frozen_ns: int
    residual_ns: int
    upper_ns: int
    frozen_upper_ns: int
    changes: int


class Trace:
    """Constant-time window queries on a segmented adjustment integral.

    Prefix i ends at the midpoint of observation i. The rate for a new
    sample takes effect only after its adjustment query returns. Zero or
    None labels are unsupported. A changed label always begins a new span.
    """

    def __init__(self, rows: Sequence[Observation], labels: Sequence[object]):
        if not rows or len(rows) != len(labels):
            raise ValueError("local series or labels missing")
        self.rows = tuple(rows)
        self.segment: list[int] = []
        self.rates: list[F] = []
        self.total = [0] * len(rows)
        self.variation = [0] * len(rows)
        self.changes = [0] * len(rows)
        for i, r in enumerate(rows):
            r.validate()
            valid = bool(
                labels[i]
                and not r.error
                and not r.disabled
                and r.nominal
                and r.adjusted
                and r.power != "unknown"
            )
            self.rates.append(r.ratio if valid else F(1))
            if not valid:
                self.segment.append(0)
                continue
            if i == 0:
                self.segment.append(1)
                continue
            a = rows[i - 1]
            continuous = (
                self.segment[-1]
                and labels[i] == labels[i - 1]
                and r.slot == a.slot + 1
                and a.available < r.reads[0][0]
                and a.power == r.power
                and r.best[2] > a.best[2]
            )
            self.segment.append(self.segment[-1] if continuous else i + 1)
            if not continuous or i < 2 or self.segment[i - 2] != self.segment[i]:
                continue
            prior, current = self.rates[i - 2], self.rates[i - 1]
            # q2 is twice the bracket midpoint. No rate observed at i
            # contributes to the prediction through i.
            step = (
                (prior - 1) * (2 * a.available - a.q2)
                + (current - 1) * (r.q2 - 2 * a.available)
            ) * (SCALE // 2)
            self.total[i] = self.total[i - 1] + round(step)
            self.variation[i] = self.variation[i - 1] + ceil(abs(current - prior) * PPT)
            self.changes[i] = self.changes[i - 1] + int(current != prior)

    def supports(self, i: int, j: int) -> bool:
        return (
            0 < i < j < len(self.rows)
            and self.segment[i - 1] != 0
            and self.segment[i - 1] == self.segment[j]
        )

    def measure(self, i: int, j: int) -> Window:
        if not self.supports(i, j):
            raise ValueError("missing prior or crossed segment")
        a, b = self.rows[i], self.rows[j]
        elapsed = (b.q2 - a.q2) * (SCALE // 2)
        observed = (b.best[2] - a.best[2]) * SCALE - elapsed
        updated = self.total[j] - self.total[i]
        residual = observed - updated
        prior = self.rates[i - 1]
        frozen = observed - (prior - 1) * elapsed
        # Bound the maximum ratio by its initial value plus total variation.
        # Each shared return contributes the adjacent rate difference once.
        variation = F(self.variation[j] - self.variation[i], PPT)
        placement = a.half_fs + b.half_fs + 200 * SCALE
        common = 200 * SCALE + prior * placement
        pad = common + variation * (placement + 100 * SCALE) + (j - i)
        return Window(
            round(F(elapsed, SCALE)),
            round(F(observed * PPT, elapsed)),
            round(F(updated * PPT, elapsed)),
            round(F(residual * PPT, elapsed)),
            round(frozen / SCALE),
            round(F(residual, SCALE)),
            ceil((abs(residual) + pad) / SCALE),
            ceil((abs(frozen) + common) / SCALE),
            self.changes[j] - self.changes[i],
        )


def windows_summary(windows: Sequence[Window]) -> dict:
    return dict(
        n=len(windows),
        **{
            k: describe([getattr(w, k) for w in windows])
            for k in Window.__annotations__
        },
    )


def local_scale(
    line: Trace,
    period: int,
    count: int,
    horizon_ms: int,
    worker: Sequence[bool] | None = None,
) -> dict:
    if period <= 0 or NS % period or horizon_ms <= 0 or horizon_ms * 10**6 % period:
        raise ValueError("unsupported window grid")
    index = {r.slot: i for i, r in enumerate(line.rows)}
    if len(index) != len(line.rows):
        raise ValueError("duplicate slot")
    stride = NS // period
    lag = horizon_ms * 10**6 // period
    starts = range(0, count - lag, stride)
    if worker is not None and len(worker) != len(line.rows):
        raise ValueError("worker coverage length")
    loads: dict[bool, list[Window]] = {False: [], True: []}
    windows = []
    missing = boundary = 0
    differences = []
    for slot in starts:
        i = index.get(slot)
        j = index.get(slot + lag)
        if i is None or j is None or slot - 1 not in index:
            missing += 1
            continue
        if not line.supports(i, j):
            boundary += 1
            continue
        w = line.measure(i, j)
        windows.append(w)
        if worker is not None:
            loads[worker[i]].append(w)
        k = index.get(slot + 2 * lag)
        if k is not None and line.supports(j, k):
            differences.append(line.measure(j, k).observed_ppt - w.observed_ppt)
    return dict(
        horizon_ms=horizon_ms,
        planned=len(starts),
        missing_or_no_prior=missing,
        crossed_or_invalid=boundary,
        adjacent_change_ppt=describe(differences),
        **(
            {
                "worker_on": windows_summary(loads[True]),
                "worker_off": windows_summary(loads[False]),
            }
            if worker is not None
            else {}
        ),
        **windows_summary(windows),
    )


@dataclass(frozen=True)
class Band:
    low: F
    center: F
    high: F
    duration: F
    shortest: int
    longest: int


def band(a: Tsf, b: Tsf, hz: int) -> Band:
    """Physical units are station seconds per QPC second, before subtracting one."""
    lo = b.lower_qpc - a.upper_qpc - 1
    hi = b.upper_qpc + 1 - a.lower_qpc
    us = b.tsf_us - a.tsf_us
    if (
        type(hz) is not int
        or hz <= 0
        or lo <= 0
        or hi < lo
        or us <= 1
        or a.upper_qpc < a.lower_qpc
        or b.upper_qpc < b.lower_qpc
    ):
        raise ValueError("invalid TSF duration")
    return Band(
        F((us - 1) * hz, hi * 10**6),
        F(2 * us * hz, (lo + hi) * 10**6),
        F((us + 1) * hz, lo * 10**6),
        F((lo + hi) * NS, 2 * hz),
        lo,
        hi,
    )


def station_scale(samples: Sequence[Tsf], hz: int, requests: int, lag: int) -> dict:
    if (
        not samples
        or type(lag) is not int
        or lag < 1
        or type(requests) is not int
        or requests < 1
    ):
        raise ValueError("bad station scale")
    by_id = {}
    run = last = latest = 0
    for v in samples:
        if (
            not last < v.sequence <= requests
            or not 0 <= v.lower_qpc <= v.upper_qpc < v.available_qpc
            or any(
                type(n) is not int
                for n in (
                    v.sequence,
                    v.tsf_us,
                    v.lower_qpc,
                    v.upper_qpc,
                    v.available_qpc,
                )
            )
        ):
            raise ValueError("bad station sequence")
        run = run + 1 if v.sequence == last + 1 else 1
        latest = max(latest, v.available_qpc)
        by_id[v.sequence] = (v, run, latest)
        last = v.sequence
    rates = []
    elapsed = []
    widths = []
    floors = []
    changes = []
    lead = []
    errors = []
    sensitivity = []
    late = 0
    for b, span, _ in by_id.values():
        if span <= lag:
            continue
        a, _, arrival = by_id[b.sequence - lag]
        r = band(a, b, hz)
        rates.append(round((r.center - 1) * PPT))
        elapsed.append(round(r.duration))
        widths.append(ceil((r.high - r.low) * PPT))
        floors.append(max(0, int((r.low - 1) * PPT), int((1 - r.high) * PPT)))
        if span <= 2 * lag:
            continue
        prev = band(by_id[b.sequence - 2 * lag][0], a, hz)
        changes.append(round((r.center - prev.center) * PPT))
        if arrival >= b.lower_qpc:
            late += 1
            continue
        lead.append((b.lower_qpc - arrival) * NS // hz)
        dt = (b.tsf_us - a.tsf_us) * 1000
        errors.append(round(dt - prev.center * r.duration))
        # Condition on the point forecast actually selected from earlier data.
        low = dt - 1000 - prev.center * r.longest * NS / hz
        high = dt + 1000 - prev.center * r.shortest * NS / hz
        sensitivity.append(ceil(max(abs(low), abs(high))))
    planned = max(0, requests - lag)
    triples = max(0, requests - 2 * lag)
    return dict(
        lag=lag,
        planned=planned,
        scored=len(rates),
        gaps=planned - len(rates),
        elapsed_ns=describe(elapsed),
        rate_ppt=describe(rates),
        width_ppt=describe(widths),
        minimum_absolute_ppt=describe(floors),
        adjacent_change_ppt=describe(changes),
        forecast_opportunities=triples,
        forecast_gaps=triples - len(changes),
        late=late,
        forecasts=len(errors),
        lead_ns=describe(lead),
        forecast_ns=describe(errors),
        upper_ns=describe(sensitivity),
    )
