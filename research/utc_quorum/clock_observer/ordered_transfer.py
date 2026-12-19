"""B14.15A. Timing sensitivities with no observed hardware calibration."""

from __future__ import annotations
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import product

from .clock_closure import number
from .correction_motion import A, B, HZ, TICK
from .ordered_edges import MODES, US, Span, duration, project
from .placement_states import Sample
from .station_handoff import require

D = 3
PHASE = 5 * HZ
RELATIVE = 50 * US


def classify(pair: Span) -> str:
    lo, hi = pair
    require(lo <= hi, "empty elapsed interval")
    if lo >= -RELATIVE and hi <= RELATIVE:
        return "supported"
    if lo > RELATIVE or hi < -RELATIVE:
        return "excluded"
    return "undecided"


def preceding(rows: Sequence[Sample], i: int, seconds: int) -> Iterator[Sample]:
    target = rows[i].w
    for j in range(i - 1, -1, -1):
        a = rows[j]
        require(a.w.q < target.q, "reversed Q")
        if a.w.epoch != target.epoch or target.q - a.w.q > seconds * HZ:
            break
        yield a


def comparisons(rows: Sequence[Sample], seconds: int, d: int, mode: str) -> dict:
    """Endpoint extrema for selected pairs. No inference about unobserved signs."""
    require(seconds in (5, 10) and number(d) and d <= 8 and mode in MODES, "comparison")
    counts = {"supported": 0, "excluded": 0, "undecided": 0}
    minimum: int | None = None
    maximum: int | None = None
    definite = possible = 0
    selected = [x for x in rows if x.state() == 2]
    for i, b in enumerate(selected):
        y = b.w.p
        for a in preceding(selected, i, seconds):
            x = a.w.p
            lo, hi = duration(y.soc - x.soc, d, mode)
            lo = max(lo, (y.lo - x.hi) * TICK)
            hi = min(hi, (y.hi - x.lo) * TICK)
            dz = b.mark("mid") - a.mark("mid")
            counts[classify((lo - dz, hi - dz))] += 1
            minimum = lo - dz if minimum is None else min(minimum, lo - dz)
            maximum = hi - dz if maximum is None else max(maximum, hi - dz)
            definite += int(lo > PHASE * TICK)
            possible += int(hi > PHASE * TICK)
    return dict(
        seconds=seconds,
        d=d,
        mode=mode,
        n=sum(counts.values()),
        **counts,
        low_ps=minimum,
        high_ps=maximum,
        definite_long=definite,
        possible_long=possible,
    )


def prefix(rows: Sequence[Sample], mode: str) -> Iterator[int]:
    """Current T host interval intersected with all recent conditional transfers."""
    for i, b in enumerate(rows):
        if b.state() != 2:
            continue
        y = b.w.p
        v = y.lo * TICK, y.hi * TICK
        for a in preceding(rows, i, 5):
            x = a.w.p
            v = project((x.lo * TICK, x.hi * TICK), duration(y.soc - x.soc, D, mode), v)
        yield v[1] - v[0]


@dataclass(frozen=True)
class Design:
    selected: bool = True
    mode: str = "either"
    point: str = "T"
    error: int = 5
    refresh: int = 5
    validation: int = 1
    miss: int = 0  # ordinal of a deliberately missing calibration in generated tests

    def __post_init__(self) -> None:
        require(
            type(self.selected) is bool
            and self.mode in MODES
            and self.point in ("S", "T")
            and number(self.error)
            and self.error in (5, 15, 20)
            and number(self.refresh)
            and self.refresh in (4, 5)
            and number(self.validation)
            and self.validation in (0, 1, 25)
            and number(self.miss),
            "design",
        )


def radius(design: Design, counts: int) -> tuple[int, int]:
    """Radius about a recentered estimate and upper event age, both in ps."""
    require(number(counts), "counter distance")
    base = design.error * US
    if counts:
        lo, hi = duration(counts, D, design.mode, design.point == "S")
        return base + (hi - lo + 1) // 2, hi
    if design.point == "T" or design.mode == "same":
        return base, 0
    # Same-record S tie. One-sided gaps can be centered halfway into the gap.
    width = (D + 1) * B
    return base + (
        width if design.mode in ("either", "signed") else (width + 1) // 2
    ), width


def deadline(origin: int, p: int, limit: int) -> int:
    """First 100 ns tick failing strict use under 200 ppm and 25.5 us."""
    require(number(origin) and number(p) and limit in (100, 250), "clock budget")
    return origin + max(0, (limit * US - p - 25_500_000 + 19) // 20)


@dataclass
class Exposure:
    cursor: int
    ticks: int = 0
    count: int = 0
    longest: int = 0

    def add(self, start: int, stop: int) -> None:
        if start < stop:
            require(self.cursor <= start, "overlapping exposure")
            self.longest = max(self.longest, start - self.cursor)
            self.cursor = stop
            self.count += 1
            self.ticks += stop - start

    def summary(self, start: int, end: int) -> dict:
        return dict(
            ticks=self.ticks,
            refused=end - start - self.ticks,
            count=self.count,
            gap=max(self.longest, end - self.cursor),
        )


def validate(rows: Sequence[Sample], start: int, end: int) -> None:
    """Even a design budget requires a possible common S history."""
    require(number(start) and number(end) and start < end, "session interval")
    prev_stop = start
    floor = ceiling = 0
    previous = None
    for row in rows:
        w = row.w
        p = w.p
        require(prev_stop <= w.q < w.stop <= min(end, p.lo + 3 * HZ), "sample lifetime")
        if previous is not None:
            require(
                previous.epoch <= w.epoch and previous.p.hi < p.lo,
                "epoch or host order",
            )
        same = previous is not None and previous.epoch == w.epoch
        if same and previous is not None:
            require(
                previous.p.soc < p.soc
                and floor + A * p.soc <= p.hi * TICK
                and ceiling + B * (p.soc + 1) >= p.lo * TICK,
                "incompatible counter path",
            )
        low = p.lo * TICK - A * (p.soc + 1)
        high = p.hi * TICK - B * p.soc
        floor = max(floor, low) if same else low
        ceiling = min(ceiling, high) if same else high
        prev_stop = w.stop
        previous = w


def simulate(rows: Sequence[Sample], start: int, end: int, design: Design) -> dict:
    validate(rows, start, end)
    return _budget(rows, start, end, design)


def _budget(
    rows: Sequence[Sample],
    start: int,
    end: int,
    design: Design,
    lag_ticks: int | None = None,
) -> dict:
    """No tie values are supplied here. Only the uncertainty and time budgets."""
    require(number(start) and number(end) and start < end, "session interval")
    offered = Exposure(start)
    use100 = Exposure(start)
    use250 = Exposure(start)
    denied: Counter[str] = Counter()
    ties = eligible = clipped = over = expired = both = 0
    anchor = None
    valid = False
    lag = design.validation * (HZ // 1000) if lag_ticks is None else lag_ticks
    for row in rows:
        w = row.w
        if design.selected and row.state() != 2:
            continue
        eligible += 1
        ready = w.q + lag
        renew = (
            anchor is None
            or anchor.epoch != w.epoch
            or w.q - anchor.q >= design.refresh * HZ
        )
        if renew:
            ties += 1
            anchor = w
            valid = ties != design.miss and ready < w.stop
        if ready >= w.stop:
            denied["validation"] += 1
            continue
        if not valid or anchor is None:
            denied["missing"] += 1
            continue
        counts = w.p.soc - anchor.p.soc
        require(renew or counts > 0, "stale counter")
        p, age = radius(design, counts)
        expiry = anchor.p.lo + PHASE
        expired += int(ready >= expiry)
        over += int(age > PHASE * TICK)
        both += int(ready >= expiry and age > PHASE * TICK)
        if ready >= expiry or age > PHASE * TICK:
            denied["expired" if ready >= expiry else "elapsed"] += 1
            continue
        clipped += int(expiry < w.stop)
        stop = min(w.stop, expiry)
        if p < 25 * US:
            offered.add(ready, stop)
        else:
            denied["width"] += 1
        # Independent of the sample-width test. No continuous accuracy claim.
        use100.add(ready, min(stop, deadline(w.p.lo, p, 100)))
        use250.add(ready, min(stop, deadline(w.p.lo, p, 250)))
    require(offered.count + sum(denied.values()) == eligible, "accounting")
    return dict(
        design=vars(design).copy(),
        total=end - start,
        eligible=eligible,
        ties=ties,
        expired=expired,
        long=over,
        both=both,
        clip=clipped,
        denied=dict(denied),
        sample=offered.summary(start, end),
        current100=use100.summary(start, end),
        current250=use250.summary(start, end),
    )


def host_pairs(rows: Sequence[Sample]) -> dict:
    """Use host fences alone to classify age, without selecting on the S band."""
    selected = [x for x in rows if x.state() == 2]
    counts = dict(
        n=0, added=0, outside=0, straddle=0, supported=0, undecided=0, excluded=0
    )
    peak = None
    for j, b in enumerate(selected):
        y = b.w.p
        for i in range(j - 1, -1, -1):
            a = selected[i]
            x = a.w.p
            if a.w.epoch != b.w.epoch:
                break
            by_q = b.w.q - a.w.q <= PHASE
            if y.hi - x.lo > PHASE:
                if not by_q:
                    break
                counts["outside" if y.lo - x.hi > PHASE else "straddle"] += 1
                continue
            counts["n"] += 1
            counts["added"] += int(not by_q)
            lo, hi = duration(y.soc - x.soc, D, "either")
            dz = b.mark("mid") - a.mark("mid")
            relative = (
                max(lo, (y.lo - x.hi) * TICK) - dz,
                min(hi, (y.hi - x.lo) * TICK) - dz,
            )
            counts[classify(relative)] += 1
            peak = max(peak or 0, abs(relative[0]), abs(relative[1]))
    return dict(**counts, peak_ps=peak)


def limits(rows: Sequence[Sample], start: int, end: int) -> dict:
    """Exploratory constant-lag cutoffs, conditional on the recorded timeline."""
    validate(rows, start, end)
    design = Design(selected=False, refresh=4)
    total = end - start

    def ticks(lag: int) -> int:
        return int(_budget(rows, start, end, design, lag)["sample"]["ticks"])

    zero = ticks(0)
    base = ticks(HZ // 1000)
    observed = sum(r.w.stop - r.w.q for r in rows)
    require(0 <= base <= zero <= observed <= total, "exposure partition")
    low, high = -1, 3 * HZ
    while low + 1 < high:
        mid = (low + high) // 2
        if 200 * ticks(mid) >= 199 * total:
            low = mid
        else:
            high = mid
    at = ticks(low) if low >= 0 else None
    after = ticks(high)
    if (at is not None and 200 * at < 199 * total) or 200 * after >= 199 * total:
        raise ArithmeticError("cutoff neighbors")
    ideal = {}
    for limit in (100, 250):
        for key in ("L", "H"):
            ideal[f"ideal{limit}_{key}"] = sum(
                max(
                    0,
                    min(
                        r.w.stop,
                        deadline(r.w.p.lo if key == "L" else r.w.p.hi, 0, limit),
                    )
                    - r.w.q,
                )
                for r in rows
            )
    return dict(
        last=low if low >= 0 else None,
        ticks_at=at,
        ticks_next=after,
        one_ms=base,
        zero_ms=zero,
        unobserved=total - observed,
        calibration_loss=observed - zero,
        validation_loss=zero - base,
        **ideal,
    )


def summary(rows: Sequence[Sample], start: int, end: int) -> dict:
    validate(rows, start, end)
    pairs = [
        comparisons(rows, seconds, d, mode)
        for seconds in (5, 10)
        for mode in MODES
        for d in (range(1) if mode == "same" else range(9))
    ]
    widths = {mode: min(prefix(rows, mode), default=None) for mode in MODES}
    designs = [
        Design(*args)
        for args in product(
            (True, False),
            ("same", "first", "either", "signed"),
            ("T", "S"),
            (5, 15, 20),
            (5, 4),
            (0, 1, 25),
        )
    ]
    return dict(
        pairs=pairs,
        host_pairs=host_pairs(rows),
        limits=limits(rows, start, end),
        best_prefix_ps=widths,
        trials=[_budget(rows, start, end, k) for k in designs],
    )
