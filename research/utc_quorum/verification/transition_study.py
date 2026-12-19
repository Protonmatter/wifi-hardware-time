"""B14.10A. Offline station-clock projections and native receipt-only screening."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from fractions import Fraction as F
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
    scan_envelopes as en,
    source_discrimination as sd,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca, scan_archive as sa

SOURCE = Path(__file__).with_name("arrival_screen.cpp")
PLAN = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.10A.md"


@dataclass(frozen=True)
class Worker:
    exe: Path
    digest: str

    def invoke(self, data: bytes) -> subprocess.CompletedProcess[bytes]:
        require(
            len(data) <= 16 << 20 and sha(self.exe.read_bytes()) == self.digest,
            "native image or batch",
        )
        return subprocess.run(
            [self.exe], input=data, cwd=self.exe.parent, capture_output=True, timeout=45
        )

    def verify(self, items: Sequence[ar.Record], width: int) -> list[ar.Decision]:
        result = ar.replay(items, width)
        wire = f"{width} {len(items)}\n" + "".join(
            " ".join(map(str, x.words())) + "\n" for x in items
        )
        job = self.invoke(wire.encode("ascii"))
        expected = [" ".join(map(str, d.words())).encode("ascii") for d in result]
        if job.returncode or job.stderr or job.stdout.splitlines() != expected:
            raise ArithmeticError("native disagreement")
        return result


@contextmanager
def build() -> Iterator[Worker]:
    cc = ca.compiler()
    if not cc or (os.name == "nt" and Path(cc).name.lower() != "cl.exe"):
        raise OSError("C++17 toolchain required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        exe = root / ("receipt.exe" if os.name == "nt" else "receipt")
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
        yield Worker(exe, sha(exe.read_bytes()))


def generated() -> list[ar.Record]:
    cases = []
    for i in range(240):
        at = 2_000_000 + i * 10_000_380
        s = 40_000_000 + i * 1_000_000
        t = 10_000_000 + i * 1_000_038 + (7000 if i % 5 == 1 else 0)
        if i % 5 == 0:
            cases.append(ar.Record(ar.RESET, at - 1_200_000, at - 1_200_000, 0, 0))
        if i % 5 != 1:
            if i % 5 == 3:
                cases.append(ar.Record(ar.COMMAND, at - 2, at - 1, 0, 4))
            gap = 200_001 if i % 5 == 4 else 1
            cases.append(ar.Record(ar.COMMAND, at - gap, at, 0, 4))
        cases.extend(
            [
                ar.Record(ar.REPORT, at, at + 1, 0, t),
                ar.Record(ar.SOC, at + 1, at + 1, 0, s),
                ar.Record(ar.DELAY, at + 2, at + 1000, 0, (t - s) & ar.MASK),
            ]
        )
    return cases


def controls(worker: Worker) -> dict:
    a = en.Snapshot(
        (12, 13),
        15,
        (8, 9),
        18,
        "fixture",
        1,
        3,
        (0, 0),
        (0, 0),
        ((100, 100), (400, 400), (1000, 1000), (1300, 1300)),
        (0, 0),
    )
    b = replace(a, event=(20, 21), available=24, effective=(18, 19), expires=27)
    cases = {
        "switch": replace(b, selector=(0, 1)),
        "pulse": replace(b, global_ps=(300, 300)),
        "projection": replace(b, bias_ps=(300, 300)),
        "remap": replace(b, generation=4),
        "both": replace(b, selector=(0, 1), generation=4, global_ps=(-300, -300)),
        "crossing": replace(b, effective=(18, 21)),
        "future": replace(b, available=26),
        "same_pair": replace(b, provenance="derived"),
    }
    results = {k: en.transition(a, v, 25) for k, v in cases.items()}
    totals = [
        v.global_ps[0] + v.by_bank[2 * v.selector[0] + v.selector[1]][0] + v.bias_ps[0]
        for v in list(cases.values())[:3]
    ]
    if (
        totals != [400] * 3
        or results["both"]["total_changed"]
        or not results["both"]["bank_changed"]
        or any(results[k]["resolved"] for k in ("crossing", "future", "same_pair"))
    ):
        raise ArithmeticError("transition controls")
    events = generated()
    matched = sum(len(worker.verify(events, ms)) for ms in ar.WIDTHS)
    histories = {}
    for kind in ("switch", "pulse", "projection", "persistent"):
        first = cases["pulse" if kind == "persistent" else kind]
        second = replace(
            first if kind == "persistent" else a,
            event=(29, 30),
            available=31,
            effective=(27, 28),
            expires=36,
        )
        after = replace(
            second, event=(39, 40), available=41, effective=(36, 37), expires=50
        )
        history = (a, first, second, after)
        changes = [
            en.transition(x, y, y.available) for x, y in zip(history, history[1:])
        ]
        if [r.get("total_changed") for r in changes] != [
            True,
            kind != "persistent",
            False,
        ]:
            raise ArithmeticError("four-event history")
        histories[kind] = changes
    # A report with an apparently matching command can come from an autonomous
    # source as well. Identical diagnostics leave trigger ownership unresolved.
    return dict(
        native_matches=matched,
        changes=results,
        histories=histories,
        identical_totals_ps=totals,
        ownership_established=False,
    )


def score(
    decisions: Sequence[ar.Decision], labels: Sequence[str], slack: Sequence[int | None]
) -> dict:
    outcome = {}
    require(len(decisions) == len(labels) == len(slack) > 0, "ledger length")
    for label in sorted(set(labels)):
        rows = [
            (d, t)
            for d, k, t in zip(decisions, labels, slack, strict=True)
            if k == label
        ]
        age = sorted(d.elapsed for d, t in rows)
        prior = [t for d, t in rows if t is not None]
        table = Counter((d.proximity, d.residual) for d, t in rows)
        outcome[label] = dict(
            count=len(rows),
            # Rows: no recent command, one unused, multiple, repeated use.
            # Columns: unknown, compatible, excess, deficit.
            matrix=[[table[i, j] for j in range(4)] for i in range(4)],
            p95_ticks=age[(95 * len(age) + 99) // 100 - 1],
            min_ticks=age[0],
            max_ticks=age[-1],
            available={
                str(limit): [
                    sum(x + cost * 10 <= limit * 10 for x in age)
                    for cost in (0, 10, 100)
                ]
                for limit in (100, 2000)
            },
            processing_count=len(prior),
            by_processing=[sum(t >= cost * 10 for t in prior) for cost in (0, 10, 100)],
        )
    return outcome


def prefixes(live: Sequence[dict], worker: Worker) -> dict[int, list[ar.Decision]]:
    stream = list(ar.records(live))
    return {ms: worker.verify(stream, ms) for ms in ar.WIDTHS}


def station_session(
    folder: Path, api: Any, seen: set[str], worker: Worker
) -> tuple[dict, dict[str, list[en.Secant]]]:
    from clock_observer import capture_records as cr, soc_clock as sc, station
    from verification import (
        cadence_study as cadence,
        capture_identity_study as identity,
        phase_study as phase,
    )
    from verification.stability_study import STATION

    key, rows, _, _, _ = cadence._measure(folder, api, seen)
    pins = station._hashes(folder)
    require(key == sha(encode(pins)), "session identity")

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, pins, name + ".jsonl")

    live = read("live-observer")
    # The stream ends before the evaluator receives any scoring labels.
    answers = prefixes(live, worker)
    raw, slots, requests = map(read, ("raw-timing", "sampler-schedule", "requests"))
    commands, groups = cr.parse(raw[1:-1], [v for v in live if v["kind"] in cr.FIELDS])
    ledger = identity.account(commands, groups, requests, slots, rows)
    identity.context(live)
    require(
        raw[0]["clock_type"] == 1
        and raw[0]["perf_frequency_hz"] == sc.HZ
        and raw[0]["events_lost"]
        == raw[0]["buffers_lost"]
        == raw[-1]["process_status"]
        == raw[-1]["close_status"]
        == 0,
        "station header",
    )
    accepted = {r.hi for r in rows}
    finish = {v["report_raw_qpc"]: v["processing_finished_qpc"] for v in slots}
    other = {v.at: sd.Point(v.at, v.tsf, v.soc) for v in groups if v.at not in finish}
    require(len(other) % 2 == 0, "odd number of extras")
    first = set(list(other)[::2])
    labels = [
        ("accepted" if v.at in accepted else "late")
        if v.at in finish
        else ("first" if v.at in first else "second")
        for v in groups
    ]
    slack = [finish[v.at] - v.delivered if v.at in finish else None for v in groups]
    parts = []
    consumed: set[int] = set()
    fits: dict[str, list[en.Secant]] = {"outer": [], "center": []}
    segments = sc.segments(rows)
    for k, group in enumerate(segments, 1):
        chosen = [v for t, v in other.items() if group[0].hi < t < group[-1].hi]
        if not chosen:
            continue
        points = [sd.Point(r.hi, r.tsf, r.soc, r.lo) for r in group] + chosen
        points.sort(key=lambda p: p.at)
        indices = frozenset(i for i, p in enumerate(points) if p.at in first)
        item: dict = dict(
            segment=k, ordinary=len(points) - len(indices), alternate=len(indices)
        )
        for mode in fits:
            outer = mode == "outer"
            require(
                sd.model(points, indices, 200, 25, outer) is not None,
                "previous model changed",
            )
            item[mode], secant = en.analyze(points, indices, outer)
            if secant:
                fits[mode].append(secant)
        consumed.update(v.at for v in chosen)
        parts.append(item)
    require(
        consumed == set(other) and pins == station._hashes(folder),
        "lost extra or changed archive",
    )
    return dict(
        session=key,
        mode=STATION[key],
        ledger=ledger,
        segments=len(segments),
        occupied=parts,
        scores={
            str(ms): score(result, labels, slack) for ms, result in answers.items()
        },
    ), fits


def station_data(repo: Path, folders: list[Path], worker: Worker) -> dict:
    from clock_observer import station
    from verification.stability_study import STATION

    require(len(folders) == len({ca.local(f) for f in folders}) == 5, "session roster")
    seen: set[str] = set()
    with station.upstream(ca.local(repo)) as api:
        runs = [station_session(f, api, seen, worker) for f in folders]
    require(seen == set(STATION), "unknown station")
    sessions = sorted((s for s, _ in runs), key=lambda x: x["ledger"]["attempts"])
    combined = {}
    for mode in ("outer", "center"):
        values = [x for _, d in runs for x in d[mode]]
        require(len(values) == 3, "missing doublet")
        bands = [
            (F(*lo), F(*hi))
            for s in sessions
            for p in s["occupied"]
            for lo, hi in p[mode]["phase_us"]
        ]
        combined[mode] = dict(
            common_rates={str(j): en.common(values, j) for j in (0, 25)},
            rigid_offset_span_us=en.ratio(
                max(F(0), max(lo for lo, hi in bands) - min(hi for lo, hi in bands))
            ),
        )
    return dict(sessions=sessions, comparison=combined)


def comparison_data(trials: list[Path], other: list[Path], worker: Worker) -> dict:
    from clock_observer import capture_records as cr

    inputs = sa.roster(trials, other)
    output = []
    with sa.build() as reader:
        pin = sha(reader.read_bytes())
        for kind, folder, key, pins in inputs:

            def load(name: str) -> list[dict]:
                path = ca.local(folder / (name + ".jsonl"))
                require(path.stat().st_size <= 16 << 20, "companion size")
                data = path.read_bytes()
                require(sha(data) == pins[path.name], "companion changed")
                return [json.loads(line) for line in data.splitlines()]

            live = load("live-observer")
            answers = prefixes(live, worker)
            require(sha(reader.read_bytes()) == pin, "scanner changed")
            job = subprocess.run(
                [reader, ca.local(folder / "tsf.etl")],
                cwd=reader.parent,
                capture_output=True,
                timeout=240,
            )
            require(not job.returncode and not job.stderr, "archive scan failed")
            # Transport references use *all* reports. No command-screen labels.
            prior = sa.study(folder, key, pins, job.stdout, kind)
            raw = load("raw-timing")
            starts, _, status = sa.unpack(job.stdout, raw)
            _, groups = cr.parse(raw[1:-1], [v for v in live if v["kind"] in cr.FIELDS])
            lo, hi = status["span"]
            coverage = max(live[0]["qpc"], lo), min(live[-1]["qpc"], hi)
            summary, matches = sd.template(starts, [v.at for v in groups], coverage)
            joint, _ = sd.template(
                starts,
                [v.at for v in groups],
                (coverage[0], min(coverage[1], sd.last_health(live))),
            )
            require(
                summary == prior["sensitivity"]["all"], "transport reference changed"
            )
            ref = {a: "first" for _, a, _ in matches} | {
                b: "second" for _, _, b in matches
            }
            labels = [ref.get(v.at, "other") for v in groups]
            output.append(
                dict(
                    trace=key,
                    kind=kind,
                    intact=prior["intact"],
                    controls=prior.get("control"),
                    loss=prior["loss"],
                    transport=summary,
                    joint=joint,
                    trial_accepted=prior.get("accepted"),
                    scores={
                        str(ms): score(result, labels, [None] * len(groups))
                        for ms, result in answers.items()
                    },
                )
            )
    require(inputs == sa.roster(trials, other), "trace or companion changed")
    return dict(files=output, roster=sa.ROSTER)


def run(
    mode: str,
    worker: Worker,
    *,
    repo: Path | None = None,
    folders: list[Path] | None = None,
    trials: list[Path] | None = None,
    other: list[Path] | None = None,
) -> dict:
    sd.check_constants()
    files = [
        PLAN,
        SOURCE,
        Path(__file__),
        *(
            Path(inspect.getfile(o))
            for o in (en, ar, sd, ca, sa, sd.number, require, encode)
        ),
    ]
    if mode != "simulate":
        from clock_observer import capture_records, station, soc_clock
        from verification import (
            cadence_study,
            phase_study,
            capture_identity_study,
            stability_study,
        )

        files.extend(
            Path(inspect.getfile(o))
            for o in (
                capture_records,
                station,
                soc_clock,
                cadence_study,
                phase_study,
                capture_identity_study,
                stability_study,
            )
        )
    if mode == "compare":
        files.append(sa.SOURCE)
    pins = {p.name: sha(p.read_bytes()) for p in files}
    examples = controls(worker)
    data = None
    if mode == "station" and repo and folders and not trials and not other:
        data = station_data(repo, folders, worker)
    elif mode == "compare" and trials and other and not repo and not folders:
        data = comparison_data(trials, other, worker)
    else:
        require(
            mode == "simulate"
            and all(v is None for v in (repo, folders, trials, other)),
            "one input mode",
        )
    require(pins == {p.name: sha(p.read_bytes()) for p in files}, "source changed")
    return dict(
        schema="wht/transition-study-v1",
        mode=mode,
        sources=pins,
        controls=examples,
        historical=data,
        qualified=False,
        acquisition_authorized=False,
        application_use=None,
        physical_source=None,
        actual_skew_ps=None,
        classification_is_diagnostic=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--station", nargs=5, type=Path)
    mode.add_argument("--controls", nargs=3, type=Path)
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--other", nargs=8, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        require(
            bool(args.station) == bool(args.wht)
            and bool(args.controls) == bool(args.other),
            "incomplete roster",
        )
        study = (
            "simulate" if args.simulate else "station" if args.station else "compare"
        )
        with build() as worker:
            result = run(
                study,
                worker,
                repo=args.wht,
                folders=args.station,
                trials=args.controls,
                other=args.other,
            )
        write_once(ca.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Transition, native parity or endpoint witness check failed.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Transition study refused (%s). Check original files, Windows history, compiler and fresh output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
