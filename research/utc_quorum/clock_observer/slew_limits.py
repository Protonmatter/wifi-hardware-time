"""Rate-limited projection, opposite prefix continuations and event budgets."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from fractions import Fraction as F
from itertools import groupby, product
from math import ceil
from . import correction_motion as motion
from . import recent_anchors as anchors
from .clock_closure import number
from .current_projection import HZ, TICK, US
from .joint_replay import Window
from .progression import A, B, Point
from .station_handoff import require

PS = 10**12
R = 200 * US  # micro-ppm
LIMITS = (800, 1600)
GRID = (0, 10, 50, 100, 200, 400, *LIMITS)


def scale(k: int) -> int:
    require(number(k) and k > 0, "positive slew limit required")
    return 2 * k * PS * US


def area(rate: int, k: int, t: int) -> int:
    """Integral of min(200 ppm, rate + K*time) in ps times scale(K)."""
    require(
        type(rate) is int
        and -R <= rate <= R
        and type(t) is int
        and t >= 0
        and number(k)
        and k > 0,
        "invalid motion",
    )
    gap = (R - rate) * US
    return 2 * k * US * R * t - gap * gap + max(0, gap - k * t) ** 2


def arrival(active: Sequence[Point], jump: int, k: int) -> tuple[int, int, int, int]:
    require(
        bool(active) and number(jump) and jump in (0, 25) and number(k), "rate gate"
    )
    last = active[-1]
    early, late = last.lo * TICK, last.hi * TICK
    low, high = -R, R
    for p in active[:-1]:
        m = motion.interval(p, last, jump, 0)
        # Mean-to-final-rate error is at most K*d/2, rounded outward.
        spread = (k * m.duration + 2 * US - 1) // (2 * US)
        low = max(low, m.lower - spread)
        high = min(high, m.upper + spread)
        ds = last.soc - p.soc
        early = max(early, p.lo * TICK + A * (ds - 1))
        late = min(late, p.hi * TICK + B * (ds + 1))
    require(early <= late and low <= high, "empty rate or time band")
    return early, late, low, high


def width_function(part: anchors.Piece, jump: int, k: int) -> Callable[[int], F]:
    """Intersect the recent joint interval with the latest smooth projection."""
    a, b, low, high = arrival(part.active, jump, k)
    env = part.recent
    last = part.active[-1]
    den = scale(k)

    def width(i: int) -> F:
        require(number(i) and i < part.stop - part.start, "query outside piece")
        q = (part.start + i) * TICK
        lower = ((last.tsf - jump) * US + q - b) * den - area(-low, k, q - b)
        upper = ((last.tsf + 1 + jump) * US + q - a) * den + area(high, k, q - a)
        plain_lo = env.lo + i * (TICK * env.scale - env.growth)
        plain_hi = env.hi + i * (TICK * env.scale + env.growth)
        delta = min(upper * env.scale, plain_hi * den) - max(
            lower * env.scale, plain_lo * den
        )
        if delta < 0:
            raise ArithmeticError("empty smooth intersection")
        return F(delta, den * env.scale)

    return width


def prefix(f: Callable[[int], F], limit: int, n: int) -> int:
    """Number of starting ticks strictly below limit for nondecreasing f."""
    require(number(n) and n > 0 and number(limit), "prefix input")
    if f(0) >= limit:
        return 0
    if f(n - 1) < limit:
        return n
    lo, hi = 0, n - 1
    while lo + 1 < hi:
        i = (lo + hi) // 2
        if f(i) < limit:
            lo = i
        else:
            hi = i
    return hi


def smooth(
    rows: Sequence[Window],
    start: int,
    end: int,
    jump: int,
    validation: int,
    ks: Sequence[int],
) -> dict:
    require(rows[0].q >= start and rows[-1].stop <= end, "bounds")
    scores = {k: anchors.Scores(start) for k in ks}
    for piece in anchors.pieces(rows, jump, "simultaneous", validation):
        n = piece.stop - piece.start
        for k in ks:
            calc = width_function(piece, jump, k)
            first, last = calc(0), calc(n - 1)
            if first > last:
                raise ArithmeticError("nonmonotonic bound")

            def count(cap: int) -> int:
                return n if last < cap else 0 if first >= cap else prefix(calc, cap, n)

            for goal in anchors.CAPS:
                limit = 2 * goal * US
                scores[k].add(goal, piece.start, count(limit), count(limit - US))
    return {str(k): scores[k].result(end) for k in ks}


def witness(rows: Sequence[Window], jump: int, k: int, validation: int = 0) -> dict:
    """Construct admissible alternatives separately for each available prefix."""
    require(number(jump) and jump in (0, 25) and number(validation), "witness")
    den = scale(k)
    thresholds = {str(v): 0 for v in anchors.CAPS}
    total = 0
    epochs = []
    for _, g in groupby(rows, key=lambda w: w.epoch):
        segment = list(g)
        times, shift = motion.translation(segment)
        info = motion.paths(segment)
        require(
            shift > 0 and info["sufficient_micro_ppm_s"] <= k * US,
            "unproved construction",
        )
        offset = shift - 1
        epochs.append(
            dict(shift_ps=offset, needed_micro_ppm_s=info["sufficient_micro_ppm_s"])
        )
        for when, x in zip(times, segment, strict=True):
            begin = x.q + validation
            n = x.stop - begin
            if n <= 0:
                continue
            delay = begin * TICK - when
            require(delay > offset, "event follows use")
            total += n

            # Earlier history gets a single nonnegative step after the
            # sample. The opposite rate ramps start from zero deviation.
            def separation(i: int) -> F:
                age = delay + i * TICK
                return F(
                    (offset + jump * US) * den
                    + area(0, k, age)
                    + area(0, k, age - offset),
                    den,
                )

            for v in anchors.CAPS:
                thresholds[str(v)] += n - prefix(separation, 2 * v * US, n)
    return dict(eligible=total, excluded=thresholds, epochs=epochs)


def terminal_profile(mean: F, duration: int) -> tuple[F, F]:
    """Exact extrema of the two linear segments. Velocities in ppm."""
    require(type(mean) is F and number(duration) and duration > 0, "last interval")
    ratio, peak, _ = motion.pulse(mean, duration)
    require(ratio == F(1, 2), "terminal variant requires triangle")
    rate = slew = F(0)
    for sign in (-1, 1):
        middle = peak - sign * 25
        end = F(sign * 50)
        if (2 * middle + end) / 4 != mean:
            raise ArithmeticError("terminal integral")
        rate = max(rate, abs(middle), abs(end))
        slew = max(slew, 2 * PS * max(abs(middle), abs(end - middle)) / duration)
    require(rate <= 200 and slew <= 800, "infeasible terminal variation")
    return rate, slew


def separation(delta: int, age: int) -> F:
    require(number(delta) and number(age) and 0 < delta < age, "placement")
    return delta + F(50 * (2 * age - delta), US)


def terminal_pair(rows: Sequence[Window]) -> dict:
    """A distinct witness for each prefix, without a phase step."""
    target = 200 * US
    bands = motion.reachable(rows, 0)
    if not bands:
        raise ValueError("unplaced epoch")
    cut = next((i for i, (a, b) in enumerate(bands) if b - a - 1 < target), len(rows))
    times, width = motion.translation(rows)
    full = motion.paths(rows)
    require(width > 1 and full["sufficient_micro_ppm_s"] <= 800 * US, "base history")
    prefix_shift = None
    if cut:
        early = full if cut == len(rows) else motion.paths(rows[:cut])
        prefix_shift = early["translation_ps"] - 1
        require(
            prefix_shift >= target and early["sufficient_micro_ppm_s"] <= 800 * US,
            "prefix",
        )
    rate = slew = F(0)
    gaps = []
    passed = 0
    excluded = sum(w.stop - w.q for w in rows[:cut])
    for i in range(max(1, cut), len(rows)):
        w = rows[i]
        dt = times[i] - times[i - 1]
        require(dt > 0, "duration")
        mean = F((w.p.tsf - rows[i - 1].p.tsf) * PS, dt) - US
        v, k = terminal_profile(mean, dt)
        rate, slew = max(rate, v), max(slew, k)
        gap = separation(width - 1, w.q * TICK - times[i])
        gaps.append(gap)
        if gap >= target:
            passed += 1
            excluded += w.stop - w.q
    return dict(
        observations=len(rows),
        prefix=cut,
        prefix_shift_ps=prefix_shift,
        shift_ps=width - 1,
        changed=passed,
        checked=len(gaps),
        min_gap_ps=list(min(gaps).as_integer_ratio()) if gaps else None,
        terminal_peak_micro_ppm=ceil(rate * US),
        terminal_slew_micro_ppm_s=ceil(slew * US),
        eligible=sum(w.stop - w.q for w in rows),
        excluded=excluded,
    )


def terminal(rows: Sequence[Window]) -> list[dict]:
    motion.check(rows)
    return [
        terminal_pair(list(group)) for _, group in groupby(rows, key=lambda w: w.epoch)
    ]


def midpoint_us(k: int, seconds: int) -> F:
    """Sharp interpolation departure from the chord at its midpoint (base only)."""
    require(number(k) and number(seconds) and seconds > 0, "interpolation inputs")
    if not k:
        return F(0)
    return F(area(0, k, seconds * PS // 2), scale(k) * US)


def event(goal: int, p: int, jump: int, k: int, initial: int, delivery: int) -> dict:
    """Fresh independent time and symmetric frequency evidence, tick grid."""
    require(
        goal in anchors.CAPS
        and all(number(v) for v in (p, jump, k, initial, delivery))
        and initial <= 200
        and k > 0,
        "event assumptions",
    )
    den = scale(k)
    budget = (goal - p - jump) * US - US // 2
    if budget <= 0:
        last = -1
    else:
        # After the rate saturates, an additional goal/200 seconds suffices.
        stop = (201 + goal) * HZ
        last = (
            prefix(lambda i: F(area(initial * US, k, i * TICK), den), budget, stop) - 1
        )
    spacing = last - delivery * (HZ // 1000)
    return dict(
        goal=goal,
        placement_us=p,
        jump_us=jump,
        k=k,
        initial_ppm=initial,
        delivery_ms=delivery,
        last_age_ticks=last,
        spacing_ticks=max(0, spacing),
        one_miss_ticks=max(0, spacing // 2),
        extra_1s=(HZ - 1) // spacing if spacing > 0 else None,
        extra_2s=(2 * HZ - 1) // spacing if spacing > 0 else None,
    )


def event_grid() -> list[dict]:
    return [
        event(*args)
        for args in product(
            anchors.CAPS, (0, 5, 25), (0, 25), LIMITS, (0, 25, 200), (0, 1, 23, 50)
        )
    ]


def run(rows: Sequence[Window], start: int, end: int) -> dict:
    motion.check(rows)
    needed = max(
        motion.paths(list(g))["sufficient_micro_ppm_s"]
        for _, g in groupby(rows, key=lambda v: v.epoch)
    )
    admitted = [k for k in LIMITS if k * US >= needed]
    result = {}
    for j in (0, 25):
        data = motion.evidence(rows, j, 0)
        local = motion.local(data)
        classification = {}
        for k in GRID:
            if k * US >= needed:
                status = "witness"
            elif local["disjoint"][str(k)] or any(
                b is None for b in motion.ranges(data, k)
            ):
                status = "conflict"
            else:
                status = "open"
            classification[str(k)] = status
        trials = {}
        for v in (0, HZ // 1000):
            scores = smooth(rows, start, end, j, v, admitted)
            bounds = {str(k): witness(rows, j, k, v) for k in admitted}
            for key, record in bounds.items():
                for goal, num in record["excluded"].items():
                    if num + scores[key][goal]["ticks"] > record["eligible"]:
                        raise ArithmeticError(
                            "certification overlaps impossible totals"
                        )
            trials[str(v)] = dict(smooth=scores, converse=bounds)
        result[str(j)] = dict(
            lower_micro_ppm_s=local["lower_micro_ppm_s"],
            sufficient_whole_ppm_s=ceil(F(needed, US)),
            classification=classification,
            trials=trials,
        )
    return result
