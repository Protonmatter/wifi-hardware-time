"""B14.21B. Whole-epoch translation proof, generated controls or five original archives."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import subprocess

from clock_observer import translation21 as model
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_replay import windows
from clock_observer.station_handoff import require
from verification import clock_archive as ca, design20, study18, study19

PLAN = "d7402a0a589832eb847cc6907cb1e4edaafaa9ab59b3e21e7d2cf4bd3d6f613a"
PARENT = "490242f94f32b356e7f67dd4ad6494fa1da9a90463875aa86ac63c6b12b6ad77"


def pins() -> dict:
    sources = design20.pins()
    require(sha(encode(sources)) == PARENT, "changed B14.20 source set")
    root = Path(__file__).resolve().parents[1]
    plan = root / "docs" / "EXPERIMENT-B14.21.md"
    for p in (Path(__file__), Path(model.__file__), plan):
        sources[p.resolve().relative_to(root).as_posix()] = sha(p.read_bytes())
    require(sources["docs/" + plan.name] == PLAN, "changed plan")
    return sources


def history(baseline: Path, previous: Path, station: list[Path]) -> dict:
    from clock_observer.station import _hashes

    saved = study18.loaded(baseline, study18.BASELINE)
    earlier = study18.loaded(previous, study19.BASELINE)
    require(earlier["sources"] == study18.pins(), "prior sources changed")
    inputs = study18.read_all(saved, station)
    sessions = []
    for stream, old, meta in zip(
        inputs, earlier["historical"]["sessions"], saved["sessions"], strict=True
    ):
        rows = windows(stream.start, stream.end, stream.events)
        if len(stream.events) != old["attempts"] or len(rows) != old["accepted"]:
            raise ArithmeticError("session roster")
        sessions.append(
            dict(
                condition=old["condition"],
                attempts=len(stream.events),
                ticks=stream.end - stream.start,
                late=meta["late"],
                skips=meta["skips"],
                extras=meta["extras"],
                **model.histories(rows),
            )
        )
    expected = dict(
        attempts=7906,
        accepted=7902,
        late=4,
        skips=194,
        extras=14,
        epochs=18,
        gaps=7884,
        ticks=81103990302,
    )
    totals = {key: sum(s[key] for s in sessions) for key in expected}
    if totals != expected:
        raise ArithmeticError("archive counts")
    for key in (
        "supported_ticks",
        "full_shift_exceeds_200_epochs",
        "full_shift_exceeds_200_ticks",
    ):
        totals[key] = sum(s[key] for s in sessions)
    require(
        study18.loaded(baseline, study18.BASELINE) == saved
        and study18.loaded(previous, study19.BASELINE) == earlier
        and sorted(sha(encode(_hashes(ca.local(p)))) for p in station)
        == sorted(s["session"] for s in saved["sessions"]),
        "archive changed",
    )
    return dict(
        sessions=sessions,
        totals=totals,
        baseline=study18.BASELINE,
        previous=study19.BASELINE,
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
            schema="wht/translation21-v1",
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
        logging.error("Translation proof or prior roster discrepancy.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Translation refused (%s). Check evidence, toolchain and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
