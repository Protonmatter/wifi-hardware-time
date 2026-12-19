"""Offline B14.12A experiments. No clocks, driver calls or publication."""

from __future__ import annotations

import argparse
import inspect
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    arrival_screen as ar,
    availability_replay as av,
    current_projection as cp,
    joint_challenge as ch,
    joint_fit as jf,
    joint_replay as jr,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import availability_study as previous, clock_archive as ca

BASELINE = "d3b978174d3af69799487ed3523ed9cb808b55b0944d2bbbbe034e2762f28872"
PLAN = "3f0e73f083a11ef39bb9a7e413d2282015f3342bb8111ba91ef58e1b76013c2d"
CHALLENGE = "f48573df9fc876dafa6598c712dc2e1701360be2dba6f713fa57116c5de1f5ea"


RETRO = "4c3fd7ec3e3b23c2be04f900a632d36988d34a9d9e56cb4df880114084cc020c"


def sources() -> dict[str, str]:
    doc = Path(__file__).resolve().parents[1] / "docs"
    files = [
        Path(inspect.getfile(m))
        for m in (ar, av, cp, ch, jf, jr, encode, require, previous, ca, jf.number)
    ]
    files.extend(
        [
            Path(__file__),
            doc / "EXPERIMENT-B14.12A.md",
            doc / "CHALLENGE-B14.12A.md",
            doc / "RETROSPECTIVE-B14.12A.md",
        ]
    )
    pins = {p.name: sha(p.read_bytes()) for p in files}
    require(
        pins["EXPERIMENT-B14.12A.md"] == PLAN
        and pins["CHALLENGE-B14.12A.md"] == CHALLENGE
        and pins["RETROSPECTIVE-B14.12A.md"] == RETRO,
        "protocol drift",
    )
    return pins


def controls() -> dict:
    # Unit-rate, identical counters. Both shifts of all physical instants
    # are compatible with the same observations, as is the planted midpoint.
    policy = jf.Policy(0, (0, 0), (cp.US, cp.US))
    fit = jf.Fit(policy, centers=True)
    contained = 0
    for i in range(1, 10):
        t = i * 10000
        if not fit.advance(jf.Point(t, t + 2050, t // 10, t // 10)):
            raise ArithmeticError("planted history")
        for q in range(t + 2050, t + 2300):
            v = fit.bound(q)
            high = (q * cp.TICK + cp.US // 2) * v.scale
            if v.hi != high or v.lo != high - 205 * cp.US * v.scale:
                raise ArithmeticError("common translation")
            if not v.lo <= high - 1025 * cp.TICK * v.scale <= v.hi:
                raise ArithmeticError("midpoint")
            contained += 1
    # At an exact known instant, opposite continuations diverge by 400 us/s.
    fork = jf.Fit(jf.Policy(), centers=True)
    if not fork.advance(jf.Point(0, 0, 0, 0)):
        raise ArithmeticError("fork")
    v = fork.bound(cp.HZ)
    if v.hi - v.lo != 400 * cp.US * v.scale:
        raise ArithmeticError("future contraction")
    model = jf.Fit(policy)
    if [
        model.advance(jf.Point(110 * i, 110 * i, 11 * i, 10 * i)) for i in range(3)
    ] != [True, True, False]:
        raise ArithmeticError("double quantization")
    return dict(
        contained=contained,
        separation_ps=400 * cp.US,
        translation_ps=205 * cp.US,
        qualified=False,
    )


def check_baseline(actual: dict, base: dict) -> None:
    expected = base["projection"]["lanes"]["pair"]
    for name in ("exposed", "unavailable", "total", "witness_ticks"):
        if actual[name] != expected[name]:
            raise ArithmeticError("timeline mismatch")
    for k, t in actual["thresholds"].items():
        ref = expected["thresholds"][k]
        if (
            any(t[x] != ref[x] for x in ("midpoint", "integer", "guard"))
            or t["excluded"] != ref["impossible_no_jump"]
        ):
            raise ArithmeticError("host-only coverage mismatch")
    if (
        actual["minimum_width_ps"] != base["projection"]["prefix_width_ps"]["minimum"]
        or actual["minimum_witness_ps"]
        != base["projection"]["witness_width_ps"]["minimum"]
    ):
        raise ArithmeticError("host-only width mismatch")


def historical(repo: Path, folders: list[Path]) -> list[dict]:
    # The prior report binds its Python sources, C++ stage checks, station
    # admission and replay. No retrospective label is passed into a fit.
    require(len(folders) == len({ca.local(f) for f in folders}) == 5, "station roster")
    from clock_observer import station
    from verification import phase_study as phase

    with previous.build() as worker:
        prior = previous.run("station", worker, repo=repo, folders=folders)
        require(sha(encode(prior)) == BASELINE, "B14.11A baseline")
        saved = {s["session"]: s for s in prior["historical"]["sessions"]}
        sessions = []
        for folder in folders:
            pins = station._hashes(folder)
            key = sha(encode(pins))
            require(key in saved, "changed session")
            base = saved.pop(key)
            original = phase.sidecar(folder, pins, "requests.jsonl")
            terminals = [
                av.Terminal(
                    v["qpc_request_before"],
                    v["qpc_request_completed"],
                    v["controller_receipt_qpc"],
                )
                for v in original
            ]
            records = phase.sidecar(folder, pins, "live-observer.jsonl")
            groups = previous.checked(list(ar.records(records)), worker)[20]
            joins = av.join(terminals, groups)
            events = [
                jr.Event(
                    j.q,
                    jf.Point(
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
            raw = (folder / "sampler-session.json").read_bytes()
            require(sha(raw) == pins["sampler-session.json"], "metadata")
            meta = json.loads(raw)
            start, end = meta["started_qpc"], meta["ended_qpc"]
            rows = jr.windows(start, end, events)
            require(
                len(rows) == base["ledger"]["accepted"]
                and len(events) == base["ledger"]["attempts"],
                "population",
            )
            study = jr.study(events, start, end)
            check_baseline(study["cases"]["uncoupled"], base)
            tests = ch.profile(rows)
            checks = ch.crosscheck(rows)
            require(pins == station._hashes(folder), "changed evidence")
            sessions.append(
                dict(
                    session=key,
                    mode=base["mode"],
                    attempts=len(events),
                    accepted=len(rows),
                    extras=base["ledger"]["unassigned"],
                    skips=base["skips"],
                    late=len(events) - len(rows),
                    max_service=max(v.q - v.p.lo for v in rows),
                    transfer_checks=checks,
                    challenge=tests,
                    retrospective=ch.retrospective(rows),
                    **study,
                )
            )
        require(not saved, "missing session")
    return sorted(sessions, key=lambda s: s["attempts"])


def run(repo: Path | None = None, folders: list[Path] | None = None) -> dict[str, Any]:
    require((repo is None) == (folders is None), "partial inputs")
    pins = sources()
    demo = controls()
    sessions = (
        historical(repo, folders) if repo is not None and folders is not None else None
    )
    design = [
        dict(
            period_hz=hz,
            missed=m,
            placement_us=p,
            exclusive_ticks=jr.cadence(p, hz, m, 200),
        )
        for p in (0, 5, 10, 25, 50)
        for hz in (1, 2, 5, 10)
        for m in range(3)
    ]
    require(pins == sources(), "source drift")
    return dict(
        schema="wht/joint-station-v1",
        sources=pins,
        controls=demo,
        baseline_sha256=BASELINE if sessions else None,
        sessions=sessions,
        cadence=design,
        qualified=False,
        application_use=None,
        utc_error_ns=None,
        physical_capture=None,
        acquisition_authorized=False,
        publication_authorized=False,
        change_policy=False,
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
        require(bool(args.wht) == bool(args.station), "mode")
        result = run(args.wht, args.station)
        write_once(ca.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Joint clock replay disagreed with an independent check.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Replay refused (%s). Check source, pins, directories, compiler and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
