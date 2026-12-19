"""Supplementary B5 decomposition. No witness inference or prospective decision."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from clock_observer.budget_evidence import Trace, load_trial
from clock_observer.budget_report import score
from clock_observer.capture import encode, sha, write_once
from clock_observer.model import SCALE
from clock_observer.native import _rank
from clock_observer.placement import centers, factorial, forecast
from verification.budget_trial import POLICIES


def decompose(trace: Trace) -> list[dict]:
    positions = {row.slot: i for i, row in enumerate(trace.arm.native.rows)}
    cases = []
    for s in score(trace):
        if s["reason"] or s["placement"]["100"] is None:
            continue
        i = positions[4 * s["second"]]
        a, b = trace.arm.native.rows[i], trace.arm.native.rows[i + 4]
        events = trace.events[trace.posts[i] + 1 : trace.posts[i + 4]]
        p, q = forecast(a, events, b.q2)
        y, z = centers(b)
        errors = dict(
            SS=round((y - p) * SCALE),
            IS=round((y - q) * SCALE),
            SI=round((z - p) * SCALE),
            II=round((z - q) * SCALE),
        )
        prior = s["placement"]["100"]
        if (
            errors["SS"] != prior["single"]["mid_fs"]
            or errors["II"] != prior["intersection"]["mid_fs"]
        ):
            raise ValueError("B5 endpoints disagree")
        cases.append(errors)
    return cases


def replay(folder: Path) -> dict:
    seal = sha((folder / "complete.json").read_bytes())
    traces = load_trial(folder)
    groups: dict = {}
    for label in ("idle", "loaded"):
        groups[label] = {}
        for mode in POLICIES:
            items = [
                s
                for t in traces
                if t.arm.native.plan["label"] == label and t.arm.name == mode
                for s in decompose(t)
            ]
            loss = {
                key: _rank([abs(s[key]) for s in items])
                for key in ("SS", "IS", "SI", "II")
            }
            groups[label][mode] = dict(
                matched=len(items), p95_fs=loss, effects=factorial(loss)
            )
    if sha((folder / "complete.json").read_bytes()) != seal:
        raise ValueError("B5 evidence changed")
    return dict(
        schema="wht/placement-archive-v1",
        trial_sha256=seal,
        groups=groups,
        prospective=False,
        held_out_available=False,
        utc_accuracy_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = replay(args.trial)
        write_once(args.output, encode(report))
        return (
            0
            if all(s["matched"] for g in report["groups"].values() for s in g.values())
            else 3
        )
    except (
        ValueError,
        TypeError,
        AttributeError,
        IndexError,
        KeyError,
        ArithmeticError,
        RecursionError,
        OSError,
    ) as exc:
        logging.error(
            "B5 decomposition refused (%s). Check sealed inputs and output path.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
