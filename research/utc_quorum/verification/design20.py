"""B14.20B. Generated design controls or five-session retrospective rate proof."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import subprocess

from clock_observer import physical20 as model
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_replay import windows
from clock_observer.station_handoff import require
from verification import clock_archive as ca, study18 as prev, study19 as prior

PLAN = "960b54808b0747752fed9de7ee9dfeb90fbc46ccf662aefdf3ed0cebedb64644"


def pins() -> dict:
    sources = prior.pins()
    plan = Path(__file__).parents[1] / "docs" / "EXPERIMENT-B14.20.md"
    for p in (Path(__file__), Path(model.__file__), plan):
        sources[p.name] = sha(p.read_bytes())
    require(sources[plan.name] == PLAN, "changed plan")
    return sources


def history(baseline: Path, previous: Path, station: list[Path]) -> dict:
    baseline_doc = prev.loaded(baseline, prev.BASELINE)
    earlier = prev.loaded(previous, prior.BASELINE)
    require(earlier["sources"] == prev.pins(), "prior sources changed")
    inputs = prev.read_all(baseline_doc, station)
    sessions = []
    for s, old in zip(inputs, earlier["historical"]["sessions"], strict=True):
        rows = windows(s.start, s.end, s.events)
        require(
            len(s.events) == old["attempts"] and len(rows) == old["accepted"],
            "session roster",
        )
        sessions.append(
            dict(
                condition=old["condition"],
                attempts=len(s.events),
                ticks=s.end - s.start,
                **model.histories(rows),
            )
        )
    totals = {
        key: sum(x[key] for x in sessions)
        for key in ("attempts", "accepted", "epochs", "gaps", "ticks", "failures72")
    }
    if tuple(totals.values()) != (7906, 7902, 18, 7884, 81103990302, 1):
        raise ArithmeticError("archived counterexample changed")
    return dict(
        sessions=sessions,
        totals=totals,
        baseline=prev.BASELINE,
        previous=prior.BASELINE,
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--simulate", action="store_true")
    cli.add_argument("--station", nargs=5, type=Path)
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            all(
                (x is None) == args.simulate
                for x in (args.baseline, args.previous, args.station)
            ),
            "mode",
        )
        sources = pins()
        result = dict(
            schema="wht/design20-v1",
            sources=sources,
            controls=model.controls(),
            historical=None
            if args.simulate
            else history(args.baseline, args.previous, args.station),
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
        )
        require(sources == pins(), "changed sources")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Design arithmetic or prior roster discrepancy.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Design refused (%s). Check inputs, pins and fresh destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
