"""Supplementary, retrospective B5 check of the local rate and placement assumptions."""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import logging
import math
from pathlib import Path
import sys

from clock_observer.budget import RATE_PPM, placement, usable
from clock_observer.budget_evidence import Trace, load_trial
from clock_observer.capture import encode, sha, write_once
from clock_observer.model import SCALE
from clock_observer.transitions import asof
from verification.budget_trial import POLICIES


def pairs(t: Trace) -> list[dict]:
    """Distance between possible wall times. Overlap alone cannot validate the model."""
    record = t.arm.native
    positions = {row.slot: i for i, row in enumerate(record.rows)}
    data = []
    for s in range(record.plan["count"] - 1):
        item: dict = dict(bucket="missing")
        data.append(item)
        if s not in positions or s + 1 not in positions:
            continue
        i = positions[s]
        p, q = record.points[i : i + 2]
        if p.epoch != q.epoch or "invalid" in (p.state, q.state):
            item["bucket"] = "epoch"
            continue
        a, b = record.rows[i : i + 2]
        j, k = t.posts[i : i + 2]
        calls = t.events[j - 1 : k + 1]
        if not all(map(usable, calls)):
            item["bucket"] = "invalid"
            continue
        if (
            calls[0].rate != a.ratio
            or calls[-2].rate != b.ratio
            or calls[1].rate != a.ratio
            or calls[-1].rate != b.ratio
        ):
            item["bucket"] = "guard"
            continue
        x, y = placement(a), placement(b)
        if x is None or y is None:
            item["bucket"] = "placement"
            continue
        # Bracket a change by the beginning of the old query and the end
        # of the new one. Sum signed extrema, allowing conservative overlap
        # among adjacent brackets. Keep both post reads out of the update list.
        history = calls[2:-1]
        low = high = F(0)
        breached = False
        for old, new in zip(calls[1:-2], history, strict=True):
            delta = F(new.nominal, new.adjusted) - F(old.nominal, old.adjusted)
            if abs(delta) * 10**6 > RATE_PPM:
                breached = True
                break
            if delta:
                early = delta * (new.available - old.begin)
                low += min(F(0), early)
                high += max(F(0), early)
        if breached:
            item["bucket"] = "rate_breach"
            continue
        movement = asof(a, history, b.q2)[0]
        shift = b.best[2] - a.best[2] - movement
        gap = max(F(0), shift + y[0] - x[1] - high, x[0] + low - shift - y[1])
        item.update(
            bucket="transition" if low or high else "stable",
            gap_fs=math.ceil(gap * SCALE),
        )
    return data


def summarize(rows: list[dict]) -> dict:
    result: dict = dict(
        scheduled=len(rows),
        declined=dict(Counter(x["bucket"] for x in rows if "gap_fs" not in x)),
    )
    for key in ("stable", "transition"):
        values = [v["gap_fs"] for v in rows if v["bucket"] == key]
        result[key] = dict(
            pairs=len(values),
            disjoint=sum(x > 0 for x in values),
            max_gap_fs=max(values, default=None),
        )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        seal = sha((args.trial / "complete.json").read_bytes())
        traces = load_trial(args.trial)
        results = {
            (t.arm.native.plan["label"], t.arm.name, t.arm.receipt["index"]): pairs(t)
            for t in traces
        }
        groups = {
            label: {
                mode: summarize(
                    [
                        v
                        for (w, m, _), rows in results.items()
                        if (w, m) == (label, mode)
                        for v in rows
                    ]
                )
                for mode in POLICIES
            }
            for label in ("idle", "loaded")
        }
        total = summarize([v for rows in results.values() for v in rows])
        if sha((args.trial / "complete.json").read_bytes()) != seal:
            raise ValueError("changed trial")
        report = dict(
            schema="wht/budget-consistency-v1",
            trial_sha256=seal,
            exploratory=True,
            utc_accuracy_ns=None,
            total=total,
            groups=groups,
        )
        write_once(args.output, encode(report))
        return 0 if total["stable"]["pairs"] + total["transition"]["pairs"] else 3
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        ArithmeticError,
        OSError,
        RecursionError,
    ) as exc:
        logging.error(
            "Check B5 evidence and use a fresh output (%s).", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
