"""Conditional Qualcomm clock models. No clock I/O or publishing authority."""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from typing import Sequence

from .station_handoff import require

Span = tuple[int, int]
PS = 10**6  # picoseconds in one microsecond
PPM = 10**6  # rate denominator
TICK = 100_000  # 10 MHz host QPC
SLOW, FAST = 1_000_037, 1_000_039  # ps per SoC unit under B14.6A


def number(x: object) -> bool:
    return type(x) is int and 0 <= x < 2**64


@dataclass(frozen=True)
class Tag:
    """Minimum input after historical admission, or a generated test value."""

    seq: int
    lo: int
    hi: int
    tsf: int
    soc: int


@dataclass(frozen=True)
class Group:
    """Unassigned reports have no submission edge."""

    at: int
    tsf: int
    soc: int


def continuous(rows: Sequence[Tag]) -> None:
    require(0 < len(rows) <= 8000, "invalid segment")
    for i, x in enumerate(rows):
        require(
            all(number(v) for v in (x.seq, x.lo, x.hi, x.tsf, x.soc))
            and x.seq > 0
            and x.lo <= x.hi,
            "invalid tag",
        )
        if i:
            a = rows[i - 1]
            require(
                x.seq == a.seq + 1
                and a.hi + 1 < x.lo <= a.lo + 30_000_000
                and a.tsf < x.tsf
                and a.soc + 1 < x.soc,
                "cross-segment increment",
            )


def inverse(s: int, phase: int = 0) -> Span:
    """Exact inverse of floor((5*n + phase)/96), nonnegative unwrapped n."""
    require(number(s) and number(phase) and phase < 96, "bad bin")
    return max(0, (96 * s - phase + 4) // 5), (96 * (s + 1) - phase - 1) // 5


def phases(pairs: Sequence[tuple[int, int]]) -> Span | None:
    """One common conversion phase, a known origin and a single generation."""
    require(0 < len(pairs) <= 100000, "tick observations")
    lo, hi = 0, 95
    last = -1
    for n, s in pairs:
        require(number(n) and number(s) and n > last, "tick wrap or invalid pair")
        last = n
        base = 96 * s - 5 * n
        lo, hi = max(lo, base), min(hi, base + 95)
    return None if lo > hi else (lo, hi)


def mapping(rows: Sequence[Tag]) -> dict:
    """Common intercept exists iff every pair of intercept intervals intersects."""
    continuous(rows)
    require(len(rows) >= 2, "two points required")
    offsets = [r.tsf - r.soc for r in rows]
    spread = max(offsets) - min(offsets)
    # A common *positive* slope is shared by the entire segment. Compare by
    # cross products, including double-digit-hour offsets without float loss.
    a, b, c, d = 0, 1, 1, 0
    for i, r in enumerate(rows):
        for v in rows[i + 1 :]:
            ds, dt = v.soc - r.soc, v.tsf - r.tsf
            if (dt - 1) * b > a * (ds + 1):
                a, b = dt - 1, ds + 1
            if (dt + 1) * d < c * (ds - 1):
                c, d = dt + 1, ds - 1
    return dict(
        observations=len(rows),
        offset_range_us=spread,
        fixed_compatible=spread <= 2,
        extra_per_observation_ps=max(0, spread - 2) * PS // 2,
        lower_slope=[a, b],
        upper_slope=[c, d],
        affine_compatible=a * d <= b * c,
    )


def units(groups: Sequence[Sequence[Tag]]) -> dict:
    """Visible field increments vs host brackets, separately from hidden ticks."""
    count = raw = micro = 0
    residues = [0] * 5
    widths: Counter[int] = Counter()
    require(0 < len(groups) <= 8000, "empty groups")
    for group in groups:
        continuous(group)
        for r in group:
            residues[r.soc % 5] += 1
            lo, hi = inverse(r.soc)
            widths[hi - lo + 1] += 1
        for x, y in zip(group, group[1:]):
            low = (y.lo - x.hi - 1) * TICK
            high = (y.hi + 1 - x.lo) * TICK
            ds = y.soc - x.soc
            count += 1
            # 1 us = 10^6 ps. A factor of (10^6 +/- 200) ps includes the ppm allowance.
            lower, upper = (ds - 1) * (PS - 200), (ds + 1) * (PS + 200)
            raw += int(lower * 5 <= high * 96 and low * 96 <= upper * 5)
            micro += int(lower <= high and low <= upper)
    return dict(
        edges=count,
        raw_19_2MHz_compatible=raw,
        microsecond_compatible=micro,
        residue_counts=residues,
        candidates={str(k): v for k, v in widths.items()},
    )


def excess(a: Group, b: Group) -> Span:
    """Observed minus allowable increment, in 10^-12 us, using B14.6A."""
    dt, ds = b.tsf - a.tsf, b.soc - a.soc
    require(a.at < b.at and ds > 1 and dt > 0, "nonincreasing group")
    return (
        (dt - 26) * 10**12 - (ds + 1) * FAST * (PPM + 200),
        (dt + 26) * 10**12 - (ds - 1) * SLOW * (PPM - 200),
    )


def direction(span: Span) -> str:
    return "high" if span[0] > 0 else "low" if span[1] < 0 else "compatible"


def causal_excess(start: int, logged: int, first: int, last: int) -> int:
    """TSF-only one-sided test in attoseconds. Positive refutes the conjunction."""
    require(
        all(number(x) for x in (start, logged, first, last))
        and start <= logged
        and first < last,
        "causal order",
    )
    return (last - first - 26) * 10**12 - (logged + 1 - start) * TICK * (PPM + 200)


def excursions(groups: Sequence[Group], scheduled: set[int]) -> list[dict]:
    """Subtract x from the middle TSF. The outgoing edge then gains x."""
    assigned = [v for v in groups if v.at in scheduled]
    times = [v.at for v in assigned]
    all_times = [v.at for v in groups]
    require(
        len(times) == len(scheduled)
        and all_times == sorted(set(all_times))
        and all(number(n) for g in groups for n in (g.at, g.soc, g.tsf)),
        "schedule or order",
    )
    results = []
    for v in groups:
        if v.at in scheduled:
            continue
        j = bisect_left(times, v.at)
        require(0 < j < len(times), "unbracketed extra")
        a, b = assigned[j - 1], assigned[j]
        left, right = excess(a, v), excess(v, b)
        low = max(left[0], -right[1])
        high = min(left[1], -right[0])
        results.append(
            dict(
                after=j,
                excess_attoseconds=[low, high],
                zero_compatible=low <= 0 <= high,
                feasible=low <= high,
                neighbors_compatible=direction(excess(a, b)) == "compatible",
                entering=direction(left),
                leaving=direction(right),
            )
        )
    return results


@dataclass(frozen=True)
class Reading:
    """A generated scalar in ps. A common unit nuisance lies in [-1,1]."""

    value: int
    # source binds the chosen bank, link and clock mapping. The event is the
    # target epoch for the comparison, including any propagated reference.
    source: str
    epoch: int
    event: int
    origin: str
    available: int
    expires: int
    independent_ps: int
    terms: tuple[tuple[str, int], ...] = ()


def closure(
    tsf: Reading,
    reference: Reading,
    offset: Reading,
    at: int,
    *,
    global_offset: Reading | None = None,
) -> Span:
    """T - G - O or T - Q - D - O, with every term on a common scale."""
    require(number(at), "invalid evaluation time")
    readings = [
        (tsf, 1, "tsf"),
        (reference, -1, "reference"),
        (offset, -1, "independent_offset"),
    ]
    if global_offset is not None:
        readings.append((global_offset, -1, "global_offset"))
    coefficients: Counter[str] = Counter()
    for r, sign, role in readings:
        require(
            isinstance(r, Reading)
            and type(r.value) is int
            and type(r.source) is str
            and bool(r.source.strip())
            and type(r.origin) is str
            and r.origin == role
            and all(
                number(x)
                for x in (r.epoch, r.event, r.available, r.expires, r.independent_ps)
            )
            and (r.source, r.epoch, r.event) == (tsf.source, tsf.epoch, tsf.event)
            and r.available <= at < r.expires,
            "incompatible provenance or validity",
        )
        names: set[str] = set()
        for name, value in r.terms:
            require(
                type(name) is str
                and bool(name.strip())
                and type(value) is int
                and name not in names,
                "invalid uncertainty component",
            )
            names.add(name)
            coefficients[name] += sign * value
    radius = sum(r.independent_ps for r, _, _ in readings) + sum(
        abs(v) for v in coefficients.values()
    )
    center = sum(sign * r.value for r, sign, _ in readings)
    return center - radius, center + radius


def paired_windows(t: Span, s: Span, request: int, ready: int) -> dict:
    """Generated independent sample brackets in ps. Positive means later TSF."""
    require(
        len(t) == len(s) == 2
        and all(number(v) for v in (*t, *s, request, ready))
        and request <= ready
        and 0 <= t[0] <= t[1] <= ready
        and 0 <= s[0] <= s[1] <= ready,
        "physical window",
    )
    lo, hi = t[0] - s[1], t[1] - s[0]
    fresh = min(t[0], s[0]) >= request
    return dict(
        skew_ps=[lo, hi],
        fresh_window=fresh,
        zero_possible=lo <= 0 <= hi,
        fits_us={str(k): fresh and max(abs(lo), abs(hi)) <= k * PS for k in (1, 5, 25)},
        atomic_established=False,
    )


def mechanisms() -> dict:
    """Five generated histories. T(u) = u + origin. Time here is integer us."""
    result: dict[str, dict] = {}
    for name, t, s, origin in (
        ("shared", 100, 100, 20),
        ("tsf_first", 92, 100, 28),
        ("tsf_last", 108, 100, 12),
        ("cached", 70, 70, 50),
    ):
        # Absolute origins are unknown. A cached pair also has an earlier S epoch.
        soc_origin = 30 if name == "cached" else 0
        result[name] = dict(
            words=[t + origin, s + soc_origin],
            instrument=paired_windows(
                (t * PS, t * PS), (s * PS, s * PS), 80 * PS, 130 * PS
            ),
        )
    # No second physical read. A projected TSF must not receive a read bracket.
    result["calculated"] = dict(words=[100 + 20, 100], instrument=None)
    return result
