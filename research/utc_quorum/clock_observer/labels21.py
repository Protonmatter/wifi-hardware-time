"""B14.21B. Conditional station labels, integer target ticks and half-tick placements."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import groupby, pairwise
from math import isqrt

from .clock_closure import number
from .current_projection import HZ, US
from .joint_replay import Window, windows
from .station_handoff import require
from .validation18 import Stream

TTL = 3 * HZ
LAGS = (0, 2_030_001, 5_000_000, 7_500_000, HZ, 12_500_000, 2 * HZ)
METHODS = ("single", "intersection", "ordinary", "capped")
LIMITS = (100, 250, 500)
Span = tuple[int, int]  # half-open, in 10 MHz ticks
Poly = tuple[int, int, int, int]  # (a*x*x + b*x + c)/d in ps


@dataclass(frozen=True)
class Anchor:
    lo: int
    hi: int
    word: int

    def __post_init__(self) -> None:
        require(
            all(number(v) for v in (self.lo, self.hi, self.word))
            and self.lo <= self.hi,
            "invalid anchor",
        )


def _cone(a: Anchor, x: int, j: int) -> tuple[int, int]:
    """Closed signed projection in ps. Nominal 50,000 ps per half tick ±10 ps."""
    u, v = 2 * x - a.hi, 2 * x - a.lo
    return (
        (a.word - j) * US + 50000 * u - 10 * abs(u),
        (a.word + 1 + j) * US + 50000 * v + 10 * abs(v),
    )


def _chord(a: Anchor, b: Anchor, j: int, capped: bool) -> tuple[Poly, Poly]:
    """Uncertain interpolation weights and outward, cap-aware curvature allowance."""
    d = b.lo - a.hi
    require(d > 0, "unordered chord")
    # C(dmin) converted to ps per squared half tick.
    n, m = (20 * d - 100_000_000, d * d) if capped and d > HZ else (1, 1_000_000)

    def edge(first: int, last: int, sign: int, base: int) -> Poly:
        # Endpoints of the weight and of the product need not co-occur.
        g = last - first
        slope = (b.word - a.word) * US
        z = sign * n * g
        return (
            -4 * z,
            2 * (m * slope + z * (a.lo + b.hi)),
            m * (base * US * g - slope * first) - z * a.lo * b.hi,
            m * g,
        )

    # Over a very short gap a phase change can reverse the raw increment.
    if b.word < a.word:
        return edge(a.lo, b.lo, -1, a.word - j), edge(a.hi, b.hi, 1, a.word + 1 + j)
    return edge(a.hi, b.hi, -1, a.word - j), edge(a.lo, b.lo, 1, a.word + 1 + j)


def _value(p: Poly, x: int) -> F:
    a, b, c, d = p
    return F((a * x + b) * x + c, d)


def interval(
    anchors: tuple[Anchor, ...], x: int, method: str, j: int | None = 25
) -> tuple[F, F] | None:
    """Exact outer endpoints in µs, given one eligible ordered same-epoch set."""
    require(
        number(x)
        and method in METHODS
        and (j is None or number(j))
        and all(isinstance(a, Anchor) for a in anchors)
        and all(a.hi < b.lo for a, b in pairwise(anchors)),
        "label input",
    )
    if not anchors or j is None:
        return None
    pairs = [_cone(a, x, j) for a in anchors]
    if method == "single":
        left, right = min(pairs, key=lambda p: p[1] - p[0])
        return F(left, US), F(right, US)
    lo = F(max(p[0] for p in pairs))
    hi = F(min(p[1] for p in pairs))
    if method in METHODS[2:]:
        for a, b in pairwise(anchors):
            if a.hi <= 2 * x <= b.lo:
                low, high = _chord(a, b, j, method == "capped")
                lo, hi = max(lo, _value(low, x)), min(hi, _value(high, x))
    return (lo / US, hi / US) if lo <= hi else None


def _below(p: Poly, limit: int, left: int, right: int) -> Iterator[Span]:
    """Exact runs where a concave polynomial is strictly below limit in ps."""
    a, b, c, d = p
    c -= limit * d
    if left >= right:
        return
    if a == 0:
        if b > 0:
            right = min(right, -(c // b))
        elif b < 0:
            left = max(left, c // (-b) + 1)
        elif c >= 0:
            return
        if left < right:
            yield left, right
        return
    # The complementary central run includes equality. Complete the square
    # using integers, so a vertex between two target ticks cannot round in.
    if a > 0 or d <= 0:
        raise ArithmeticError("curvature")
    disc = b * b - 4 * a * c
    if disc < 0:
        yield left, right
        return
    root = isqrt(disc)
    start, stop = -((root - b) // (-2 * a)), (b + root) // (-2 * a) + 1
    if left < start:
        yield left, min(right, start)
    if stop < right:
        yield max(left, stop), right


def _subtract(p: Poly, q: Poly) -> Poly:
    a, b, c, d = p
    e, f, g, h = q
    return a * h - e * d, b * h - f * d, c * h - g * d, d * h


def _line(a: Anchor, j: int, upper: bool, side: int) -> Poly:
    word, edge, sign = (a.word + 1 + j, a.lo, 1) if upper else (a.word - j, a.hi, -1)
    rate = 50000 + side * sign * 10
    return 0, 2 * rate, word * US - edge * rate, 1


def _differences(
    anchors: tuple[Anchor, ...], j: int, capped: bool, start: int, stop: int
) -> Iterator[tuple[Poly, int, int]]:
    """Chord vs itself and every active cone, only inside a sure bracket."""
    for a, b in pairwise(anchors):
        lo, hi = max(start, (a.hi + 1) // 2), min(stop, b.lo // 2 + 1)
        if lo >= hi:
            continue
        lower, upper = _chord(a, b, j, capped)
        yield _subtract(upper, lower), lo, hi
        for anchor in anchors:
            # Ordered brackets put the entire chord on one side of each
            # anchor. At an exact shared endpoint both affine pieces agree.
            side = 1 if anchor.hi <= a.hi else -1
            up = _line(anchor, j, True, side)
            down = _line(anchor, j, False, side)
            yield _subtract(up, lower), lo, hi
            yield _subtract(upper, down), lo, hi


def _merge(parts: list[Span]) -> list[Span]:
    result: list[Span] = []
    for a, b in sorted(parts):
        if result and a <= result[-1][1]:
            if b > result[-1][1]:
                result[-1] = result[-1][0], b
        else:
            result.append((a, b))
    return result


def _valid(parts: list[Span], bad: list[Span]) -> list[Span]:
    spans = _merge(parts)
    for a, b in bad:
        kept = []
        for x, y in spans:
            if x < a:
                kept.append((x, min(a, y)))
            if y > b:
                kept.append((max(b, x), y))
        spans = kept
    return spans


def runs(
    anchors: tuple[Anchor, ...], start: int, stop: int, j: int, limits: tuple[int, ...]
) -> dict[str, dict[int, list[Span]]]:
    """Union all upper-minus-lower tests, then remove every negative-width run."""
    require(
        number(start)
        and number(stop)
        and start < stop
        and number(j)
        and bool(limits)
        and all(number(r) and r > 0 for r in limits)
        and len(set(limits)) == len(limits)
        and all(isinstance(a, Anchor) for a in anchors)
        and all(a.hi < b.lo for a, b in pairwise(anchors)),
        "runs",
    )
    levels = (0, *limits)
    caps = [(r, (2 * r - 1) * US if r else 0) for r in levels]
    own: dict[int, list[Span]] = {r: [] for r in levels}
    cones: dict[int, list[Span]] = {r: [] for r in levels}
    for a in anchors:
        for b in anchors:
            # U_a - L_b is an offset plus 10 times the sum of distances
            # from 2*x to two half-tick positions. Its sublevel is an interval.
            i, k = sorted((a.lo, b.hi))
            base = (a.word + 1 + 2 * j - b.word) * US + 50000 * (b.hi - a.lo)
            for r, cap in caps:
                reach = (cap - base - 1) // 10
                if reach < k - i:
                    continue
                lo, hi = (
                    max(start, -((reach - i - k) // 4)),
                    min(stop, (reach + i + k) // 4 + 1),
                )
                if lo < hi:
                    cones[r].append((lo, hi))
                    if a is b:
                        own[r].append((lo, hi))
    result = {
        "single": {r: _merge(parts) for r, parts in own.items()},
        "intersection": {r: _merge(parts) for r, parts in cones.items()},
    }
    for method in METHODS[2:]:
        parts_by_limit = {r: result["intersection"][r].copy() for r in levels}
        for p, lo, hi in _differences(anchors, j, method == "capped", start, stop):
            for r, cap in caps:
                parts_by_limit[r].extend(_below(p, cap, lo, hi))
        result[method] = {r: _merge(parts) for r, parts in parts_by_limit.items()}
    for method_runs in result.values():
        if method_runs[0]:
            for r in limits:
                method_runs[r] = _valid(method_runs[r], method_runs[0])
    return result


@dataclass(frozen=True)
class Design:
    nominal: bool = False
    placement: int | None = None
    phase: int = 25
    delay: int = 0
    confirm: bool = False

    def __post_init__(self) -> None:
        require(
            type(self.nominal) is bool
            and type(self.confirm) is bool
            and (self.placement is None or self.nominal and number(self.placement))
            and number(self.phase)
            and number(self.delay),
            "design",
        )


def _anchor(w: Window, origin: int, model: Design) -> Anchor:
    p = w.p
    center = p.lo + p.hi
    word = (center - 2 * origin) // 20 if model.nominal else p.tsf
    if model.placement is None:
        return Anchor(2 * p.lo, 2 * p.hi, word)
    half = 20 * model.placement
    require(half <= p.hi - p.lo, "not a refinement")
    return Anchor(center - half, center + half, word)


def _slices(
    rows: list[Window], origin: int, model: Design
) -> Iterator[tuple[int, int, tuple[Anchor, ...]]]:
    """Issue-time slices. A start is one tick after confirmation plus delay."""
    changes: dict[int, list[tuple[int, Anchor | None]]] = {}
    for i, w in enumerate(rows):
        k = i + int(model.confirm)
        if k == len(rows):
            break
        begin = rows[k].q + model.delay + 1
        end = min(w.p.lo + TTL, rows[-1].stop)
        if begin < end:
            changes.setdefault(begin, []).append((i, _anchor(w, origin, model)))
            changes.setdefault(end, []).append((i, None))
    active: dict[int, Anchor] = {}
    for begin, end in pairwise(sorted(changes)):
        for index, anchor in changes[begin]:
            if anchor is None:
                del active[index]
            else:
                active[index] = anchor
        if active:
            yield begin, end, tuple(active.values())


@dataclass
class _Count:
    last: int
    total: int = 0
    longest: int = 0

    def add(self, spans: list[Span], lo: int, hi: int) -> None:
        for x, y in spans:
            a, b = max(lo, x), min(hi, y)
            if a < b:
                self.total += b - a
                self.longest = max(self.longest, a - self.last)
                self.last = b


def score(
    s: Stream,
    model: Design = Design(),
    lags: tuple[int, ...] = LAGS,
    limits: tuple[int, ...] = LIMITS,
) -> list[dict]:
    require(
        isinstance(s, Stream)
        and isinstance(model, Design)
        and bool(lags)
        and all(number(t) for t in lags)
        and bool(limits)
        and all(number(r) and r > 0 for r in limits)
        and len(set(lags)) == len(lags)
        and len(set(limits)) == len(limits),
        "score",
    )
    levels = (0, *limits)
    counts = {
        lag: {name: {r: _Count(s.start) for r in levels} for name in METHODS}
        for lag in lags
    }
    supported = dict.fromkeys(lags, 0)
    exposed = dict.fromkeys(lags, 0)
    total = s.end - s.start
    rows = windows(s.start, s.end, s.events)
    last = s.start
    for _, group in groupby(rows, key=lambda w: w.epoch):
        block = list(group)
        first = max(block[0].p.hi, last)
        last = block[-1].stop
        for lag in lags:
            supported[lag] += max(0, last - lag - first)
        for begin, end, anchors in _slices(block, s.start, model):
            clips = [
                (lag, max(first, begin - lag), end - lag)
                for lag in lags
                if first < end - lag
            ]
            if not clips:
                continue
            spans = runs(
                anchors,
                min(c[1] for c in clips),
                max(c[2] for c in clips),
                model.phase,
                limits,
            )
            for lag, a, b in clips:
                exposed[lag] += b - a
                for name, ranges in spans.items():
                    record = counts[lag][name]
                    for r, parts in ranges.items():
                        if parts:
                            record[r].add(parts, a, b)

    results = []
    for lag, stats in counts.items():
        tail = min(total, lag)
        methods: dict[str, dict] = {}
        for name, levels_for_method in stats.items():
            failures = levels_for_method[0].total
            methods[name] = {}
            for r in limits:
                c = levels_for_method[r]
                broad = exposed[lag] - failures - c.total
                if broad < 0 or not exposed[lag] <= supported[lag] <= total - tail:
                    raise ArithmeticError("accounting")
                methods[name][str(r)] = dict(
                    credited=c.total,
                    longest=max(c.longest, s.end - c.last),
                    contradiction=failures,
                    too_wide=broad,
                    target=failures == 0 and 200 * c.total >= 199 * total,
                )
        results.append(
            dict(
                lag_ticks=lag,
                ticks=total,
                tail=tail,
                unsupported=total - tail - supported[lag],
                unverified=supported[lag] - exposed[lag],
                exposed=exposed[lag],
                methods=methods,
            )
        )
    return results


def study(stream: Stream) -> dict:
    designs = {
        "observed": Design(),
        "nominal": Design(True),
        "p10": Design(True, 10),
        "p25": Design(True, 25),
        "p10_j5": Design(True, 10, 5),
        "p10_j0": Design(True, 10, 0),
        "p10_delay": Design(True, 10, delay=250_000),
        "p10_confirm": Design(True, 10, confirm=True),
    }
    return {
        key: score(
            stream, model, limits=LIMITS if key in ("observed", "p10") else (100,)
        )
        for key, model in designs.items()
    }
