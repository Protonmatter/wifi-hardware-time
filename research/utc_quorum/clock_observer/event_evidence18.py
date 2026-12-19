"""B14.18B. Offline counterexamples and independent single-event certificates."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import groupby, pairwise, product
from math import ceil

from . import correction_motion as motion
from . import slew_limits as slew
from .clock_closure import number
from .current_projection import HZ, TICK, US
from .joint_replay import Window
from .station_handoff import require

PS = 10**12
K, CAP = 800, 200
TARGET = 200 * US  # diameter, ps
DELIVERY = 23 * HZ // 1000


def separates(distance: F, error: F) -> bool:
    """All outcomes distinguish two fixed scalar predictions with closed errors."""
    require(
        all(type(x) in (int, F) and x >= 0 for x in (distance, error)),
        "nonnegative exact distance and error required",
    )
    return 2 * error < distance


def _separation_control(distance: F) -> dict:
    """Half a unit of the supplied scale either side of the exact error boundary."""
    limit = distance / 2
    require(limit >= F(1, 2), "illustration scale")
    outcomes = [separates(distance, limit + d) for d in (F(-1, 2), F(0), F(1, 2))]
    if outcomes != [True, False, False]:
        raise ArithmeticError("pair threshold")
    return dict(exclusive_bound=str(limit), below_equal_above=outcomes)


def phase_radius(elapsed_ps: int, endpoint_ps: int, phase_ps: int, bin_ps: int) -> F:
    """PPM uncertainty of a backward mean as an endpoint-rate measurement."""
    require(
        all(number(x) for x in (elapsed_ps, endpoint_ps, phase_ps, bin_ps))
        and elapsed_ps > 0,
        "finite difference",
    )
    return F((2 * endpoint_ps + phase_ps + bin_ps) * US, elapsed_ps) + F(
        K * elapsed_ps, 2 * PS
    )


def _reference(rate: F, age_ps: int) -> F:
    """Independent time travelled in ps at the upper extreme, including nominal."""
    t = F(age_ps, PS)
    rise = min(t, (CAP - rate) / K)
    excess = (2 * rate + K * rise) * rise / 2 + CAP * (t - rise)
    return age_ps + excess * US


@dataclass(frozen=True)
class Band:
    """Calibrated event, relative to the start of its TSF bin. All times in ps."""

    early: int
    late: int
    low_ppm: int
    high_ppm: int
    jump_us: int
    inset_ps: int = 0

    def __post_init__(self) -> None:
        require(
            type(self.early) is int
            and type(self.late) is int
            and 0 <= self.early <= self.late
            and type(self.low_ppm) is int
            and type(self.high_ppm) is int
            and -CAP <= self.low_ppm <= self.high_ppm <= CAP
            and number(self.jump_us)
            and self.jump_us in (0, 25)
            and number(self.inset_ps)
            and self.inset_ps * 2 <= US,
            "event interval",
        )

    def endpoints(self, query: int) -> tuple[F, F]:
        require(type(query) is int and query >= self.late, "query before event")
        a, b = query - self.early, query - self.late
        pad = self.jump_us * US - self.inset_ps
        den = slew.scale(K)
        lo = b - pad - F(slew.area(-self.low_ppm * US, K, b), den)
        hi = a + US + pad + F(slew.area(self.high_ppm * US, K, a), den)
        # Integrate the actual upper and reflected lower trajectories separately.
        ref_lo = 2 * b - _reference(F(-self.low_ppm), b) - pad
        ref_hi = _reference(F(self.high_ppm), a) + US + pad
        if lo != ref_lo or hi != ref_hi or lo > hi:
            raise ArithmeticError("event endpoints disagree")
        return lo, hi

    def width(self, query: int) -> F:
        lo, hi = self.endpoints(query)
        return hi - lo

    def supported(self, start: int, count: int, guard: bool = False) -> int:
        """Number of consecutive strict ticks. Upper speed never falls below lower."""
        require(
            type(start) is int
            and start >= self.late
            and number(count)
            and count > 0
            and type(guard) is bool,
            "query range",
        )
        cap = TARGET - US if guard else TARGET

        def width(i: int) -> F:
            return self.width(start + i * TICK)

        n = slew.prefix(width, cap, count)
        if (n and width(n - 1) >= cap) or (n < count and width(n) < cap):
            raise ArithmeticError("strict crossing")
        return n


def _budget(p: int, r: int, j: int) -> dict:
    """Age is measured from the center. A query cannot precede the latest event."""
    h = p * US
    event = Band(0, 2 * h, -r, r, j)
    row: dict = dict(placement_us=p, rate_ppm=r, jump_us=j, delivery_ms=23)
    for prefix, guard in (("", False), ("guarded_", True)):
        n = event.supported(2 * h, HZ, guard)
        if n == HZ:
            raise ArithmeticError("age search too short")
        last = h // TICK + n - 1 if n else -1
        spacing = last - DELIVERY if last >= DELIVERY else -1
        row[prefix + "last_age_ticks"] = last
        row[prefix + "spacing_ticks"] = spacing
        row[prefix + "one_miss_ticks"] = spacing // 2
    return row


def controls() -> dict:
    budgets = [
        _budget(*case)
        for case in product(
            (0, 5, 25, 50, 75, 100), (0, 10, 11, 25, 36, 40, 50, 200), (0, 25)
        )
    ]
    # A nonzero rate center changes the width even with the same half-error.
    nominal = Band(0, 50 * US, -10, 10, 0)
    biased = Band(0, 50 * US, 10, 30, 0)
    q = 23 * PS // 1000 + 25 * US
    if biased.width(q) - nominal.width(q) != 1000:
        raise ArithmeticError("asymmetric placement")
    return dict(
        budgets=budgets,
        k_ppm_s=K,
        cap_ppm=CAP,
        tick_ps=TICK,
        asymmetric_extra_ps=1000,
        separates_identical_rates=separates(F(0), F(0)),
        rate_tests_ppm=[_separation_control(F(2 * r)) for r in (50, 36, 11)],
        phase=[
            dict(
                elapsed_ps=d,
                endpoint_ps=p,
                phase_ps=j,
                bin_ps=b,
                radius_ppm=str(phase_radius(d, p, j, b)),
            )
            for d, p, j, b in (
                (6_364_600_000, 8000, 0, 0),
                (6_364_600_000, 8200, 0, 0),
                (50_000_000_000, 0, 0, US),
                (50_000_000_000, 0, 25 * US, US),
            )
        ],
        qualified=False,
    )


def _interval(elapsed: int, increment: int, terminal: F | None = None) -> tuple[F, F]:
    """Check both slopes and the entire integrated increment in exact units."""
    require(elapsed > 0 and increment > 0, "interval order")
    mean = F(increment * PS, elapsed) - US
    alpha, peak, _ = motion.pulse(mean, elapsed)
    if terminal is None:
        knots = [(F(0), F(0)), (alpha, peak)]
        if alpha < F(1, 2):
            knots.append((1 - alpha, peak))
        knots.append((F(1), F(0)))
    else:
        require(alpha == F(1, 2), "triangle required")
        knots = [(F(0), F(0)), (alpha, peak - terminal / 2), (F(1), terminal)]
    duration = F(elapsed, PS)
    total = F(0)
    change = F(0)
    for (t0, v0), (t1, v1) in pairwise(knots):
        dt = (t1 - t0) * duration
        change = max(change, abs(v1 - v0) / dt)
        total += dt * (2 * US + v0 + v1) / 2
    maximum = max(abs(v) for _, v in knots)
    if total != increment:
        raise ArithmeticError("TSF integral mismatch")
    require(maximum <= CAP and change <= K, "rate or slew infeasible")
    return maximum, change


def _position(w: Window, t: int) -> None:
    require(
        w.p.lo * TICK <= t <= w.p.hi * TICK and t < w.q * TICK,
        "event outside bracket or nonpositive age",
    )


def _segment(
    x: Window, y: Window, duration: int, terminal: F | None = None
) -> tuple[F, F]:
    ds = y.p.soc - x.p.soc
    require(1_000_037 * ds <= duration <= 1_000_039 * ds, "SoC increment")
    return _interval(duration, y.p.tsf - x.p.tsf, terminal)


def _history(rows: Sequence[Window]) -> tuple[list[int], int]:
    """A constant offset inside every bin leaves each measured increment unchanged."""
    times, width = motion.translation(rows)
    require(width > 1, "no interior placement pair")
    for i, w in enumerate(rows):
        _position(w, times[i])
        _position(w, times[i] + width - 1)
        if i:
            _segment(rows[i - 1], w, times[i] - times[i - 1])
    return times, width - 1


def _exception(
    rows: Sequence[Window], times: Sequence[int], index: int, shift: int
) -> dict:
    """At the narrow bracket only, prove that both single-event extremes are attained."""
    w = rows[index]
    left, h, q = w.p.lo * TICK, w.p.hi * TICK, w.q * TICK
    require(times[index] == left and left + shift + 1 == h, "non-extremal placement")
    for i in range(index + 1):
        _position(rows[i], times[i] + shift + 1)
    # The 1 ps larger translation of the whole prefix preserves every duration.
    a, b = F(q - left, PS), F(q - h, PS)
    require(50 + K * a <= CAP, "critical rate calculation requires unsaturated ramps")
    critical = (F(TARGET - US - (h - left), US) - K * (a * a + b * b) / 2) / (a + b)
    require(0 <= critical <= 50, "critical terminal rate outside study")
    dt = left - times[index - 1]
    count = w.stop - w.q
    for rate in (critical, -critical):
        _segment(rows[index - 1], w, dt, rate)
    exact = (
        _reference(critical, q - left) + _reference(critical, q - h) - 2 * (q - h) + US
    )
    if exact != TARGET:
        raise ArithmeticError("critical equality")
    scores = []
    for r in (0, 5, 6, 11, 36, 50):
        for sign in (1, -1):
            _segment(rows[index - 1], w, dt, F(sign * r))
        exact_band = Band(left, h, -r, r, 0)
        interior = Band(left, h - 1, -r, r, 0, 1)
        n = exact_band.supported(q, count)
        guarded = exact_band.supported(q, count, True)
        scores.append(
            dict(
                rate_ppm=r,
                strict_ticks=n,
                guarded_ticks=guarded,
                interior_ticks=interior.supported(q, count),
                gap_at_q_us=str(exact_band.width(q) / US),
                last_pass_us=str(exact_band.width(q + (n - 1) * TICK) / US)
                if n
                else None,
                first_fail_us=str(exact_band.width(q + n * TICK) / US)
                if n < count
                else None,
            )
        )
    return dict(
        early_age_ps=q - left,
        late_age_ps=q - h,
        eligible=count,
        placement_test_ps=_separation_control(F(shift)),
        critical_ppm=str(critical),
        critical_endpoint_ps=str(critical**2 * US / (4 * K)),
        optimal_baseline_ps=str(critical * PS / K),
        rates=scores,
    )


def session(rows: Sequence[Window]) -> dict:
    """Replay archived construction hypotheses. Refuse unmet premises on other inputs."""
    motion.check(rows)
    names = ("original_50", "ramp_36", "interior_11", "nominal")
    minima: dict[str, F] = {}
    excluded = dict.fromkeys(names, 0)
    exceptional = []
    eligible = sum(w.stop - w.q for w in rows)
    epochs = modified = moved = 0
    peak = slope = F(0)
    least_shift: int | None = None
    moved_min: F | None = None

    def record(name: str, gap: F, ticks: int) -> None:
        minima[name] = min(minima.get(name, gap), gap)
        excluded[name] += ticks

    for _, group in groupby(rows, key=lambda w: w.epoch):
        epochs += 1
        block = list(group)
        bands = motion.reachable(block, 0)
        if not bands:
            raise ValueError("empty placement history")
        cut = next(
            (i for i, (lo, hi) in enumerate(bands) if hi - lo - 1 < TARGET), len(block)
        )
        require(cut > 0, "no interval preceding narrow bracket")
        _, wide = _history(block[:cut])
        require(wide >= TARGET, "prefix translation")
        for name in names:
            record(name, F(wide), sum(w.stop - w.q for w in block[:cut]))
        if cut == len(block):
            continue
        times, shift = _history(block)
        least_shift = min(least_shift, shift) if least_shift is not None else shift
        case = _exception(block, times, cut, shift)
        exceptional.append(case)
        for i in range(cut, len(block)):
            modified += 1
            w = block[i]
            x = block[i - 1]
            t = times[i]
            dt = t - times[i - 1]
            q = w.q * TICK
            n = w.stop - w.q
            for name, r, inset in (
                ("original_50", 50, US // 2),
                ("ramp_36", 36, US // 2),
                ("interior_11", 11, 1),
            ):
                for sign in (1, -1):
                    _segment(x, w, dt, F(sign * r))
                if name == "original_50":
                    # Constant continuations have no additional slew after capture.
                    gap = slew.separation(shift, q - t)
                    reference = F((US + r) * (q - t) - (US - r) * (q - t - shift), US)
                    if gap != reference:
                        raise ArithmeticError("constant extension")
                else:
                    gap = Band(t, t + shift, -r, r, 0, inset).width(q)
                # Outward or constant opposite rates make this the minimum in the span.
                require(gap >= TARGET, "candidate does not exclude strict guarantee")
                record(name, gap, n)
            if i == cut:
                zero = case["rates"][0]
                record("nominal", F(zero["gap_at_q_us"]) * US, n - zero["strict_ticks"])
                continue
            # All previous placements on the late path are unchanged. Adjust
            # only its last event, with nominal rate at BOTH ends of the interval.
            extra = 800_000
            _position(w, t + shift + extra)
            v, k = _segment(x, w, dt + extra, F(0))
            peak, slope = max(peak, v), max(slope, k)
            moved += 1
            gap = F(shift + extra + US - 2)
            require(gap >= TARGET, "terminal move insufficient")
            moved_min = min(moved_min, gap) if moved_min is not None else gap
            record("nominal", gap, n)
    return dict(
        epochs=epochs,
        observations=len(rows),
        eligible=eligible,
        nominal_prefixes=len(rows) - modified,
        modified_prefixes=modified,
        moved=moved,
        moved_min_gap_us=str(moved_min / US) if moved_min is not None else None,
        moved_peak_micro_ppm=ceil(peak * US),
        moved_slew_micro_ppm_s=ceil(slope * US),
        minimum_shift_ps=least_shift
        if least_shift is not None
        else int(minima["original_50"]),
        variants={
            name: dict(excluded=excluded[name], min_gap_us=str(minima[name] / US))
            for name in names
        },
        exceptional=exceptional,
        qualified=False,
    )
