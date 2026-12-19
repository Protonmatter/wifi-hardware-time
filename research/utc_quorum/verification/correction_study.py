"""B14.13A. Offline station motion, past-event and reference experiments."""

from __future__ import annotations

import argparse
import inspect
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    correction_motion as motion,
    lag_events as lag,
    phase_reference as reference,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event, Window, windows
from clock_observer.station_handoff import require
from verification import joint_study as joint

BASELINE = "d9a9652e27429f4f5dc2028e6543320271022bd3c28cc998651b83586a343e9a"
PLAN = "374db86fe4c5a2eb69b363338a1ca770a7837802ecd8fa82d34b4b5c21e0dc1e"


LOCALIZATION = "5f9106f84f043d1d2637d80a123f6b29f88dec779ff2e3ebcc2f3f39327b5fad"
DECIMATION = "39995567bd25521ac652d5aabae397cee3984ea47c507858fbdc0f99acbb125d"
SUPPLEMENT = "ee0bbd186b956a1cb9dc3fe6476203367f91b355b57abc85af9ba1099c209201"


def sources() -> dict[str, str]:
    doc = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.13A.md"
    files = [
        Path(inspect.getfile(m))
        for m in (
            motion,
            lag,
            reference,
            encode,
            require,
            Point,
            Event,
            joint,
            joint.ca,
            joint.jf.number,
        )
    ]
    files.extend([Path(__file__), doc, doc.with_name("CONVERSE-B14.13A.md")])
    files.append(doc.with_name("DECIMATION-B14.13A.md"))
    files.append(doc.with_name("LOCALIZATION-B14.13A.md"))
    pins = {p.name: sha(p.read_bytes()) for p in files}
    require(pins[doc.name] == PLAN, "changed plan")
    require(pins["CONVERSE-B14.13A.md"] == SUPPLEMENT, "changed supplement")
    require(pins["DECIMATION-B14.13A.md"] == DECIMATION, "changed challenge")
    require(pins["LOCALIZATION-B14.13A.md"] == LOCALIZATION, "changed localization")
    return pins


def controls() -> dict:
    demo = reference.controls()
    # One anchor has 205 us of latitude. Project the same hidden offset
    # with every future instant shifted, without touching the words.
    first = Window(3000, 10000, Point(0, 2050, 0, 0), 1)
    _, shift = motion.translation([first])
    cutoff = lag.last_count(100)
    if (
        shift != 205000000
        or cutoff != 365657
        or not (
            lag.single_width(cutoff) < 200 * lag.UNIT <= lag.single_width(cutoff + 1)
        )
    ):
        raise ArithmeticError("boundary")
    return dict(
        **demo,
        shape=lag.shape_control(),
        cutoff_counts=cutoff,
        shift_ps=shift,
        width_at_cutoff=lag.single_width(cutoff),
        width_next=lag.single_width(cutoff + 1),
    )


def historical(repo: Path, folders: list[Path]) -> list[dict]:
    require(
        len(folders) == len({joint.ca.local(f) for f in folders}) == 5, "station roster"
    )
    from clock_observer import station
    from verification import phase_study as phase

    old = joint.run(repo, folders)
    require(sha(encode(old)) == BASELINE, "B14.12A report mismatch")
    saved = {v["session"]: v for v in old["sessions"]}
    sessions = []
    with joint.previous.build() as worker:
        for f in folders:
            hashes = station._hashes(f)
            key = sha(encode(hashes))
            require(key in saved, "changed input")
            parent = saved.pop(key)
            req = phase.sidecar(f, hashes, "requests.jsonl")
            terminals = [
                joint.av.Terminal(
                    r["qpc_request_before"],
                    r["qpc_request_completed"],
                    r["controller_receipt_qpc"],
                )
                for r in req
            ]
            live = phase.sidecar(f, hashes, "live-observer.jsonl")
            groups = joint.previous.checked(list(joint.ar.records(live)), worker)[20]
            joins = joint.av.join(terminals, groups)
            events = [
                Event(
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
            raw = (f / "sampler-session.json").read_bytes()
            require(sha(raw) == hashes["sampler-session.json"], "metadata drift")
            m = json.loads(raw)
            rows = windows(m["started_qpc"], m["ended_qpc"], events)
            primary = parent["cases"]["simultaneous"]
            require(
                len(rows) == parent["accepted"]
                and len(joins) == parent["attempts"]
                and len(groups) == len(events) + parent["extras"]
                and rows[-1].epoch == primary["epochs"]
                and sum(w.stop - w.q for w in rows) == primary["exposed"],
                "timeline mismatch",
            )
            motion.check(rows)
            results = motion.analyze(rows)
            fixed = lag.score(rows)
            scales = lag.decimation(rows)
            if (
                fixed["center_outside"]
                or fixed["gaps"] != len(rows) - primary["epochs"]
            ):
                raise ArithmeticError("center check")
            require(station._hashes(f) == hashes, "changed archive")
            sessions.append(
                dict(
                    session=key,
                    mode=parent["mode"],
                    attempts=len(events),
                    accepted=len(rows),
                    extras=parent["extras"],
                    skips=parent["skips"],
                    late=parent["late"],
                    epochs=primary["epochs"],
                    ticks=primary["total"],
                    lag=fixed,
                    converse=lag.converse(rows),
                    decimation=scales,
                    localization=lag.localize(rows, scales["all"]["tails"]),
                    motion=results,
                )
            )
        require(not saved, "missing inputs")
    return sorted(sessions, key=lambda s: s["attempts"])


def run(repo: Path | None = None, folders: list[Path] | None = None) -> dict[str, Any]:
    require((repo is None) == (folders is None), "partial inputs")
    pins = sources()
    generated = controls()
    sessions = (
        historical(repo, folders) if repo is not None and folders is not None else None
    )
    require(pins == sources(), "source drift")
    return dict(
        schema="wht/station-correction-v1",
        sources=pins,
        controls=generated,
        sessions=sessions,
        baseline_sha256=BASELINE if sessions else None,
        acquisition_authorized=False,
        publication_authorized=False,
        change_policy=False,
        qualified=False,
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
        joint.ca.output_path(args.output)
        require(bool(args.wht) == bool(args.station), "mode")
        report = run(args.wht, args.station)
        write_once(joint.ca.output_path(args.output), encode(report))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Motion, event or reference check disagreed.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Offline replay refused (%s). Verify inputs, pins, compiler and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
