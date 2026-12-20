"""B14.9A. Pinned station contexts, joint histories and generated discriminators."""

from __future__ import annotations

import argparse
from dataclasses import replace
from fractions import Fraction as F
import inspect
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import source_discrimination as sd
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.9A.md"


def controls() -> dict:
    sample = sd.Evidence(
        5, 5, "solicited", 101, 1, 4, 80, 110, 104, "independent", 1000, 2
    )
    changes: dict[str, dict] = {
        "original": {},
        "changed_class": {"report_class": "autonomous"},
        "bank": {"bank": 2},
        "step": {"offset_ps": 9999},
        "aged": {"event": 99},
        "unknown": {"origin": "same_report"},
        "wrong_generation": {"generation": 3},
        "not_yet_known": {"available": 106},
        "expired": {"until": 101},
        "token": {"echo": 7},
    }
    outcomes = {
        name: sd.discriminate(
            replace(sample, **fields),
            5,
            105,
            4,
            1,
            1000,
            earliest=100,
            expected_class="solicited",
        )
        for name, fields in changes.items()
    }
    if list(outcomes.values()) != [
        "compatible",
        "different_class",
        "different_bank",
        "different_offset",
        "stale",
        *(["unresolved"] * 5),
    ]:
        raise ArithmeticError("evidence discriminator")
    # Same observed T and Q, different unobserved decomposition.
    decompositions = [(10 + c, 20 - c) for c in (-100, 0, 100)]
    if {70 + d + o for d, o in decompositions} != {100}:
        raise ArithmeticError("decomposition")
    return dict(
        discrimination=outcomes,
        offset_decompositions=decompositions,
        trigger_evidence=False,
        physical_evidence=False,
    )


def segment(points: list[sd.Point], first: set[int]) -> dict:
    comparisons = []
    indices = sorted(first)
    for i, j in zip(indices, indices[1:]):
        a, b = points[i], points[j]
        # Descriptive rate under the fixed +38 ppm duration convention.
        ppm = 10**6 * (F((b.tsf - a.tsf) * 10**6, (b.soc - a.soc) * 1_000_038) - 1)
        comparisons.append(
            dict(
                rate_ppm=[ppm.numerator, ppm.denominator],
                compatible={
                    str(r): (b.tsf - a.tsf + 26) * 10**12
                    >= (b.soc - a.soc - 1) * sd.SLOW * (sd.PPM - r)
                    and (b.tsf - a.tsf - 26) * 10**12
                    <= (b.soc - a.soc + 1) * sd.FAST * (sd.PPM + r)
                    for r in (100, 200)
                },
            )
        )
    models = {}
    for rate in (100, 200):
        for jump in (0, 25):
            outer = sd.solve(points, first, rate, jump, True)
            center = sd.solve(points, first, rate, jump, False)
            if not {v["mask"] for v in center["solutions"]} <= {
                v["mask"] for v in outer["solutions"]
            }:
                raise ArithmeticError("relaxation")
            anchors = [v for v in points if v.lo is not None]
            models[f"{rate}/{jump}"] = dict(
                outer=outer,
                center=center,
                anchor_outer=sd.model(anchors, frozenset(), rate, jump, True)
                is not None,
                anchor_center=sd.model(anchors, frozenset(), rate, jump, False)
                is not None,
            )
    return dict(
        count=len(points),
        extra=sum(p.lo is None for p in points),
        first_comparisons=comparisons,
        models=models,
    )


def session(folder: Path, api: Any, seen: set[str]) -> dict:
    from clock_observer import capture_records as cr, soc_clock as sc, station
    from verification import (
        cadence_study as cadence,
        capture_identity_study as identity,
        phase_study as phase,
    )
    from verification.stability_study import STATION

    key, rows, _, _, _ = cadence._measure(folder, api, seen)
    pins = station._hashes(folder)
    require(sha(encode(pins)) == key, "session changed")

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, pins, name + ".jsonl")

    requests, slots, live, raw, beacons = map(
        read, ("requests", "sampler-schedule", "live-observer", "raw-timing", "beacons")
    )
    require(
        raw[0]["kind"] == "header"
        and raw[0]["clock_type"] == 1
        and raw[0]["perf_frequency_hz"] == sc.HZ
        and raw[0]["events_lost"] == raw[0]["buffers_lost"] == 0
        and raw[-1]["kind"] == "summary"
        and raw[-1]["process_status"] == raw[-1]["close_status"] == 0
        and bool(beacons),
        "trace coverage",
    )
    commands, groups = cr.parse(raw[1:-1], [v for v in live if v["kind"] in cr.FIELDS])
    ledger = identity.account(commands, groups, requests, slots, rows)
    identity.context(live)
    scheduled = {v["report_raw_qpc"] for v in slots}
    extra = {
        v.at: sd.Point(v.at, v.tsf, v.soc) for v in groups if v.at not in scheduled
    }
    times = list(extra)
    sd.ordered(times)
    require(
        len(times) == ledger["unassigned"] and len(times) % 2 == 0,
        "unassigned population",
    )
    first, second = times[::2], times[1::2]
    pairs = [sd.pair(extra[a], extra[b]) for a, b in zip(first, second, strict=True)]
    consumed: set[int] = set()
    parts = []
    for group in sc.segments(rows):
        require(len(group) > 1, "singleton segment")
        inside = {k for k in times if group[0].hi < k < group[-1].hi}
        points = [sd.Point(x.hi, x.tsf, x.soc, x.lo) for x in group] + [
            extra[k] for k in inside
        ]
        points.sort(key=lambda p: p.at)
        parts.append(
            segment(points, {i for i, p in enumerate(points) if p.at in first})
        )
        consumed.update(inside)
    require(station._hashes(folder) == pins, "session changed during audit")
    return dict(
        session=key,
        mode=STATION[key],
        ledger=ledger,
        segments=parts,
        excluded=len(extra) - len(consumed),
        pairs=pairs,
        all_gaps_ticks=[b - a for a, b in zip(times, times[1:])],
        coverage=sd.cache_context(live, beacons, times),
        notification=sd.notifications(live, first, second, [v.hi for v in rows]),
        exclusion_counts={
            str(n): len(
                sd.candidates([v.at for v in groups], [c.at for c in commands], n)
            )
            for n in (2, 20, 100)
        },
    )


def report(repo: Path | None, folders: list[Path] | None) -> dict:
    require((repo is None) == (folders is None), "partial history")
    sd.check_constants()
    inputs = [
        PLAN,
        Path(__file__),
        Path(inspect.getfile(sd)),
        Path(inspect.getfile(ca)),
        Path(inspect.getfile(require)),
        Path(inspect.getfile(sd.number)),
    ]
    if folders is not None:
        from clock_observer import station, capture_records, soc_clock
        from verification import (
            cadence_study,
            capture_identity_study,
            phase_study,
            stability_study,
        )

        inputs.extend(
            Path(inspect.getfile(m))
            for m in (
                station,
                capture_records,
                soc_clock,
                cadence_study,
                capture_identity_study,
                phase_study,
                stability_study,
            )
        )
    pins = {p.name: sha(p.read_bytes()) for p in inputs}
    generated = controls()
    data = None
    if folders is not None and repo is not None:
        require(
            len(folders) == len({ca.local(x) for x in folders}) == 5,
            "five station folders",
        )
        seen: set[str] = set()
        with station.upstream(ca.local(repo)) as api:
            sessions = [session(f, api, seen) for f in folders]
        require(seen == set(stability_study.STATION), "archive roster")
        sessions.sort(key=lambda x: x["ledger"]["attempts"])
        data = dict(sessions=sessions, station_pin=station.PIN)
    require(pins == {p.name: sha(p.read_bytes()) for p in inputs}, "source changed")
    return dict(
        schema="wht/source-discrimination-v1",
        sources=pins,
        generated=generated,
        historical=data,
        qualified=False,
        physical_source=None,
        physical_skew_ps=None,
        acquisition_authorized=False,
        change_policy=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            args.simulate == (args.wht is None and args.station is None),
            "choose one mode",
        )
        ca.output_path(args.output)
        result = report(args.wht, args.station)
        write_once(ca.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Source controls or trajectory verification failed.")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Clock-source study refused (%s). Check inputs, Git history and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
