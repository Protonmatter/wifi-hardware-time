"""B14.21B. Generated retrospective controls or a five-session offline replay."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import subprocess

from clock_observer import labels21 as model, station
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_replay import windows
from clock_observer.station_handoff import require
from verification import clock_archive as ca, study20 as old

PLAN = "d7402a0a589832eb847cc6907cb1e4edaafaa9ab59b3e21e7d2cf4bd3d6f613a"


def pins() -> dict:
    sources = old.pins()
    plan = Path(__file__).parents[1] / "docs" / "EXPERIMENT-B14.21.md"
    for p in (Path(__file__), Path(model.__file__), plan):
        sources[p.relative_to(plan.parents[1]).as_posix()] = sha(p.read_bytes())
    require(sources["docs/" + plan.name] == PLAN, "changed plan")
    return sources


def controls() -> dict:
    stream = old.generated(False)
    lag = 2_030_001
    result = model.score(stream, model.Design(True, 10), lags=(lag - 1, lag))
    losses = [x["methods"]["single"]["100"]["too_wide"] for x in result]
    if losses != [23, 0]:
        raise ArithmeticError("strict deadline boundary")
    return dict(
        steady=result,
        disturbed=model.score(old.generated(True), model.Design(True, 10)),
    )


def history(baseline: Path, previous: Path, folders: list[Path]) -> dict:
    saved = old.prev.loaded(baseline, old.prev.BASELINE)
    streams = old.streams(baseline, previous, folders)
    sessions = {}
    for (name, s), record in zip(streams.items(), saved["sessions"], strict=True):
        rows = windows(s.start, s.end, s.events)
        sessions[name] = dict(
            attempts=len(s.events),
            accepted=len(rows),
            revocations=sum(e.p is None for e in s.events),
            epochs=rows[-1].epoch,
            ticks=s.end - s.start,
            unassigned=record["extras"],
            skips=record["skips"],
            cases=model.study(s),
        )
    totals = {
        key: sum(s[key] for s in sessions.values())
        for key in (
            "attempts",
            "accepted",
            "revocations",
            "epochs",
            "ticks",
            "unassigned",
            "skips",
        )
    }
    if tuple(totals.values()) != (7906, 7902, 4, 18, 81103990302, 14, 194):
        raise ArithmeticError("roster changed")
    require(
        sorted(sha(encode(station._hashes(ca.local(p)))) for p in folders)
        == sorted(x["session"] for x in saved["sessions"])
        and ca.digest(baseline, 4_000_000) == old.prev.BASELINE
        and ca.digest(previous, 4_000_000) == old.prior.BASELINE,
        "changed inputs",
    )
    return dict(
        sessions=sessions,
        totals=totals,
        baseline=old.prev.BASELINE,
        previous=old.prior.BASELINE,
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
            schema="wht/labels21-v1",
            sources=sources,
            controls=controls(),
            historical=None
            if args.simulate
            else history(args.baseline, args.previous, args.station),
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            hz=model.HZ,
        )
        require(sources == pins(), "changed sources")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Retrospective control or accounting disagreement.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Retrospective labels refused (%s). Check pins, mode, inputs and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
