"""B14.12A. Conditional coverage on the recorder's entire QPC timeline."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from .clock_closure import number
from .current_projection import HZ, LIMITS, TICK, US
from .joint_fit import Envelope, Fit, Point, Policy, Skew
from .station_handoff import require


@dataclass(frozen=True)
class Event:
    q: int
    p: Point | None

    def __post_init__(self) -> None:
        require(
            number(self.q)
            and (self.p is None or isinstance(self.p, Point) and self.p.hi <= self.q),
            "early receipt",
        )


@dataclass(frozen=True)
class Window:
    q: int
    stop: int
    p: Point
    epoch: int


def windows(
    start: int, end: int, events: Sequence[Event], ttl: int = 3 * HZ
) -> list[Window]:
    """Cut spans at the next receipt. That boundary never enters a fit."""
    require(
        number(start) and number(end) and start < end and number(ttl) and ttl > 0,
        "session",
    )
    rows = []
    epoch = 0
    cut = start
    last_q = last_hi = start - 1
    for i, e in enumerate(events):
        q, p = e.q, e.p
        require(last_q < q < end, "Q order")
        last_q = q
        if p is None:
            cut = q
            continue
        require(last_hi < p.lo, "ordered brackets")
        last_hi = p.hi
        if q >= p.lo + ttl:
            cut = q
            continue
        if q >= cut:
            epoch += 1
        cut = p.lo + ttl
        stop = min(cut, events[i + 1].q if i + 1 < len(events) else end)
        rows.append(Window(q, stop, p, epoch))
    return rows


def thin(events: Sequence[Event]) -> list[Event]:
    kept = []
    timely = 0
    for e in events:
        if e.p is None or timely % 2 == 0:
            kept.append(e)
        timely += int(e.p is not None)
    return kept


def first_conflict(rows: Sequence[Window], law: Policy) -> int | None:
    epoch = 0
    for i, v in enumerate(rows, 1):
        if v.epoch != epoch:
            fit = Fit(law)
            epoch = v.epoch
        if not fit.advance(v.p):
            return i
    return None


def first_true(stop: int, test: Callable[[int], bool]) -> int | None:
    """Smallest nonnegative integer satisfying a monotonic predicate."""
    left, right = -1, stop + 1
    while left + 1 < right:
        mid = (left + right) // 2
        if test(mid):
            right = mid
        else:
            left = mid
    if right > stop:
        return None
    return right


def minimum_rate(rows: Sequence[Window], s: Skew) -> int | None:
    require(bool(rows), "no rate evidence")
    return first_true(200, lambda r: first_conflict(rows, Policy(r, s)) is None)


def rates(rows: Sequence[Window], start: int, end: int) -> dict:
    values = {}
    for name, skew in (
        ("uncoupled", None),
        ("simultaneous", (0, 0)),
        ("variable10", (-10000, 10000)),
    ):
        r = minimum_rate(rows, skew)
        require(r is not None, "primary rate incompatible")
        values[name] = r
    half = [w for w in rows if 2 * w.q < start + end]
    early = minimum_rate(half, (0, 0))
    if early is None:
        raise ArithmeticError("missing prefix rate")
    conflict = first_conflict(rows, Policy(early))
    if conflict is not None and conflict <= len(half):
        raise ArithmeticError("prefix reversal")
    k = first_true(
        2_000_000, lambda ns: first_conflict(rows, Policy(100, (-ns, ns))) is None
    )
    if k is not None and (
        first_conflict(rows, Policy(100, (-k, k))) is not None
        or (k and first_conflict(rows, Policy(100, (1 - k, k - 1))) is None)
    ):
        raise ArithmeticError("skew boundary")
    return dict(
        minimum_ppm=values,
        minimum_ns_at_100=k,
        half_pairs=len(half),
        half_ppm=early,
        frozen_conflict=conflict,
    )


@dataclass
class Count:
    last: int
    midpoint: int = 0
    integer: int = 0
    guard: int = 0
    excluded: int = 0
    longest: int = 0

    def add(self, q: int, n: int, k: int, v: Envelope, w: Envelope | None) -> None:
        m, i, g = v.counts(k, n)
        self.midpoint += m
        self.integer += i
        self.guard += g
        if m:
            self.longest = max(self.longest, q - self.last)
            self.last = q + m
        if w is not None:
            ex = n - w.below(2 * k * US * w.scale, n)
            if ex + m > n:
                raise ArithmeticError("inconsistent witness")
            self.excluded += ex

    def finish(self, exposed: int, end: int) -> dict[str, int]:
        return dict(
            midpoint=self.midpoint,
            integer=self.integer,
            guard=self.guard,
            excluded=self.excluded,
            unresolved=exposed - self.midpoint - self.excluded,
            longest_miss=max(self.longest, end - self.last),
        )


def coverage(
    rows: Sequence[Window], start: int, end: int, law: Policy
) -> dict[str, Any]:
    """Return no performance result for a contradicted scenario."""
    require(number(start) and number(end) and start < end, "timeline")
    counts = {k: Count(start) for k in LIMITS}
    cursor = start
    epoch = exposed = witnessed = losses = 0
    witness: Fit | None = None
    best: int | None = None
    least: int | None = None
    for i, v in enumerate(rows, 1):
        require(
            cursor <= v.q < v.stop <= end
            and v.p.hi <= v.q
            and v.epoch in (epoch, epoch + 1)
            and v.epoch > 0,
            "span order",
        )
        cursor = v.stop
        if v.epoch != epoch:
            full = Fit(law)
            witness = Fit(law, centers=True)
            epoch = v.epoch
        if not full.advance(v.p):
            return dict(conflict=i, total=end - start)
        b = full.bound(v.q)
        n = v.stop - v.q
        exposed += n
        # Round twice-radius outward by less than a ps for presentation only.
        width = (b.hi - b.lo + b.scale - 1) // b.scale
        best = width if best is None else min(best, width)
        w = None
        if witness is not None:
            if witness.advance(v.p):
                w = witness.bound(v.q)
                if not (
                    b.lo <= w.lo <= w.hi <= b.hi
                    and b.scale == w.scale
                    and b.growth == w.growth
                ):
                    raise ArithmeticError("witness outside conditional interval")
                witnessed += n
                width = (w.hi - w.lo) // w.scale
                least = width if least is None else min(least, width)
            else:
                witness = None
                losses += 1
        for k, c in counts.items():
            c.add(v.q, n, k, b, w)
    return dict(
        conflict=None,
        total=end - start,
        exposed=exposed,
        unavailable=end - start - exposed,
        epochs=epoch,
        witness_ticks=witnessed,
        witness_losses=losses,
        minimum_width_ps=best,
        minimum_witness_ps=least,
        thresholds={str(k): c.finish(exposed, end) for k, c in counts.items()},
    )


def budget(placement_us: int, skew_us: int, ppm: int) -> int:
    """Exclusive integer age boundary in 10 MHz ticks for a 100-us midpoint."""
    require(all(number(i) for i in (placement_us, skew_us, ppm)) and ppm > 0, "design")
    margin = 74_500_000 - (placement_us + skew_us) * US
    return max(0, (margin * 10 + ppm - 1) // ppm)


def cadence(placement_us: int, hz: int, missed: int, ppm: int) -> int:
    require(number(hz) and hz > 0 and HZ % hz == 0 and number(missed), "regular period")
    return max(0, budget(placement_us, 0, ppm) - (missed + 1) * (HZ // hz))


def ties(
    rows: Sequence[Window], placement_us: int, skew_us: int, refresh: int | None
) -> int:
    """Sufficient latest-only ticks conditional on an independent phase tie.

    No hypothetical phase value is needed. Age from submission dominates
    age from the center of the intersection with the true host window.
    """
    require(
        number(placement_us)
        and number(skew_us)
        and (refresh is None or number(refresh)),
        "phase assumption",
    )
    count = 0
    anchor: Window | None = None
    for w in rows:
        if (
            anchor is None
            or w.epoch != anchor.epoch
            or (refresh is not None and w.q - anchor.q >= refresh * HZ)
        ):
            anchor = w
        p = (placement_us + skew_us) * US
        if w is not anchor:
            delta = w.p.soc - anchor.p.soc
            require(delta > 0, "counter reversal")
            # Half-width between (ds-1)*1,000,037 and (ds+1)*1,000,039 ps.
            p += delta + 1_000_038
        # The actual intersection can only be narrower.
        p = min(p, (w.p.hi - w.p.lo) * TICK // 2)
        margin = 74_500_000 - p - 20 * (w.q - w.p.lo)
        count += max(0, min(w.stop - w.q, (margin + 19) // 20))
    return count


def study(events: Sequence[Event], start: int, end: int) -> dict:
    main = windows(start, end, events)
    primary = Policy()
    laws: dict[str, Policy] = {
        "uncoupled": Policy(200, None),
        "simultaneous": primary,
        **{
            f"pm{k}": Policy(200, (-k * 1000, k * 1000))
            for k in (1, 5, 10, 25, 50, 100)
        },
        "soc_later": Policy(200, (0, 10000)),
        "soc_earlier": Policy(200, (-10000, 0)),
        "fixed_plus10": Policy(200, (10000, 10000)),
        "fixed_minus10": Policy(200, (-10000, -10000)),
        "wide_conversion": Policy(200, (0, 0), (999800, 1000200)),
        "r100": Policy(100),
        "r100_pm10": Policy(100, (-10000, 10000)),
    }
    cases = {k: coverage(main, start, end, law) for k, law in laws.items()}
    cases["one_second"] = coverage(windows(start, end, events, HZ), start, end, primary)
    cases["half_cadence"] = coverage(
        windows(start, end, thin(events)), start, end, primary
    )
    chain = ["simultaneous", "pm1", "pm5", "pm10", "pm25", "pm50", "pm100", "uncoupled"]
    for tighter, wider in zip(chain, chain[1:]):
        x, y = cases[tighter], cases[wider]
        if x["conflict"] is None and (
            y["conflict"] is not None
            or any(
                x["thresholds"][str(k)]["midpoint"]
                < y["thresholds"][str(k)]["midpoint"]
                for k in LIMITS
            )
        ):
            raise ArithmeticError("skew inclusion")
    designs = [
        dict(placement_us=p, skew_us=k, refresh_s=h, ticks=ties(main, p, k, h))
        for p in (1, 5, 10, 25)
        for k in (0, 5)
        for h in (0, 10, 30, 60, None)
    ]
    return dict(cases=cases, rates=rates(main, start, end), ties=designs)
