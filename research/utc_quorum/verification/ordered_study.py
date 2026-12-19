"""B14.15A. Reproduce pinned history before computing any aperture sensitivities."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import ordered_edges as e, ordered_transfer as t
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_states import Sample
from clock_observer.station_handoff import require
from verification import forensic_study as fs, producer_audit as producers
from verification import clock_archive as ca

GENERATED = "65ff8c5da684313e7d3b703bd9618b3fbd4d7d56cb1a04d84dcd019effc6ffdc"
HISTORY = "67ccca19fb340c947cd3851b1105ce428084daa084e0c9d483f713a58b910c12"


def pins() -> dict[str, str]:
    source = fs.sources()
    source.update(producers.pins())
    extra = producers.PLAN.with_name("DEADLINE-B14.15A.md")
    source[extra.name] = sha(extra.read_bytes())
    require(
        source[extra.name]
        == "e48522037143cbf72a5b617538168cb4a057f2684a0ff547359f875aaa7439cb",
        "deadline protocol drift",
    )
    for path in (
        Path(__file__),
        Path(e.__file__),
        Path(t.__file__),
        Path(e.sp.__file__),
    ):
        source[path.name] = sha(path.read_bytes())
    return source


def controls() -> dict:
    data = e.controls()
    records = e.fixtures()
    for i, r in enumerate(records):
        records[i] = replace(r, word=replace(r.word, s2=r.word.s1 + i % 4))
    coords = e.admit(records, e.EXPECTED, 5)
    recovered = 0
    for rec, v in zip(records[1:], coords[1:], strict=True):
        # Construct one possible continuous mapping independently of the band.
        w = rec.word
        actual = w.s1 * 1_000_038
        lo, hi = e.project(
            (0, 0), e.travel(coords[0], v), (w.lo * e.TICK, w.hi * e.TICK)
        )
        recovered += int(lo <= actual <= hi and e.accurate((lo, hi)))
    if recovered != 4:
        raise ArithmeticError("variable-aperture fixture failed")
    data.update(
        varying_apertures=len({r.word.s2 - r.word.s1 for r in records}),
        recovered=recovered,
    )
    return data


def session(folder: Path, old: dict, pins_in: dict, worker: Any) -> dict:
    from clock_observer import station
    from verification.phase_study import sidecar

    prior = fs.prior
    raw = sidecar(folder, pins_in, "requests.jsonl")
    observer = sidecar(folder, pins_in, "live-observer.jsonl")
    records = prior.joint.previous.checked(
        list(prior.joint.ar.records(observer)), worker
    )[20]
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
    require(sha(blob) == pins_in["sampler-session.json"], "session drift")
    meta = json.loads(blob)
    start, end = meta["started_qpc"], meta["ended_qpc"]
    events = [
        prior.Event(
            j.q,
            prior.Point(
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
    windows = prior.windows(start, end, events)
    by_q = {j.q: j for j in joins}
    samples = []
    for w in windows:
        join = by_q[w.q]
        command = join.group.candidate
        if command is None or not join.valid:
            raise ValueError("unowned sample")
        samples.append(Sample(w, command.at, join.receipt.io))
    selected = sum(s.state() == 2 for s in samples)
    require(
        len(joins) == len(by_q) == old["attempts"]
        and len(samples) == old["accepted"]
        and sum(not j.valid for j in joins) == old["late"]
        and sum(g.candidate is None for g in records) == old["extras"]
        and end - start == old["placement"]["total"]
        and selected == old["placement"]["states"][2]["selected"]
        and windows[-1].epoch == len(old["stability"]["epochs"]),
        "cohort mismatch",
    )
    summary = t.summary(samples, start, end)
    for v in summary["pairs"]:
        if v["mode"] == "same":
            case = old["stability"]["local"]["225"][str(v["seconds"])]
            peak = max(abs(v["low_ps"] or 0), abs(v["high_ps"] or 0))
            require(
                (v["n"], v["supported"], peak)
                == (case["pairs"], case["supported"], case["high_ps"]),
                "comparison drift",
            )
    gaps = [
        c["worlds"]["windows"]["submission"]["witness_skew_ps"] for c in old["cases"]
    ]
    require(station._hashes(folder) == pins_in, "session changed")
    return dict(
        **{
            k: old[k]
            for k in (
                "session",
                "mode",
                "attempts",
                "accepted",
                "late",
                "skips",
                "extras",
            )
        },
        epochs=windows[-1].epoch,
        selected=selected,
        ticks=end - start,
        examples_ps=gaps,
        examples_fit_three_counts=sum(abs(x) <= 4 * e.B for x in gaps),
        **summary,
    )


def historical(repo: Path, folders: list[Path]) -> list[dict]:
    require(len(folders) == 5 and len(set(folders)) == 5, "station roster")
    history = fs.run(repo, folders)
    require(sha(encode(history)) == HISTORY, "B14.14A historical digest")
    from clock_observer import station

    saved = {r["session"]: r for r in history["sessions"]}
    result = []
    with fs.prior.joint.previous.build() as worker:
        for folder in folders:
            hashes = station._hashes(folder)
            key = sha(encode(hashes))
            require(key in saved, "duplicate or unexpected input")
            result.append(session(folder, saved.pop(key), hashes, worker))
    keys = ("attempts", "accepted", "late", "extras", "skips", "epochs", "selected")
    require(
        not saved
        and [sum(x[k] for x in result) for k in keys]
        == [7906, 7902, 4, 14, 194, 18, 4634],
        "population",
    )
    return sorted(result, key=lambda x: x["attempts"])


def run(repo: Path | None = None, folders: list[Path] | None = None) -> dict:
    require((repo is None) == (folders is None), "partial mode")
    source = pins()
    require(sha(encode(fs.run())) == GENERATED, "B14.14A generated digest")
    generated = controls()
    sessions = (
        historical(repo, folders) if repo is not None and folders is not None else None
    )
    require(pins() == source, "changed sources")
    return dict(
        schema="wht/ordered-study-v1",
        sources=source,
        controls=generated,
        sessions=sessions,
        prior_generated=GENERATED,
        prior_history=HISTORY if sessions else None,
        actual_triple=False,
        actual_tie=False,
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
        logging.error("Control or numerical disagreement.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Study refused (%s). Check inputs, pins, toolchain and fresh output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
