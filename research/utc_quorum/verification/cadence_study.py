"""B14.5 offline timing design. No radio commands, settings or live clock."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    cadence_rates as rates,
    station_cadence as c,
    soc_clock as sc,
    station,
)
from clock_observer.application import number, require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from verification import phase_study as phase, soc_study
from verification.stability_study import STATION

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.5.md"
MIN_SPACING_TICKS = (
    c.HZ // 2
)  # reviewed controller on this branch. No live entry point.


def expressible(hz: int) -> bool:
    return c.tick(1, hz) >= MIN_SPACING_TICKS


def stress(hz: int) -> dict:
    """Same 60 s of attempted work. Busy slots can extend the modeled horizon."""
    n = 60 * hz
    result = {}
    for label in ("clean", "service", "stall", "loss"):
        costs = []
        for i in range(n):
            lost = label == "loss" and i in (10 * hz, 40 * hz, 40 * hz + 1, 40 * hz + 2)
            delay = (
                250
                if label == "clean"
                else (1_500_000 if label == "stall" and i == n // 2 else 300_000)
            )
            costs.append(c.Service(delay, not lost))
        result[label] = c.response(hz, costs, False)
    return result


def simulation() -> dict:
    matrix = c.analytic()
    selected = [
        v for v in matrix if v["placement_ns"] == 25_000 and v["rate_ppm"] == 200
    ]
    generated = [
        rates.generated(hz, truth, assumption)
        for hz in c.FREQUENCIES
        for truth in (-43, 43)
        for assumption in (200, 2)
    ]
    if any(v["outside"] for v in generated if v["assumed_ppm"] == 200) or not all(
        v["outside"] for v in generated if v["assumed_ppm"] == 2 and v["hz"] == 1
    ):
        raise ArithmeticError("synthetic trajectory mismatch")
    return dict(
        matrix=matrix,
        generated=generated,
        designs=[
            dict(
                hz=f,
                expressible=expressible(f),
                requirements=c.requirements(f),
                stress=stress(f),
            )
            for f in c.FREQUENCIES
        ],
        expressible=[f for f in c.FREQUENCIES if expressible(f)],
        ideal_all={k: [v["hz"] for v in selected if v[k]["all"]] for k in c.LANES},
    )


def costs(
    index: int, request: dict, slot: dict, receipt: int, delay: int, ok: bool
) -> tuple[c.Service, c.Service]:
    """Cost every submitted operation including late reports refused by the screen."""
    a = slot["qpc_request_before"]
    b = slot["report_raw_qpc"]
    end = slot["qpc_request_completed"]
    k = request["controller_receipt_qpc"]
    p = slot["processing_finished_qpc"]
    missed = slot["skipped_slots"]
    same = ("sequence", "qpc_request_before", "qpc_request_completed")
    require(
        all(
            number(x)
            for x in (
                index,
                a,
                b,
                end,
                k,
                receipt,
                delay,
                p,
                missed,
                slot["report_received_qpc"],
            )
        )
        and type(ok) is bool
        and index > 0
        and all(number(request[n]) and request[n] == slot[n] for n in same)
        and number(slot["sequence"])
        and slot["sequence"] == index
        and a <= end <= k <= p
        and a <= b <= receipt <= p
        and receipt <= delay
        and slot["report_received_qpc"] == receipt,
        "invalid archived service",
    )
    ready = max(k, delay, b + 1)
    return c.Service(ready - a, ok, missed), c.Service(max(ready, p) - a, ok, missed)


def _measure(
    folder: Path, api: Any, seen: set[str]
) -> tuple[str, list[sc.Tag], list[c.Service], list[c.Service], list[int]]:
    paths = [folder / f for f in (*station.REQUIRED, "workload.json")]
    require(
        all(not p.exists() or p.stat().st_size <= phase.MAX_BYTES for p in paths),
        "oversized input",
    )
    key = sha(encode(station._hashes(folder)))
    require(key in STATION and key not in seen, "unexpected or duplicate recording")
    track = station.load_station(folder, api)
    require(sha(encode(track.digests)) == key, "changed station recording")
    rows, _ = soc_study.extract(
        track, _bytes(folder / "raw-timing.jsonl", phase.MAX_BYTES)
    )

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, track.digests, name + ".jsonl")

    requests = read("requests")
    schedule = read("sampler-schedule")
    events = read("live-observer")
    receipts = station.receipt_index(events)
    delays = api.replay.arrival_map(events)
    tags = {r.seq: r for r in rows}
    require(
        len(schedule) == len(requests) == track.audit["requests"]
        and len(rows) == len(tags) == len(schedule) - track.audit["rejected"],
        "session population",
    )
    pair: list[c.Service] = []
    analysis: list[c.Service] = []
    starts: list[int] = []
    for i, (req, slot) in enumerate(zip(requests, schedule, strict=True), 1):
        t = slot["report_raw_qpc"]
        x, y = costs(i, req, slot, receipts[t], delays[t], i in tags)
        at = slot["qpc_request_before"]
        if i in tags:
            require(
                tags[i].ready == at + x.ticks and tags[i].hi == t, "receipt mismatch"
            )
        if starts:
            require(starts[-1] + analysis[-1].ticks < at, "overlapping service")
        starts.append(at)
        pair.append(x)
        analysis.append(y)
    require(station._hashes(folder) == track.digests, "changed session")
    seen.add(key)
    return key, rows, pair, analysis, starts


def _stats(ticks: list[int]) -> dict:
    v = sorted(ticks)
    return dict(
        min_ticks=v[0],
        median_ticks=v[(len(v) - 1) // 2],
        p95_ticks=v[(95 * len(v) - 1) // 100],
        max_ticks=v[-1],
    )


def session(folder: Path, api: Any, seen: set[str]) -> dict:
    key, rows, pair, analysis, starts = _measure(folder, api, seen)
    spans = [r.window for r in rows]
    narrowed = [s for group in sc.segments(rows) for s in sc.prefix(group)]

    def placement(windows: list[sc.Span]) -> dict:
        p = [(b - a) * 50 for a, b in windows]
        return dict(
            min_ns=min(p), at_zero_age_under_100=sum(c.reach(u, 200) >= 0 for u in p)
        )

    measured = dict(
        attempts=len(starts),
        accepted=len(rows),
        rejected=len(starts) - len(rows),
        recorded_skips=sum(item.skipped for item in pair),
        gaps=_stats([b - a for a, b in zip(starts, starts[1:])]),
        pair=_stats([v.ticks for v in pair]),
        analysis=_stats([v.ticks for v in analysis]),
        raw_placement=placement(spans),
        prefix_placement=placement(narrowed),
        necessary=rates.assess(rows),
    )
    virtual = []
    for hz in c.FREQUENCIES:
        virtual.append(
            dict(
                hz=hz,
                expressible=expressible(hz),
                analysis_over_period=sum(v.ticks * hz > c.HZ for v in analysis),
                pair_over_period=sum(v.ticks * hz > c.HZ for v in pair),
                **{
                    name + suffix: c.response(hz, items, holes)
                    for name, items in (("pair", pair), ("analysis", analysis))
                    for holes, suffix in ((False, "_packed"), (True, "_holes"))
                },
            )
        )
    return dict(
        evidence=key,
        label=STATION[key],
        measured=measured,
        virtual=virtual,
        interpolation=rates.interpolate(rows),
    )


def decision(sessions: list[dict]) -> dict:
    hours = [s for s in sessions if s["measured"]["attempts"] > 3000]
    require(
        len(hours) == 2 and {s["label"] for s in hours} == {"idle", "load"},
        "missing hour",
    )
    passed = {}
    for mode in ("pair_packed", "pair_holes", "analysis_packed", "analysis_holes"):
        passed[mode] = {
            lane: [
                f
                for i, f in enumerate(c.FREQUENCIES)
                if all(s["virtual"][i][mode][lane]["meets_995"] for s in hours)
            ]
            for lane in c.LANES
        }
    consistent = all(
        s["measured"]["necessary"]["host"]["pairs"] > 0
        and s["measured"]["necessary"]["host"]["excluded"]["200"] == 0
        for s in sessions
    )
    candidates = [
        f
        for f in c.FREQUENCIES
        if consistent
        and expressible(f)
        and all(f in v[k] for v in passed.values() for k in ("immediate", "settled"))
        and all(c.ideal(f, 25_000, 200)[k]["all"] for k in ("immediate", "settled"))
    ]
    return dict(
        both_hours=passed,
        nominal_200_consistent=consistent,
        numerical_candidates=candidates,
    )


def historical(repo: Path, folders: list[Path]) -> dict:
    require(
        len(folders) == len({f.resolve(strict=True) for f in folders}) == len(STATION),
        "need five original sessions",
    )
    seen: set[str] = set()
    with station.upstream(repo) as api:
        sessions = [session(f, api, seen) for f in folders]
    sessions.sort(key=lambda s: s["measured"]["attempts"])
    return dict(station_pin=station.PIN, sessions=sessions, decision=decision(sessions))


def report(repo: Path | None, folders: list[Path] | None) -> dict:
    require((repo is None) == (folders is None), "incomplete inputs")
    sources = [
        Path(p)
        for p in (
            __file__,
            c.__file__,
            rates.__file__,
            station.__file__,
            phase.__file__,
            sc.__file__,
            soc_study.__file__,
        )
    ]
    return dict(
        schema="wht/cadence-study-v1",
        plan_sha256=sha(PLAN.read_bytes()),
        supplement_sha256=sha(PLAN.with_name("INTERPOLATION-B14.5.md").read_bytes()),
        kind="synthetic" if repo is None else "historical_and_counterfactual",
        sources={f.name: sha(f.read_bytes()) for f in sources},
        assumptions=dict(
            qpc_hz=c.HZ,
            limit_ns=c.LIMIT_NS,
            jump_ns=25_000,
            quantization_ns=500,
            deadline_ticks=c.HZ // 2,
            primary_placement_ns=25_000,
            existing_ppm=200,
            min_configured_spacing_ticks=MIN_SPACING_TICKS,
        ),
        synthetic=simulation(),
        historical=historical(repo, folders) if repo and folders is not None else None,
        qualified=False,
        acquisition_authorized=False,
        utc_error_ns=None,
        change_policy=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--station", nargs=5, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            args.simulate == (args.wht is None and args.station is None),
            "choose one mode",
        )
        data = report(args.wht, args.station)
        write_once(args.output, encode(data))
        return (
            0
            if args.simulate or data["historical"]["decision"]["numerical_candidates"]
            else 3
        )
    except ArithmeticError:
        logging.error("B14.5 control or arithmetic disagreement")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Cadence study refused (%s). Check original inputs, pinned Git history and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
