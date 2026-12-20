"""B8 offline report. Evidence binaries are hashed and never executed."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from verification.passive_clock import PLAN
from .capture import encode, sha, write_once
from .prelude_evidence import load_trial
from .prelude import analyze
from .power_events import analyze as power_report
from .timing_budget import allocation

VERSION = "wht/prelude-report-v1"


def replay(folder: Path, monitor: Path) -> dict:
    series = load_trial(folder, monitor)
    fields = analyze(series)
    log = power_report(series.watch)
    if (
        sha((folder / "complete.json").read_bytes()) != series.seal
        or sha((monitor / "complete.json").read_bytes()) != series.watch.seal
    ):
        raise ValueError("completion record changed")
    names = (
        "prelude_evidence.py",
        "prelude.py",
        "prelude_report.py",
        "power_events.py",
        "timing_budget.py",
        "budget_evidence.py",
        "native.py",
        "cost_evidence.py",
        "placement.py",
        "placement_evidence.py",
        "transition_evidence.py",
        "transitions.py",
    )
    return dict(
        schema=VERSION,
        trial_sha256=series.seal,
        watch_sha256=series.watch.seal,
        analysis_sha256={
            n: sha(Path(__file__).with_name(n).read_bytes()) for n in names
        },
        plan_sha256=sha(PLAN.read_bytes()),
        power=log,
        system_budget=allocation(),
        **fields,
        campaign_pass=False,
        default_changed=False,
        utc_accuracy_ns=None,
        external_reference="unavailable",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--watch", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = replay(args.trial, args.watch)
        write_once(args.output, encode(report))
        sys.stdout.write(encode(report["decision"]).decode())
        return 0 if report["decision"]["sufficient"] else 3
    except (
        OSError,
        TypeError,
        ValueError,
        IndexError,
        KeyError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        logging.error(
            "B8 replay refused (%s). Check monitor link, seals, design and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
