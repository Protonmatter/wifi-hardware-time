"""B14.11A. File-only stage and conditional station clock replay."""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
import inspect
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Any

from clock_observer import (
    arrival_screen as ar,
    availability_replay as av,
    current_projection as cp,
    evidence_stages as es,
    source_discrimination as sd,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import (
    clock_archive as ca,
    scan_archive as sa,
    transition_study as prior,
)

SOURCE = Path(__file__).with_name("evidence_stages.cpp")
PLAN = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.11A.md"


@contextmanager
def build() -> Iterator[prior.Worker]:
    cc = ca.compiler()
    if not cc or (os.name == "nt" and Path(cc).name.lower() != "cl.exe"):
        raise OSError("C++17 toolchain required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in {"CL", "_CL_", "LINK", "_LINK_"}
    }
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        exe = root / ("stages.exe" if os.name == "nt" else "stages")
        code = SOURCE.read_bytes()
        (root / SOURCE.name).write_bytes(code)
        flags = (
            [
                "/nologo",
                "/std:c++17",
                "/W4",
                "/WX",
                "/O2",
                "/EHsc",
                SOURCE.name,
                "/Fe" + exe.name,
                "/link",
                "/Brepro",
            ]
            if os.name == "nt"
            else [
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O2",
                SOURCE.name,
                "-o",
                exe.name,
            ]
        )
        job = subprocess.run(
            [cc, *flags], cwd=root, env=env, capture_output=True, timeout=90
        )
        require(not job.returncode and code == SOURCE.read_bytes(), "native build")
        yield prior.Worker(exe, sha(exe.read_bytes()))


def checked(
    items: Sequence[ar.Record], worker: prior.Worker
) -> dict[int, list[es.Group]]:
    result = {}
    for width in ar.WIDTHS:
        marks, groups = es.replay(items, width)
        wire = f"{width} {len(items)}\n" + "".join(
            " ".join(map(str, r.words())) + "\n" for r in items
        )
        job = worker.invoke(wire.encode("ascii"))
        expected = [" ".join(map(str, m.words())).encode("ascii") for m in marks]
        if (
            job.returncode
            or job.stderr
            or job.stdout.splitlines() != expected
            or len(marks) != 3 * len(groups)
        ):
            raise ArithmeticError("native stage disagreement")
        result[width] = groups
    return result


def controls(worker: prior.Worker) -> dict:
    results = checked(prior.generated(), worker)
    # The same uncommitted prefix can be followed by a valid or corrupt tail.
    rows = prior.generated()[:5]
    require(rows[-1].kind == ar.DELAY, "fixture")
    marks, groups = es.replay(rows, 20)
    if len(groups) != 1 or any(m.publishable for m in marks):
        raise ArithmeticError("preview authority")
    a = cp.Anchor(1_000_000, 1_000_500, 1_000_000)
    band = a.band()
    costs = {
        str(ms): band.width(a.upper + ms * 10_000) - band.width(a.upper)
        for ms in (1, 10, 35, 100)
    }
    if costs["10"] != 4 * cp.US:
        raise ArithmeticError("holdover control")
    return dict(
        generated_groups=len(results[20]),
        native_stage_checks=sum(3 * len(g) for g in results.values()),
        width_growth_ps=costs,
        qualified=False,
    )


def score(
    results: dict[int, list[es.Group]], labels: list[str], marks: dict[int, int]
) -> dict:
    base = results[20]
    require(len(base) == len(labels) > 0, "label count")
    data = {}
    for width, groups in results.items():
        require(
            len(groups) == len(base)
            and all(a.report == b.report for a, b in zip(groups, base, strict=True)),
            "disposition order",
        )
        counts = {}
        for label in sorted(set(labels)):
            subset = [g for g, k in zip(groups, labels, strict=True) if k == label]
            counts[label] = dict(
                n=len(subset),
                proximity=[
                    sum(g.final.proximity == j for g in subset) for j in range(4)
                ],
                residual=[sum(g.final.residual == j for g in subset) for j in range(4)],
            )
        data[str(width)] = counts
    return dict(
        count=len(base),
        native_stage_checks=9 * len(base),
        all_groups=es.summarize(base, marks),
        by_role={
            k: es.summarize(
                [x for x, y in zip(base, labels, strict=True) if y == k], marks
            )
            for k in sorted(set(labels))
        },
        sensitivity=data,
    )


def session(folder: Path, api: Any, seen: set[str], worker: prior.Worker) -> dict:
    from clock_observer import (
        capture_records as cr,
        station,
        station_delivery as delivery,
    )
    from verification import (
        cadence_study as cadence,
        phase_study as phase,
        delivery_study as path,
        capture_identity_study as identity,
    )
    from verification.stability_study import STATION

    key, admitted, _, _, _ = cadence._measure(folder, api, seen)
    pins = station._hashes(folder)
    require(key == sha(encode(pins)), "session pin")

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, pins, name + ".jsonl")

    live = read("live-observer")
    stages = checked(list(ar.records(live)), worker)
    requests = read("requests")
    terminal = [
        av.Terminal(
            r["qpc_request_before"],
            r["qpc_request_completed"],
            r["controller_receipt_qpc"],
        )
        for r in requests
    ]
    # This join has no schedule or retrospective labels. Its candidate and
    # lateness results are frozen before the archive evaluator compares them.
    joined = av.join(terminal, stages[20])
    raw, slots = read("raw-timing"), read("sampler-schedule")
    require(
        raw[0]["clock_type"] == 1
        and raw[0]["perf_frequency_hz"] == cp.HZ
        and raw[0]["events_lost"]
        == raw[0]["buffers_lost"]
        == raw[-1]["process_status"]
        == raw[-1]["close_status"]
        == 0,
        "clock or loss",
    )
    commands, groups = cr.parse(raw[1:-1], [v for v in live if v["kind"] in cr.FIELDS])
    ledger = identity.account(commands, groups, requests, slots, admitted)
    identity.context(live)
    old = path.groups(raw, live)
    accepted = {v.hi for v in admitted}
    processing = {s["report_raw_qpc"]: s["processing_finished_qpc"] for s in slots}
    require(
        len(joined) == len(requests) == len(processing)
        and [j.group.report.at for j in joined] == list(processing)
        and {j.group.report.at for j in joined if j.valid} == accepted,
        "causal candidate disposition changed",
    )
    timeline = [
        path.bind(i, r, s, old, s["report_raw_qpc"] in accepted)
        for i, (r, s) in enumerate(zip(requests, slots, strict=True), 1)
    ]
    extra = [g for g in stages[20] if g.candidate is None]
    require(
        len(extra) == ledger["unassigned"]
        and len(extra) % 2 == 0
        and [g.at for g in groups] == [g.report.at for g in stages[20]],
        "population",
    )
    first = {g.report.at for g in extra[::2]}
    labels = [
        ("accepted" if g.at in accepted else "late")
        if g.at in processing
        else ("first" if g.at in first else "second")
        for g in groups
    ]
    blob = (folder / "sampler-session.json").read_bytes()
    require(sha(blob) == pins["sampler-session.json"], "session metadata")
    meta = json.loads(blob)
    projection = av.projection(
        joined, extra, processing, meta["started_qpc"], meta["ended_qpc"], api.replay
    )
    require(station._hashes(folder) == pins, "archives changed")
    return dict(
        session=key,
        mode=STATION[key],
        ledger=ledger,
        skips=sum(x.skipped for x in timeline),
        stages=score(stages, labels, processing),
        paths=av.decompose(joined, timeline, delivery),
        projection=projection,
    )


def station_data(repo: Path, folders: list[Path], worker: prior.Worker) -> dict:
    from clock_observer import station
    from verification.stability_study import STATION

    require(
        len(folders) == len({ca.local(f) for f in folders}) == 5,
        "five sessions required",
    )
    seen: set[str] = set()
    with station.upstream(ca.local(repo)) as api:
        sessions = [session(f, api, seen, worker) for f in folders]
    require(seen == set(STATION), "station roster")
    return dict(
        sessions=sorted(sessions, key=lambda v: v["ledger"]["attempts"]),
        pin=station.PIN,
    )


def compare_data(trials: list[Path], others: list[Path], worker: prior.Worker) -> dict:
    inputs = sa.roster(trials, others)
    files = []
    with sa.build() as reader:
        pin = sha(reader.read_bytes())
        for role, f, key, pins in inputs:

            def read(name: str) -> list[dict]:
                p = ca.local(f / (name + ".jsonl"))
                require(p.stat().st_size <= 16 << 20, "sidecar limit")
                content = p.read_bytes()
                require(sha(content) == pins[p.name], "sidecar mismatch")
                return [json.loads(row) for row in content.splitlines()]

            live = read("live-observer")
            groups = checked(list(ar.records(live)), worker)
            require(sha(reader.read_bytes()) == pin, "changed reader")
            job = subprocess.run(
                [reader, ca.local(f / "tsf.etl")],
                cwd=reader.parent,
                capture_output=True,
                timeout=240,
            )
            require(not job.returncode and not job.stderr, "archive reader")
            old = sa.study(f, key, pins, job.stdout, role)
            starts, _, status = sa.unpack(job.stdout, read("raw-timing"))
            marks = [g.report.at for g in groups[20]]
            low, high = status["span"]
            coverage = max(low, live[0]["qpc"]), min(high, live[-1]["qpc"])
            summary, pairs = sd.template(starts, marks, coverage)
            joint, _ = sd.template(
                starts, marks, (coverage[0], min(coverage[1], sd.last_health(live)))
            )
            require(summary == old["sensitivity"]["all"], "template mismatch")
            roles = {a: "first" for _, a, b in pairs} | {
                b: "second" for _, a, b in pairs
            }
            files.append(
                dict(
                    trace=key,
                    kind=role,
                    intact=old["intact"],
                    control=old.get("control"),
                    trial_accepted=old.get("accepted"),
                    loss=old["loss"],
                    observer_close=old["observer_close"],
                    transport=summary,
                    joint=joint,
                    stages=score(groups, [roles.get(t, "other") for t in marks], {}),
                )
            )
    require(inputs == sa.roster(trials, others), "comparison evidence changed")
    return dict(files=files, roster=sa.ROSTER)


def run(
    mode: str,
    worker: prior.Worker,
    *,
    repo: Path | None = None,
    folders: list[Path] | None = None,
    trials: list[Path] | None = None,
    others: list[Path] | None = None,
) -> dict:
    sd.check_constants()
    modules: list[Any] = [cp, es, av, ar, sd, sa, ca, prior, ar.number, require, encode]
    paths = [SOURCE, PLAN, PLAN.with_name("COMMAND-B14.11A.md"), Path(__file__)]
    if mode != "simulate":
        from clock_observer import (
            capture_records,
            station,
            soc_clock,
            station_delivery,
            station_cadence,
        )
        from verification import (
            cadence_study,
            phase_study,
            capture_identity_study,
            stability_study,
            delivery_study,
            soc_study,
        )

        modules.extend(
            [
                capture_records,
                station,
                soc_clock,
                station_delivery,
                station_cadence,
                cadence_study,
                phase_study,
                capture_identity_study,
                stability_study,
                delivery_study,
                soc_study,
            ]
        )
    if mode == "compare":
        paths.append(sa.SOURCE)
    paths.extend(Path(inspect.getfile(m)) for m in modules)
    pins = {p.name: sha(p.read_bytes()) for p in paths}
    examples = controls(worker)
    data = None
    if mode == "station" and repo and folders and not trials and not others:
        data = station_data(repo, folders, worker)
    elif mode == "compare" and trials and others and not folders and not repo:
        data = compare_data(trials, others, worker)
    else:
        require(
            mode == "simulate"
            and all(x is None for x in (repo, folders, trials, others)),
            "one mode",
        )
    require(pins == {p.name: sha(p.read_bytes()) for p in paths}, "changed source")
    return dict(
        schema="wht/evidence-availability-v1",
        mode=mode,
        sources=pins,
        controls=examples,
        historical=data,
        application_use=None,
        physical_capture=None,
        utc_error_ns=None,
        qualified=False,
        change_policy=False,
        acquisition_authorized=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--simulate", action="store_true")
    option.add_argument("--station", type=Path, nargs=5)
    option.add_argument("--controls", type=Path, nargs=3)
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--other", nargs=8, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        require(
            bool(args.wht) == bool(args.station)
            and bool(args.other) == bool(args.controls),
            "partial inputs",
        )
        mode = "simulate" if args.simulate else "station" if args.station else "compare"
        with build() as worker:
            result = run(
                mode,
                worker,
                repo=args.wht,
                folders=args.station,
                trials=args.controls,
                others=args.other,
            )
        write_once(ca.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Stage parity, projection, witness or timeline check failed.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Availability replay refused (%s). Check inputs, Git objects, toolchain and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
