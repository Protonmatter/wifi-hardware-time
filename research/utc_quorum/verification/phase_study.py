"""B14.4B offline Qualcomm latency decomposition. No device or clock access."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    capture_phase as cp,
    phase_windows as pw,
    soc_clock as sc,
    soc_replay,
    station,
)
from clock_observer.application import number, require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from verification import soc_study
from verification.stability_study import STATION

DOCS = Path(__file__).resolve().parents[1] / "docs"
MAX_BYTES = 12_000_000


def sidecar(folder: Path, digests: dict, name: str) -> list[dict]:
    data = _bytes(folder / name, MAX_BYTES)
    require(sha(data) == digests[name], "changed sidecar")
    return [json.loads(line) for line in data.splitlines()]


def cache(rows: list[dict]) -> list[tuple[int, int]]:
    values = []
    last = -1
    for r in rows:
        a, b, t = r["qpc_before"], r["qpc_after"], r["ap_tsf_us"]
        require(all(number(x) for x in (a, b, t)) and last < a <= b, "cache order")
        values.append((b, t))
        last = b
    return values


def bind(tag: sc.Tag, req: dict, slot: dict, receipt: int, delay: int) -> cp.Timing:
    shared = {
        "sequence": tag.seq,
        "qpc_request_before": tag.lo,
        "qpc_request_completed": req["qpc_request_completed"],
    }
    require(
        all(
            number(row[k]) and row[k] == v
            for row in (req, slot)
            for k, v in shared.items()
        ),
        "wrong request",
    )
    ready = req["controller_receipt_qpc"]
    done = slot["processing_finished_qpc"]
    require(
        all(
            number(x)
            for x in (
                slot["report_received_qpc"],
                slot["report_raw_qpc"],
                ready,
                receipt,
                delay,
                done,
            )
        )
        and slot["report_received_qpc"] == receipt
        and slot["report_raw_qpc"] == tag.hi
        and tag.lo <= req["qpc_request_completed"] <= ready <= done
        and tag.hi <= receipt <= delay
        and receipt <= done
        and tag.ready == max(delay, ready, tag.hi + 1),
        "wrong availability",
    )
    return cp.Timing(tag, req["qpc_request_completed"], ready, receipt, delay, done)


def session(
    folder: Path, api: Any, seen: set[str]
) -> tuple[dict, list[cp.Change], list[cp.Change]]:
    files = [folder / name for name in (*station.REQUIRED, "workload.json")]
    require(
        all(not p.exists() or p.stat().st_size <= MAX_BYTES for p in files),
        "oversized input",
    )
    key = sha(encode(station._hashes(folder)))
    require(key in STATION and key not in seen, "different or duplicated session")
    track = station.load_station(folder, api)
    require(sha(encode(track.digests)) == key, "changed recording")
    tags, _ = soc_study.extract(track, _bytes(folder / "raw-timing.jsonl", MAX_BYTES))

    def read(name: str) -> list[dict]:
        return sidecar(folder, track.digests, name + ".jsonl")

    requests = read("requests")
    schedule = read("sampler-schedule")
    beacons = cache(read("beacons"))
    live = read("live-observer")
    receipts = station.receipt_index(live)
    delays = api.replay.arrival_map(live)
    rows = [
        bind(r, requests[r.seq - 1], schedule[r.seq - 1], receipts[r.hi], delays[r.hi])
        for r in tags
    ]
    require(
        len(requests) == len(schedule) == len(tags) + track.audit["rejected"]
        and station._hashes(folder) == track.digests,
        "different session evidence",
    )
    seen.add(key)
    latency = cp.latencies(rows)
    geometry = pw.analyze(tags, beacons, latency["submit_to_analysis"]["max_ns"])
    train, test = cp.partition(rows, beacons)
    entry = dict(
        evidence=key,
        condition=STATION[key],
        requests=len(requests),
        accepted=len(tags),
        rejected=track.audit["rejected"],
        latency=latency,
        geometry=geometry,
        training=len(train),
        testing=len(test),
        excluded_triples=max(0, len(tags) - 2) - len(train) - len(test),
    )
    return entry, train, test


def historical(repo: Path, folders: list[Path]) -> dict:
    require(
        len(folders) == len({p.resolve(strict=True) for p in folders}) == len(STATION),
        "incorrect roster",
    )
    seen: set[str] = set()
    with station.upstream(repo) as api:
        cohort = [session(p, api, seen) for p in folders]
    cohort.sort(key=lambda t: t[0]["requests"])
    hours = [t for t in cohort if t[0]["requests"] > 3000]
    require(
        len(hours) == 2 and {v[0]["condition"] for v in hours} == {"idle", "load"},
        "hour labels",
    )
    cells = []
    for row, train, test in cohort:
        require(bool(train) and bool(test), "no continuous history")
        models = cp.learn(train)
        row["coefficients_ppm"] = {
            k: {f: round(v * 10**6) for f, v in fit.items()}
            for k, fit in models.items()
        }
        row["local"] = cp.evaluate(models, test)
        if row["requests"] > 3000:
            other, _, targets = next(
                t for t in hours if t[0]["condition"] != row["condition"]
            )
            row["transfer_to"] = other["condition"]
            row["transfer"] = cp.evaluate(models, targets)
            cells.extend([row["local"], row["transfer"]])
    common = sorted(
        set.intersection(
            *[{k for k, v in c["methods"].items() if v["advance"]} for c in cells]
        )
    )
    ambiguous = any(
        row["geometry"]["submission"].get("events_above_100", 0) for row, _, _ in hours
    )
    both_feasible = all(
        row["geometry"]["submission"]["feasible"] for row, _, _ in hours
    )
    width_pass = all(
        v["meets_thresholds"]
        for row, _, _ in hours
        for v in row["geometry"]["prior_submission"].values()
    )
    return dict(
        station_pin=station.PIN,
        sessions=[r for r, _, _ in cohort],
        advancing_models=common,
        ambiguity_witness=ambiguous,
        width_pass=width_pass,
        prior_histories_feasible=both_feasible,
        diagnostic_pass=bool(common) and width_pass and both_feasible and not ambiguous,
    )


def controls() -> dict:
    rows = []
    for i in range(120):
        change = (i * 17) % 83
        c = sc.HZ + i * 10_000_380 - change
        width = 2200 + 4 * change
        t = sc.Tag(
            i + 1,
            c - 300,
            c + width,
            c + width + 220_000,
            c,
            (i + 1) * 1_000_000,
            (i + 1) * 1_000_000,
        )
        rows.append(
            cp.Timing(
                t, c + 3500, c + 4000, c + width + 180_000, t.ready, t.ready + 100
            )
        )
    train, test = cp.partition(rows, [])
    model = cp.learn(train)
    score = cp.evaluate(model, test)
    tags = [r.tag for r in rows]
    witness = pw.witness(tags, [], True)
    match = (
        model["fraction"]["width"] * 4 == 1
        and score["methods"]["fraction"]["point"]["max_ns"] == 0
    )
    if not match or not witness["feasible"] or not witness["events_above_100"]:
        raise ArithmeticError("delay and phase controls disagree")
    return dict(
        matched_quarter=match,
        reported_changes=score,
        ambiguity=witness,
        illustrative_budget=pw.cadence(0),
    )


def report(repo: Path | None, folders: list[Path] | None) -> dict:
    require((repo is None) == (folders is None), "both history arguments required")
    sources = [
        Path(p)
        for p in (
            __file__,
            cp.__file__,
            pw.__file__,
            sc.__file__,
            soc_replay.__file__,
            soc_study.__file__,
            station.__file__,
        )
    ]
    return dict(
        schema="wht/capture-phase-v1",
        kind="synthetic" if repo is None else "historical",
        plan_sha256=sha((DOCS / "EXPERIMENT-B14.4B.md").read_bytes()),
        supplement_sha256=sha((DOCS / "PHASE-BOUND-B14.4B.md").read_bytes()),
        sources={p.name: sha(p.read_bytes()) for p in sources},
        controls=controls(),
        historical=historical(repo, folders) if repo and folders is not None else None,
        phase_identified=False,
        physical_bound_proven=False,
        utc_error_ns=None,
        change_clock=False,
        rate_range_ppm=[37, 39],
        tsf_allowance_ppm=200,
        jump_us=25,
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
        result = report(args.wht, args.station)
        write_once(args.output, encode(result))
        return 0 if args.simulate or result["historical"]["diagnostic_pass"] else 3
    except ArithmeticError:
        logging.error("Phase arithmetic or control disagreement")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Capture-phase study refused (%s). Check evidence, local objects and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
