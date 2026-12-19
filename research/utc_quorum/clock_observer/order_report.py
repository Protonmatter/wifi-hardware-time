"""Replay a sealed B7 order trial. Only aggregate results are suitable for publication."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from verification.order_trial import PLAN
from .capture import encode, sha, write_once
from .order_evidence import Series, Run, load_trial
from .power import summary
from .read_order import aggregate, decide, score, predictions, resolution

VERSION = "wht/order-report-v1"


def analyze(series: Series, run: Run) -> dict:
    t = run.trace
    r = t.arm.receipt
    items = score(series, run)
    w = r["worker"]
    return dict(
        index=r["index"],
        label=r["label"],
        items=items,
        predictions=predictions(items),
        native_groups=len(run.raw),
        epochs=t.arm.native.points[-1].epoch,
        queries=len(t.events),
        waits=len(t.arm.waits),
        worker_cpu_ns=w["cpu_ns"] if w else None,
        worker_elapsed_ns=w["end_ns"] - w["start_ns"] if w else None,
        cycles=r["stop"][2] - r["start"][2],
        cpu_ns=r["stop"][1] - r["start"][1],
    )


def replay(folder: Path) -> dict:
    series = load_trial(folder)
    runs = [analyze(series, r) for r in series.runs]
    groups = {
        w: aggregate([r for r in runs if r["label"] == w]) for w in ("idle", "loaded")
    }
    names = (
        "order_report.py",
        "order_evidence.py",
        "read_order.py",
        "placement.py",
        "placement_evidence.py",
        "budget_evidence.py",
        "native.py",
        "cost_evidence.py",
        "transition_evidence.py",
        "transitions.py",
    )
    sources = {k: sha(Path(__file__).with_name(k).read_bytes()) for k in names}
    if sha((folder / "complete.json").read_bytes()) != series.seal:
        raise ValueError("evidence changed")
    return dict(
        schema=VERSION,
        trial_sha256=series.seal,
        power_sha256=series.power_seal,
        plan_sha256=sha(PLAN.read_bytes()),
        analysis_sha256=sources,
        default_changed=False,
        campaign_pass=False,
        utc_accuracy_ns=None,
        external_reference="unavailable",
        runs=runs,
        groups=groups,
        power=summary(series.power),
        resolution=resolution([item for r in runs for item in r["items"]]),
        decision=decide(groups),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = replay(args.trial)
        write_once(args.output, encode(report))
        sys.stdout.write(encode(report["decision"]).decode())
        return 0 if report["decision"]["sufficient"] else 3
    except (
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
    ) as exc:
        logging.error(
            "B7 replay refused (%s). Verify both seals, the plan and a fresh destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
