"""Station anchor comparison and smoothness witnesses. Files only."""

from __future__ import annotations

import argparse
import inspect
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import recent_anchors as anchors, slew_limits as slew
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.progression import MODES, Point
from clock_observer.station_handoff import require
from verification import clock_archive as ca, progression_study as previous

PLAN = "41d1f950e5c4a8f90cd5fc56cb2d3bf565374a369d1e9b0834fbdcdc5f3638ce"
GENERATED = "28934f040345c8a409fb61c08ece7a533fb5008448768d82c137fe69dfbc1a33"
HISTORY = "4419f8154c970f8231113a7fdfeb8e30323b3736b7cdd22d07c5f0b7e269c53c"


def pins() -> dict[str, str]:
    result = previous.pins()
    for m in (anchors, slew, previous):
        p = Path(inspect.getfile(m))
        result[p.name] = sha(p.read_bytes())
    plan = Path(__file__).parents[1] / "docs" / "EXPERIMENT-B14.17.md"
    result[plan.name] = sha(plan.read_bytes())
    require(result[plan.name] == PLAN, "protocol changed")
    extra = plan.with_name("DEADLINE-B14.17A.md")
    result[extra.name] = sha(extra.read_bytes())
    require(
        result[extra.name]
        == "44490b211db9e8cb5f17174d1f79187dc1f56af5a7cfc7f8637935857bcd35a2",
        "deadline drift",
    )
    result[Path(__file__).name] = sha(Path(__file__).read_bytes())
    extra = plan.with_name("TERMINAL-B14.17A.md")
    result[extra.name] = sha(extra.read_bytes())
    require(
        result[extra.name]
        == "2103722b1f8b2b4db77b11708f34534dacc9890b1ec0dcc906b2df5f4fe58ed3",
        "terminal study drift",
    )
    return result


def controls() -> dict:
    mid = {
        str(k): list(slew.midpoint_us(k, 1).as_integer_ratio())
        for k in (*slew.GRID, 784, 785)
    }
    if (
        mid["800"] != [75, 1]
        or slew.midpoint_us(784, 1) >= 74.5
        or slew.midpoint_us(785, 1) <= 74.5
    ):
        raise ArithmeticError("midpoint boundary")
    return dict(midpoint=mid, fault=anchors.fault(), events=slew.event_grid())


def session(folder: Path, old: dict, hashes: dict, worker: Any) -> dict:
    from clock_observer import station
    from verification.phase_study import sidecar

    prior = previous.previous.fs.prior
    raw = sidecar(folder, hashes, "requests.jsonl")
    live = sidecar(folder, hashes, "live-observer.jsonl")
    records = prior.joint.previous.checked(list(prior.joint.ar.records(live)), worker)[
        20
    ]
    terminals = [
        prior.joint.av.Terminal(
            x["qpc_request_before"],
            x["qpc_request_completed"],
            x["controller_receipt_qpc"],
        )
        for x in raw
    ]
    joins = prior.joint.av.join(terminals, records)
    blob = (folder / "sampler-session.json").read_bytes()
    require(sha(blob) == hashes["sampler-session.json"], "metadata drift")
    meta = json.loads(blob)
    start, end = meta["started_qpc"], meta["ended_qpc"]
    events = [
        prior.Event(
            j.q,
            Point(
                j.receipt.lower,
                j.group.report.at + 1,
                j.group.report.value,
                j.group.soc.value,
            )
            if j.valid
            else None,
        )
        for j in joins
    ]
    rows = prior.windows(start, end, events)
    require(
        len(joins) == old["attempts"]
        and len(rows) == old["accepted"]
        and sum(not j.valid for j in joins) == old["late"]
        and rows[-1].epoch == old["epochs"]
        and sum(g.candidate is None for g in records) == old["extras"]
        and end - start == old["ticks"],
        "population drift",
    )

    trials = [
        anchors.replay(rows, start, end, j, mode, lag)
        for mode in MODES
        for j in ((25, 0) if mode == "simultaneous" else (25,))
        for lag in (0, 10000)
    ]
    for now, delayed in zip(trials[::2], trials[1::2], strict=True):
        for metric in ("ticks", "guard"):
            ceiling = now["deadline"][metric]["one_ms"]
            actual = delayed["recent"]["500"][metric]
            if ceiling < actual or (
                min(w.stop - w.q for w in rows) > 10000 and ceiling != actual
            ):
                raise ArithmeticError("validation sensitivity")
    smooth = slew.run(rows, start, end)
    for trial in trials:
        if trial["mode"] != "simultaneous":
            continue
        score = smooth[str(trial["jump_us"])]["trials"][str(trial["validation_ticks"])]
        for k, limits in score["smooth"].items():
            if score["converse"][k]["eligible"] != trial["exposed"]:
                raise ArithmeticError("availability drift")
            for cap, s in limits.items():
                if (
                    s["ticks"] < trial["recent"][cap]["ticks"]
                    or s["guard"] < trial["recent"][cap]["guard"]
                ):
                    raise ArithmeticError("intersection lost support")
    require(station._hashes(folder) == hashes, "input changed")
    return dict(
        **{
            k: old[k]
            for k in (
                "session",
                "mode",
                "attempts",
                "accepted",
                "skips",
                "late",
                "extras",
                "epochs",
                "ticks",
            )
        },
        trials=trials,
        smooth=smooth,
        terminal=slew.terminal(rows),
    )


def historical(repo: Path, folders: list[Path]) -> list[dict]:
    require(len(folders) == len(set(folders)) == 5, "roster")
    prior = previous.run(repo, folders)
    require(sha(encode(prior)) == HISTORY, "prior historical report")
    from clock_observer import station

    saved = {s["session"]: s for s in prior["sessions"]}
    result = []
    with previous.previous.fs.prior.joint.previous.build() as worker:
        for folder in folders:
            hashes = station._hashes(folder)
            key = sha(encode(hashes))
            require(key in saved, "duplicate or unexpected source")
            result.append(session(folder, saved.pop(key), hashes, worker))
    require(not saved, "incomplete")
    return sorted(result, key=lambda s: s["attempts"])


def run(repo: Path | None = None, folders: list[Path] | None = None) -> dict:
    require((repo is None) == (folders is None), "partial mode")
    sources = pins()
    require(sha(encode(previous.run())) == GENERATED, "prior controls")
    generated = controls()
    sessions = (
        historical(repo, folders) if repo is not None and folders is not None else None
    )
    require(sources == pins(), "source drift")
    return dict(
        schema="wht/anchor-study-v1",
        sources=sources,
        controls=generated,
        sessions=sessions,
        prior_generated=GENERATED,
        prior_history=HISTORY if sessions else None,
        qpc_hz=10_000_000,
        qualified=False,
        publication_authorized=False,
        acquisition_authorized=False,
        change_policy=False,
        physical_capture=None,
        utc_error_ns=None,
        application_use=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        result = run(args.wht, args.station)
        write_once(ca.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Anchor control or replay disagreement.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Anchor replay refused (%s). Check inputs, toolchain and fresh output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
