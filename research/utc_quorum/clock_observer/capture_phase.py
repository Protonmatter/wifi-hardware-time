"""Offline host latency and changes in command-to-capture placement, B14.4B."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction as F
from math import ceil, floor
from typing import Sequence

from . import soc_clock as sc
from .application import number, require

TICK = 100_000  # ps per QPC tick
NAMES = (
    "width",
    "submit",
    "delivery",
    "io",
    "previous",
    "counter",
    "innovation",
    "beacon",
)
FIXED = ("command", "midpoint", "report")
Weights = dict[str, F]


@dataclass(frozen=True)
class Timing:
    tag: sc.Tag
    completed: int
    controller: int
    receipt: int
    delay: int
    processed: int

    @property
    def available(self) -> int:
        return max(self.tag.ready, self.processed)

    @property
    def width(self) -> int:
        return self.tag.hi - self.tag.command


def validate(rows: Sequence[Timing]) -> None:
    sc.validate([r.tag for r in rows])
    for i, t in enumerate(rows):
        r = t.tag
        require(
            all(
                number(n)
                for n in (t.completed, t.controller, t.receipt, t.delay, t.processed)
            )
            and r.lo <= t.completed <= t.controller <= t.processed
            and r.hi <= t.receipt <= t.delay
            and t.receipt <= t.processed
            and r.ready == max(r.hi + 1, t.delay, t.controller)
            and (not i or rows[i - 1].available < r.lo),
            "inconsistent host timing",
        )


def magnitudes(values: Sequence[int | F]) -> dict:
    """Nearest ranks of absolute ps, rounded up to whole ns."""
    v = sorted(abs(F(x)) for x in values)
    n = len(v)

    def pick(pct: int) -> int | None:
        return ceil(F(v[(n * pct - 1) // 100], 1000)) if n else None

    return dict(
        n=n,
        min_ns=ceil(F(v[0], 1000)) if n else None,
        median_ns=pick(50),
        p95_ns=pick(95),
        p99_ns=pick(99),
        max_ns=pick(100),
    )


def latencies(rows: Sequence[Timing]) -> dict:
    validate(rows)
    spans: dict[str, list[int]] = {}
    for t in rows:
        r = t.tag
        parts = dict(
            submit_to_command=r.command - r.lo,
            command_to_report=t.width,
            report_to_receipt=t.receipt - r.hi,
            receipt_to_delay=t.delay - t.receipt,
        )
        if sum(parts.values()) != t.delay - r.lo:
            raise ArithmeticError("serial path mismatch")
        parts.update(
            submit_to_report=r.hi - r.lo,
            submit_to_io=t.completed - r.lo,
            io_to_controller=t.controller - t.completed,
            submit_to_processing=t.processed - r.lo,
            submit_to_pair=r.ready - r.lo,
            submit_to_analysis=t.available - r.lo,
        )
        for k, v in parts.items():
            spans.setdefault(k, []).append(v * TICK)
    return dict(
        **{k: magnitudes(v) for k, v in spans.items()},
        report_before_completion=sum(t.tag.hi < t.completed for t in rows),
        delay_after_processing=sum(t.delay > t.processed for t in rows),
        analysis_after_pair=sum(t.processed > t.tag.ready for t in rows),
        narrow_command=sum(t.width < 1500 for t in rows),
        narrow_submit=sum(t.tag.hi - t.tag.lo < 1500 for t in rows),
        below_200_command=sum(t.width < 2000 for t in rows),
        below_200_submit=sum(t.tag.hi - t.tag.lo < 2000 for t in rows),
    )


@dataclass(frozen=True)
class Change:
    z: int
    allowance: int
    values: tuple[int, ...]
    cached: bool
    long: bool


def _target(a: sc.Tag, b: sc.Tag) -> int:
    return (b.soc - a.soc) * 1_000_038 - (b.command - a.command) * TICK


def triples(rows: Sequence[Timing], beacons: Sequence[tuple[int, int]]) -> list[Change]:
    """No absolute phase labels. The target uses SoC at the final report."""
    if len(rows) < 3:
        return []
    validate(rows)
    returns = [q for q, _ in beacons]
    require(
        all(number(q) and number(v) for q, v in beacons)
        and all(a < b for a, b in zip(returns, returns[1:])),
        "cache chronology",
    )
    result = []
    for a, b, c in zip(rows, rows[1:], rows[2:]):
        x, y, z = a.tag, b.tag, c.tag
        if z.seq - x.seq != 2 or max(y.lo - x.lo, z.lo - y.lo) > 3 * sc.HZ:
            continue
        # The LAST report's timing data can be used after delivery. All counter
        # and beacon predictors lag by one report, including the innovation.
        j = bisect_left(returns, y.lo) - 1
        cached = j >= 0
        phase = (y.tsf - beacons[j][1] + 51_200) % 102_400 - 51_200 if cached else 0
        dx = y.soc - x.soc
        features = (
            (c.width - b.width) * TICK,
            ((z.command - z.lo) - (y.command - y.lo)) * TICK,
            ((c.delay - z.hi) - (b.delay - y.hi)) * TICK,
            ((c.completed - z.lo) - (b.completed - y.lo)) * TICK,
            (b.width - a.width) * TICK,
            ((y.tsf - x.tsf) - dx) * 1_000_000,
            round(F(_target(x, y) * 1_000_000, dx)),
            phase * 1_000_000,
        )
        result.append(
            Change(
                _target(y, z),
                z.soc - y.soc + 1_000_039 + TICK,
                features,
                cached,
                c.width > min(a.width, b.width) + 1000,
            )
        )
    return result


def partition(
    rows: Sequence[Timing], beacons: Sequence[tuple[int, int]]
) -> tuple[list[Change], list[Change]]:
    validate(rows)
    half = len(rows) // 2
    return triples(rows[:half], beacons), triples(rows[half:], beacons)


def consistency(rows: Sequence[Change]) -> dict:
    """All fixed fractions consistent with the individual lag changes."""
    lo, hi = F(0), F(1)
    informative = 0
    for r in rows:
        w = r.values[0]
        if not w:
            if abs(r.z) > r.allowance:
                lo, hi = F(1), F(0)
            continue
        informative += 1
        a, b = sorted((F(r.z - r.allowance, w), F(r.z + r.allowance, w)))
        lo, hi = max(lo, a), min(hi, b)
    return dict(
        informative=informative,
        feasible=bool(rows) and lo <= hi,
        low_ppm=floor(lo * 10**6) if rows and lo <= hi else None,
        high_ppm=ceil(hi * 10**6) if rows and lo <= hi else None,
    )


def ridge(rows: Sequence[Change], names: Sequence[str]) -> Weights:
    """Exact ridge on columns normalized to unit length, rescaled to raw units."""
    require(
        bool(rows) and len(set(names)) == len(names) and set(names) <= set(NAMES),
        "invalid design columns",
    )
    cols = {name: [r.values[NAMES.index(name)] for r in rows] for name in names}
    cols = {k: v for k, v in cols.items() if any(v)}
    target = [r.z for r in rows]
    matrix = []
    for i, x in enumerate(cols.values()):
        row = [
            F(sum(a * b for a, b in zip(x, y, strict=True)))
            for y in [*cols.values(), target]
        ]
        row[i] *= F(101, 100)
        matrix.append(row)
    for i, row in enumerate(matrix):
        pivot = row[i]
        if pivot <= 0:
            raise ArithmeticError("invalid regularized matrix")
        row[:] = [v / pivot for v in row]
        for j, other in enumerate(matrix):
            if i != j:
                other[:] = [a - other[i] * b for a, b in zip(other, row, strict=True)]
    return {k: row[-1] for k, row in zip(cols, matrix, strict=True)}


def learn(rows: Sequence[Change]) -> dict[str, Weights]:
    require(bool(rows), "no training changes")
    den = sum(r.values[0] ** 2 for r in rows)
    models = {name: {"width": F(i, 2)} for i, name in enumerate(FIXED)}
    if den:
        value = F(sum(r.values[0] * r.z for r in rows), den)
        models["fraction"] = {"width": max(F(0), min(F(1), value))}
    for name, names in (
        ("ridge_width", NAMES[:1]),
        ("ridge_submit", NAMES[:2]),
        ("all", NAMES),
    ):
        if fit := ridge(rows, names):
            models[name] = fit
    for drop in NAMES:
        if fit := ridge(rows, [k for k in NAMES if k != drop]):
            models["omit_" + drop] = fit
    return models


def evaluate(models: dict[str, Weights], rows: Sequence[Change]) -> dict:
    require(bool(rows) and set(FIXED) <= models.keys(), "incomplete comparison")
    predictions = {}
    for name, w in models.items():
        # Unrounded errors drive all decision comparisons.
        terms = [(NAMES.index(k), v) for k, v in w.items()]
        predictions[name] = [
            abs(r.z - sum((v * r.values[j] for j, v in terms), F(0))) for r in rows
        ]
    upper = {
        k: [err + r.allowance for err, r in zip(v, rows, strict=True)]
        for k, v in predictions.items()
    }
    rank = (95 * len(rows) - 1) // 100
    best = min(FIXED, key=lambda k: (sorted(upper[k])[rank], max(upper[k]), k))
    ref = upper[best]
    methods = {}
    for key, v in upper.items():
        wins = sum(a < b for a, b in zip(v, ref))
        ties = sum(a == b for a, b in zip(v, ref))
        methods[key] = dict(
            point=magnitudes(predictions[key]),
            upper=magnitudes(v),
            long=magnitudes([a for a, r in zip(v, rows) if r.long]),
            ordinary=magnitudes([a for a, r in zip(v, rows) if not r.long]),
            wins=wins,
            ties=ties,
            losses=len(v) - wins - ties,
            advance=key not in FIXED
            and sorted(v)[rank] * 10 <= sorted(ref)[rank] * 9
            and max(v) <= max(ref),
        )
    return dict(
        scored=len(rows),
        cached=sum(r.cached for r in rows),
        best_fixed=best,
        necessary_fraction=consistency(rows),
        methods=methods,
    )
