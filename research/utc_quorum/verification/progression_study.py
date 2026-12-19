"""Offline B14.16A. Authenticate the prior cohort before testing progression."""

from __future__ import annotations

import argparse
import inspect
import json
import logging
from dataclasses import replace
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    progression as law,
    station_holdover as hold,
    packet_reference as reference,
)
from clock_observer import correction_motion as motion
from clock_observer import rate_vertices
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_replay import Window
from clock_observer.station_handoff import require
from verification import clock_archive as ca, ordered_study as previous

PLAN = "e1c5d11ac0136704255832b5e6b3255596ee4581cd703fba29bf812c3b1a0c85"
SUPPLEMENT = "23a65849774f2dfa5f5a477b45905b3222acae808ea871c98bb6ac6d6379134e"
GENERATED = "3b7d983b0a6accd4be91038f212595fb7baa8a2801149745193f8667d777c9e8"
HISTORY = "462216473f2811413240a80e6d2bd8ac0ef5d4865ec2c93acc253d1746c71fdf"


def pins() -> dict[str, str]:
    result = previous.pins()
    for m in (law, hold, reference, motion, previous, rate_vertices):
        p = Path(inspect.getfile(m))
        result[p.name] = sha(p.read_bytes())
    result[Path(__file__).name] = sha(Path(__file__).read_bytes())
    for name, key in [
        (
            "VERTICES-B14.16A.md",
            "562485b12a815fd09a0d275e1fc4e823e4d156a66c18e42e3248dd96f5c862e2",
        ),
        ("EXPERIMENT-B14.16.md", PLAN),
        ("BETWEEN-B14.16A.md", SUPPLEMENT),
    ]:
        result[name] = sha((Path(__file__).parents[1] / "docs" / name).read_bytes())
        require(result[name] == key, "study drift")
    return result


def controls() -> dict:
    # Exact one-second samples hide opposite +/-200 ppm half-second ramps.
    hz = law.HZ
    rows = [
        Window(
            i * hz + 1,
            (i + 1) * hz,
            law.Point(i * hz, i * hz, i * 10**6, i * 999962),
            1,
        )
        for i in range(6)
    ]
    fit = law.min_rate(hold.epochs(rows), 0, "host")
    width = hold.separation(10**12, 10**6)
    step = list(rows)
    step[3] = replace(rows[3], p=replace(rows[3].p, tsf=rows[3].p.tsf + 80))
    warning = hold.challenge(step, 3 * hz, 0, "host")
    # One 80 us displaced word can arise from rate, mapping or later sampling.
    words = (0, 1000080, 2000000)
    variants = (
        (0, 1000000 + 80, 1000000 + 80 + 1000000 - 80),
        tuple(t + (80 if i == 1 else 0) for i, t in enumerate((0, 1000000, 2000000))),
        (0, 1000080, 2000000),
    )
    packets = reference.controls()
    if not (
        all(v == words for v in variants)
        and fit == 0
        and width == 200 * law.UNIT
        and packets["fault"] == "disjoint"
        and warning["first_rejected"] == 4
    ):
        raise ArithmeticError("progression controls")
    return dict(
        frame=packets,
        minimum_rate=fit,
        hidden_ps=width // (2 * law.PPM),
        step=warning["first_rejected"],
        variants=len(variants),
        cadence={str(p): hold.cadence(200, 25, p * law.US) for p in (0, 5, 25)},
    )


def session(folder: Path, old: dict, hashes: dict, worker: Any) -> dict:
    from clock_observer import station
    from verification.phase_study import sidecar

    prior = previous.fs.prior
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
            law.Point(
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
    values = hold.study(rows, start, end)
    target = next(
        v
        for v in old["trials"]
        if v["design"]
        == dict(
            selected=False,
            mode="either",
            point="T",
            error=5,
            refresh=4,
            validation=1,
            miss=0,
        )
    )
    for limit in ("100", "250"):
        if (
            values["baseline"]["tie"][limit] != target["current" + limit]
            or values["baseline"]["ideal"][limit]["ticks"]
            != old["limits"]["ideal" + limit + "_H"]
        ):
            raise ArithmeticError("prior exposure changed")
    require(station._hashes(folder) == hashes, "input changed")
    return dict(
        **{
            key: old[key]
            for key in (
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
        **values,
    )


def historical(repo: Path, folders: list[Path]) -> list[dict]:
    require(len(folders) == len(set(folders)) == 5, "roster")
    prior = previous.run(repo, folders)
    require(sha(encode(prior)) == HISTORY, "prior historical report")
    from clock_observer import station

    saved = {s["session"]: s for s in prior["sessions"]}
    result = []
    with previous.fs.prior.joint.previous.build() as worker:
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
        schema="wht/progression-v1",
        sources=sources,
        controls=generated,
        sessions=sessions,
        prior_generated=GENERATED,
        prior_history=HISTORY if sessions else None,
        amount_per_us=law.UNIT,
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
        logging.error("Progression control or replay disagreement.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Progression replay refused (%s). Check inputs, toolchain and fresh output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
