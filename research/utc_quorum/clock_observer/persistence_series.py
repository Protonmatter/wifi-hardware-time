"""Matched Windows forecasts using the B14.2 cohort cuts and uncertainty."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from typing import Sequence

from . import persistence as p, residual as r, residual_series as rs
from .application import CAP, require
from .capture import encode, sha
from .model import SCALE
from .stability import describe

MIN_PAIRS = 20
GATES = (5, 60)
LANES = ("open", "assisted")


@dataclass(frozen=True)
class Cut:
    adjustment: int
    laws: dict[str, p.Law]
    envelope: dict[str, int]
    direction: int
    switched: bool
    confirmed: bool


def _cuts(s: rs.Series, prior: dict[int, rs.Decision]) -> dict[int, Cut]:
    require(s.wall, "Windows observations only")
    cuts = {}
    width = 5 * s.stride
    for i, v in prior.items():
        # i provides the starting coordinate only. No observation at i or
        # after it is used to choose a rate or estimate its allowance.
        end = i - 1
        blocks = [
            s.span(k, k + width).signal for k in range(end - 6 * width, end, width)
        ]
        laws = p.models(blocks, v.fit.rolling, v.fit.adaptive)
        e = {
            q: max(r.FLOOR, *(b.discrepancy(q) for b in blocks))
            for q in sorted({law.slow for law in laws.values()})
        }
        cuts[i] = Cut(
            v.adjustment,
            laws,
            {k: e[law.slow] for k, law in laws.items()},
            p.direction(blocks[-1]),
            v.fit.switched,
            p.confirmed(blocks),
        )
    return cuts


def prepare(s: rs.Series) -> dict[int, Cut]:
    return _cuts(s, rs.prepare(s))


def persistence(past: int, future: int) -> str:
    if not past:
        return "past_unresolved"
    if not future:
        return "future_unresolved"
    return "same" if past == future else "reverse"


def compare(target: r.Span, cut: Cut, adjustment: int) -> dict[str, r.Score]:
    return {k: p.evaluate(target, law, adjustment) for k, law in cut.laws.items()}


def _summary(
    scores: list[r.Score], baseline: list[r.Score], budgets: list[int]
) -> dict:
    pairs: Counter[str] = Counter()
    both = capacity = contained = 0
    for x, b, charge in zip(scores, baseline, budgets, strict=True):
        delta = abs(x.exact) - abs(b.exact)
        pairs["wins" if delta < 0 else "losses" if delta > 0 else "ties"] += 1
        fits = r.START + charge <= CAP
        capacity += int(fits)
        contained += int(x.upper <= charge)
        both += int(fits and x.upper <= charge)
    return dict(
        point_ns=describe([x.point for x in scores]),
        upper_ns=describe([x.upper for x in scores]),
        paired={k: pairs[k] for k in ("wins", "ties", "losses")},
        at_2ppm=dict(Counter(x.state for x in scores)),
        within_cap=capacity,
        within_growth=contained,
        both=both,
    )


def horizon(s: rs.Series, cuts: dict[int, Cut], seconds: int) -> dict:
    counts: Counter[str] = Counter()
    trends: Counter[str] = Counter()
    worker: Counter[str] = Counter()
    switched = confirmed = 0
    elapsed = []
    charges: dict[str, list[int]] = {k: [] for k in p.METHODS}
    scores: dict[str, dict[str, list[r.Score]]] = {
        lane: {k: [] for k in p.METHODS} for lane in LANES
    }
    for i in range(0, s.count, s.step):
        j = i + s.stride * seconds
        if j >= s.count:
            counts["no_scheduled_end"] += 1
            continue
        if i not in cuts:
            counts["no_ready_fit"] += 1
            continue
        if not s.supports(i, j):
            counts["missing_or_crossed"] += 1
            continue
        counts["scored"] += 1
        x = cuts[i]
        y = s.span(i, j)
        if y.raw is None:
            raise ArithmeticError("missing raw wall target")
        observed = y.signal
        elapsed.append(r.up(observed.duration, SCALE))
        tag = s.readings[i].worker
        if tag is not None:
            worker["worker" if tag else "other"] += 1
        switched += int(x.switched)
        confirmed += int(x.confirmed)
        trends[persistence(x.direction, p.direction(observed))] += 1
        for k, law in x.laws.items():
            charges[k].append(p.growth(law, observed.duration, x.envelope[k]))
        for lane, target, base in (
            ("open", y.raw, x.adjustment),
            ("assisted", observed, 0),
        ):
            for k, score in compare(target, x, base).items():
                scores[lane][k].append(score)
    return dict(
        seconds=seconds,
        planned=sum(counts.values()),
        disposition=dict(counts),
        n=len(elapsed),
        elapsed_ceiling_ns=describe(elapsed),
        switched=switched,
        confirmed=confirmed,
        worker={k: worker[k] for k in ("worker", "other")} if worker else None,
        persistence={
            k: trends[k]
            for k in ("past_unresolved", "future_unresolved", "same", "reverse")
        },
        **{
            lane: {
                k: _summary(values, v["baseline"], charges[k])
                for k, values in v.items()
            }
            for lane, v in scores.items()
        },
    )


def run(s: rs.Series, expected: str | None = None) -> dict:
    require(s.wall, "Windows observations only")
    counts: Counter[str] = Counter()
    prior = rs.prepare(s, counts)
    old_digest = sha(encode([[i, asdict(v)] for i, v in prior.items()]))
    require(expected is None or expected == old_digest, "B14.2 decisions differ")
    cuts = _cuts(s, prior)
    ages = {}
    for k in p.METHODS:
        first = [p.deadline(v.laws[k], r.START, v.envelope[k]) for v in cuts.values()]
        ages[k] = dict(
            first_invalid_ns=describe(first),
            last_valid_ns=describe([x - 1 for x in first]),
        )
    return dict(
        slots=s.count,
        observations=len(s.readings),
        ready=len(cuts),
        cut_counts=dict(counts),
        previous_digest=old_digest,
        decisions_sha256=sha(encode([[i, asdict(v)] for i, v in cuts.items()])),
        ages=ages,
        horizons=[horizon(s, cuts, h) for h in r.HORIZONS],
    )


def beats(candidate: dict, baseline: dict) -> bool:
    a, b = candidate["point_ns"], baseline["point_ns"]
    require(a["n"] == b["n"], "unmatched decision cell")
    paired = candidate["paired"]
    return bool(
        a["n"] >= MIN_PAIRS
        and a["abs_p95"] < b["abs_p95"]
        and candidate["upper_ns"]["abs_p95"] <= baseline["upper_ns"]["abs_p95"]
        and a["abs_max"] <= b["abs_max"]
        and paired["wins"] > paired["losses"]
    )


def screening(records: Sequence[dict], lane: str) -> dict:
    require(bool(records) and lane in LANES, "missing comparison")
    cells = [
        (row["id"], h)
        for row in records
        for h in row["horizons"]
        if h["seconds"] in GATES
    ]
    require(
        len(cells) == len(records) * len(GATES)
        and len({(name, h["seconds"]) for name, h in cells}) == len(cells),
        "incomplete comparison roster",
    )
    unsupported = [f"{name}/{h['seconds']}" for name, h in cells if h["n"] < MIN_PAIRS]
    methods = {}
    for k in p.CANDIDATES:
        passed = [
            f"{name}/{h['seconds']}"
            for name, h in cells
            if beats(h[lane][k], h[lane]["baseline"])
        ]
        worst = max(
            (h[lane][k]["point_ns"]["abs_p95"] for _, h in cells if h["n"]),
            default=None,
        )
        methods[k] = dict(
            passed=passed,
            worst_p95_ns=worst,
            qualifies=not unsupported and len(passed) == len(cells),
        )
    return dict(cells=len(cells), unsupported=unsupported, methods=methods)


def select(screen: dict) -> str:
    candidates = [
        (v["worst_p95_ns"], k) for k, v in screen["methods"].items() if v["qualifies"]
    ]
    return min(candidates)[1] if candidates else "baseline"
