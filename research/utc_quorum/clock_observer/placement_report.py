"""Offline B6 placement comparison. No UTC votes, radio calls or default changes."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from verification.placement_trial import design
from .capture import encode, sha, write_once
from .placement import constraints, decide, limits, score, summarize, telemetry
from .placement_evidence import Study, load_trial

VERSION = "wht/placement-report-v1"


def analyze(s: Study, item: dict) -> dict:
    seconds = score(s)
    arm = s.trace.arm
    r = arm.receipt
    worker = r["worker"]
    return dict(
        **item,
        seconds=seconds,
        scores=summarize(seconds),
        timing=telemetry(s),
        epochs=arm.native.points[-1].epoch,
        consistency=constraints(s),
        worker_cpu_ns=worker["cpu_ns"] if worker else None,
        worker_elapsed_ns=worker["end_ns"] - worker["start_ns"] if worker else None,
        cycles=r["stop"][2] - r["start"][2],
        cpu_ns=r["stop"][1] - r["start"][1],
    )


def pool(runs: list[dict]) -> dict:
    if len(runs) != 3:
        raise ValueError("three recordings per workload required")
    metrics = [v["scores"]["overall"] for v in runs]
    return dict(
        scores=summarize([s for x in runs for s in x["seconds"]]),
        minimum_eligible=min(r["eligible"] for r in metrics),
        improved_runs=sum(
            r["eligible"] > 0 and r["I8"]["p95_fs"] < r["S8"]["p95_fs"] for r in metrics
        ),
        consistency=limits([x["consistency"] for x in runs]),
    )


def replay(folder: Path) -> dict:
    seal = sha((folder / "complete.json").read_bytes())
    studies = load_trial(folder)
    plan = design()
    runs = [analyze(s, item) for s, item in zip(studies, plan["runs"], strict=True)]
    groups = {k: pool([x for x in runs if x["label"] == k]) for k in ("idle", "loaded")}
    if seal != sha((folder / "complete.json").read_bytes()):
        raise ValueError("evidence changed during replay")
    names = (
        "placement.py",
        "placement_evidence.py",
        "placement_report.py",
        "budget_evidence.py",
        "native.py",
        "cost_evidence.py",
        "transition_evidence.py",
        "transitions.py",
    )
    sources = {k: sha(Path(__file__).with_name(k).read_bytes()) for k in names}
    return dict(
        schema=VERSION,
        plan_sha256=plan["plan_sha256"],
        trial_sha256=seal,
        analysis_sha256=sources,
        runs=runs,
        groups=groups,
        decision=decide(groups),
        default_changed=False,
        campaign_pass=False,
        external_reference="unavailable",
        utc_accuracy_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = replay(args.trial)
        write_once(args.output, encode(result))
        sys.stdout.write(encode(result["decision"]).decode())
        return 0 if result["decision"]["sufficient"] else 3
    except FileExistsError:
        logging.error("Choose a fresh output file.")
    except (
        ValueError,
        OSError,
        AttributeError,
        ArithmeticError,
        KeyError,
        TypeError,
        IndexError,
        RecursionError,
    ) as exc:
        logging.error(
            "B6 replay refused (%s). Verify the exact source, design and sealed inputs.",
            type(exc).__name__,
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
