"""B3.1 diagnostics. Availability-time prediction and separate offline reconstruction."""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import logging
import math
from pathlib import Path
import sys
from typing import Sequence

from verification.transition_trial import Query, SECONDS, design

from .capture import encode, sha, write_once
from .model import Model, NS, SCALE, Observation
from .native import _rank
from .piecewise import fit, intersect, wall_band
from .transition_evidence import Series, load_trial, post

VERSION = "wht/transition-comparison-v1"
MAX_GAP = 20_000_000
MAX_QUERY = 5_000_000


def asof(start: Observation, events: Sequence[Query], target2: int) -> tuple[F, F]:
    """Predict elapsed wall ns, then return the final slope. Input is chronological.

    The starting read anchors the clock once its own adjustment has returned.
    A later ratio is applied only from its return. Never use the target wall
    value, a later correction or the reconstructed switch time.
    """
    initial = post(start).rate
    if initial is None or target2 < 2 * start.available:
        raise ValueError("anchor unavailable")
    rate = initial
    when = start.q2
    last = start.available
    elapsed = F(0)
    for event in events:
        if 2 * event.available > target2:
            break
        updated = event.rate
        if updated is None or not last <= event.begin <= event.available or event.available - last > NS:
            raise ValueError("unusable rate history")
        last = event.available
        if updated != rate:
            elapsed += rate * (2 * last - when) / 2
            when = 2 * last
            rate = updated
    if target2 - 2 * last > 2 * NS:
        raise ValueError("expired rate")
    return elapsed + rate * (target2 - when) / 2, rate


def _score(start: Observation, end: Observation, events: list[Query]) -> dict:
    elapsed, last = asof(start, events, end.q2)
    r = (end.best[2] - start.best[2] - elapsed) * SCALE
    width = start.ratio * start.half_fs + last * end.half_fs
    return dict(residual_fs=round(r), low_fs=math.floor(r - width), high_fs=math.ceil(r + width))


def _segment(series: Series, index: dict[int, int], first: int, count: int) -> tuple[int | None, str]:
    i = index.get(first)
    if i is None or index.get(first + count) != i + count:
        return None, "missing_slot"
    pts = series.record.points[i : i + count + 1]
    if any(p.state == "invalid" for p in pts):
        return None, "invalid_observation"
    if pts[0].epoch != pts[-1].epoch:
        return None, "epoch_break"
    return i, ""


def _quality(events: list[Query]) -> str:
    if any(q.rate is None or q.available - q.begin > MAX_QUERY for q in events):
        return "invalid_query"
    if any(b.available - a.available > MAX_GAP for a, b in zip(events, events[1:])):
        return "query_gap"
    return ""


def _second(series: Series, index: dict[int, int], k: int) -> dict:
    i, reason = _segment(series, index, k * 4, 4)
    item: dict = dict(second=k, reason=reason)
    if i is None:
        return item
    rows = series.record.rows[i : i + 5]
    batches = series.before[i : i + 5]
    start, end = rows[0], rows[-1]
    if abs(end.q2 - start.q2 - 2 * NS) > NS // 10:
        return dict(item, reason="horizon")
    reference = Model()
    for row in rows:
        point = reference.push(row)
    item["reference_fs"] = point.residual_fs
    sparse = [post(r) for r in rows[1:-1]]
    dense = []
    for step, batch in enumerate(batches[1:], 1):
        dense.extend(batch)
        if step < 4:
            dense.append(post(rows[step]))
    # Eligibility is checked separately from the predictions. The final
    # post-read is only an integrity check on the last wall group.
    if any(b[-1].rate != r.ratio for b, r in zip(batches, rows, strict=True)):
        return dict(item, reason="guard_disagreement")
    reason = _quality([batches[0][-1], post(start), *dense, post(end)])
    if reason or end.best[1] - dense[-1].available > MAX_GAP:
        return dict(item, reason=reason or "query_gap")
    return dict(item, sparse=_score(start, end, sparse), fast=_score(start, end, dense))


def _witness(series: Series, i: int) -> dict:
    """Use only extra queries for the comparison interval, independent of the fit."""
    a, b = series.record.rows[i - 1 : i + 1]
    data = [series.before[i - 1][-1], *series.before[i]]
    reason = _quality(data)
    if reason:
        return dict(status=reason)
    if data[0].rate != a.ratio or data[-1].rate != b.ratio:
        return dict(status="guard_disagreement")
    changes = [(p, q) for p, q in zip(data, data[1:]) if p.rate != q.rate]
    if a.ratio == b.ratio:
        return dict(status="hidden_excursion" if changes else "stable")
    if len(changes) != 1:
        return dict(status="multiple_changes")
    left, right = changes[0]
    # Lag in ns before the first sparse return carrying the new rate.
    return dict(status="comparable", lag_ns=[b.available - right.available, b.available - left.begin])


def _span(series: Series, index: dict[int, int], k: int) -> dict:
    i, reason = _segment(series, index, k * 40, 40)
    if i is None:
        return dict(span=k, reason=reason)
    rows = series.record.rows[i : i + 41]
    masked = set(range(2, 41, 4))
    switches = [n for n in range(1, 41) if rows[n].ratio != rows[n - 1].ratio]
    # Fit before consulting the additional query sequence.
    fits = [(eps, fit(rows, eps), fit(rows, eps, omit=masked)) for eps in (0, 100)]
    evidence = {n: _witness(series, i + n) for n in range(1, 41)}
    summary = dict(Counter(v["status"] for v in evidence.values()))
    results = []
    for eps, full, held in fits:
        checks = []
        if held.status == "feasible":
            for j in sorted(masked):
                lo, hi = intersect(held.intercepts[j], wall_band(rows[j], rows[0], eps))
                checks.append(lo <= hi)
        changes = []
        if full.status == "feasible":
            for j, (lo, hi) in full.switches.items():
                witness = evidence[j]
                low, high = rows[j].available - hi, rows[j].available - lo
                width = hi - lo
                gap = rows[j].reads[0][0] - rows[j - 1].available
                overlap = None
                if witness["status"] == "comparable":
                    a, b = witness["lag_ns"]
                    overlap = low <= b and high >= a
                changes.append(
                    dict(
                        group=j,
                        lag_ns=[math.floor(low), math.ceil(high)],
                        width_ns=math.ceil(width),
                        gap_ns=gap,
                        narrowed=width < gap,
                        witness=witness,
                        overlap=overlap,
                    )
                )
        results.append(
            dict(
                epsilon_ns=eps,
                status=full.status,
                masked_status=held.status,
                held_out=checks,
                changes=changes,
            )
        )
    return dict(span=k, reason="", sparse_switches=len(switches), witness=summary, fits=results)


def _summarize(items: list[dict]) -> dict:
    valid = [s for s in items if not s["reason"]]
    result = dict(
        scheduled=len(items),
        eligible=len(valid),
        excluded=dict(Counter(s["reason"] for s in items if s["reason"])),
        reference_p95_fs=_rank([abs(s["reference_fs"]) for s in valid]),
    )
    for name in ("sparse", "fast"):
        values = [abs(s[name]["residual_fs"]) for s in valid]
        result[name] = dict(
            p95_fs=_rank(values),
            peak_fs=max(values, default=None),
            excludes_zero=sum(s[name]["low_fs"] > 0 or s[name]["high_fs"] < 0 for s in valid),
        )
    delta = [abs(s["fast"]["residual_fs"]) - abs(s["sparse"]["residual_fs"]) for s in valid]
    result.update(smaller=sum(d < 0 for d in delta), equal=delta.count(0), larger=sum(d > 0 for d in delta))
    return result


def _reconstruction(spans: list[dict]) -> dict:
    valid = [s for s in spans if not s["reason"]]
    stats = []
    for j in (0, 1):
        cases = [s["fits"][j] for s in valid]
        checks = [ok for c in cases for ok in c["held_out"]]
        edges = [e for c in cases for e in c["changes"]]
        compared = [e for e in edges if e["overlap"] is not None]
        widths = [e["width_ns"] for e in edges]
        witness = [e["witness"]["lag_ns"] for e in compared]
        stats.append(
            dict(
                epsilon_ns=j * 100,
                statuses=dict(Counter(c["status"] for c in cases)),
                masked_statuses=dict(Counter(c["masked_status"] for c in cases)),
                held_checked=len(checks),
                held_compatible=sum(checks),
                held_unavailable=10 * len(spans) - len(checks),
                projected=len(edges),
                narrowed=sum(e["narrowed"] for e in edges),
                median_width_ns=_rank(widths, 50),
                p95_width_ns=_rank(widths),
                comparable=len(compared),
                overlap=sum(e["overlap"] for e in compared),
                median_witness_ns=_rank([b - a for a, b in witness], 50),
                p95_witness_ns=_rank([b - a for a, b in witness]),
            )
        )
    return dict(
        scheduled=len(spans),
        eligible=len(valid),
        sparse_switches=sum(s["sparse_switches"] for s in valid),
        witness=dict(sum((Counter(s["witness"]) for s in valid), Counter())),
        fits=stats,
    )


def analyze(series: Series, spec: dict) -> dict:
    record = series.record
    lookup = {row.slot: i for i, row in enumerate(record.rows)}
    seconds = [_second(series, lookup, k) for k in range(SECONDS)]
    spans = [_span(series, lookup, k) for k in range(SECONDS // 10)]
    summary = _summarize(seconds)
    halves = [_summarize(seconds[:30]), _summarize(seconds[30:])]
    return dict(
        **spec,
        summary=summary,
        halves=halves,
        halves_usable=all(h["eligible"] >= 28 for h in halves),
        blocks=seconds,
        spans=spans,
        extra_queries=series.receipt["queries"],
        native=record.complete["summary"],
        worker=series.receipt["worker"] is not None,
        bracket_p95_ns=_rank([s.best[1] - s.best[0] for s in record.rows]),
        availability_p95_ns=_rank([s.available - s.best[0] for s in record.rows]),
    )


def decide(records: list[dict]) -> dict:
    sufficient = len(records) == 4 and all(r["summary"]["eligible"] >= 57 for r in records)
    pooled = _summarize([s for r in records for s in r["blocks"]])
    wins = sum(
        r["summary"]["eligible"] > 0 and r["summary"]["fast"]["p95_fs"] < r["summary"]["sparse"]["p95_fs"]
        for r in records
    )
    met = (
        sufficient
        and wins >= 3
        and pooled["fast"]["p95_fs"] < pooled["sparse"]["p95_fs"]
        and pooled["fast"]["peak_fs"] <= pooled["sparse"]["peak_fs"]
    )
    return dict(sufficient=sufficient, met=met, lower_p95_runs=wins, pooled=pooled)


def replay(folder: Path) -> dict:
    initial = sha((folder / "complete.json").read_bytes())
    plan = design()
    loaded = load_trial(folder)
    runs = [analyze(s, spec) for s, spec in zip(loaded, plan["runs"], strict=True)]
    decisions = {label: decide([r for r in runs if r["label"] == label]) for label in ("idle", "loaded")}
    if sha((folder / "complete.json").read_bytes()) != initial:
        raise ValueError("trial changed during replay")
    return dict(
        schema=VERSION,
        campaign_pass=False,
        utc_accuracy_ns=None,
        default_changed=False,
        trial_sha256=initial,
        plan_sha256=plan["plan_sha256"],
        analysis_sha256={
            name: sha(Path(__file__).with_name(name).read_bytes())
            for name in ("transitions.py", "transition_evidence.py", "piecewise.py", "native.py")
        },
        runs=runs,
        workloads=decisions,
        sufficient=all(d["sufficient"] for d in decisions.values()),
        met=all(d["met"] for d in decisions.values()),
        reconstruction=_reconstruction([span for r in runs for span in r["spans"]]),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = replay(args.recording)
        write_once(args.output, encode(result))
        sys.stdout.write(encode({k: result[k] for k in ("sufficient", "met", "campaign_pass")}).decode())
        return 0 if result["sufficient"] else 3
    except FileExistsError:
        logging.error("Choose a fresh report file")
    except (ValueError, TypeError, ArithmeticError, AttributeError, KeyError, IndexError, OSError) as exc:
        logging.error(
            "Cannot verify transition evidence (%s). Check all digests and receipts.", type(exc).__name__
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
