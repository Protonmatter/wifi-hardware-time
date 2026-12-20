"""Reproduce the B13.2 fixed historical cohort offline. Never start a collector."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from dataclasses import asdict
import logging
from pathlib import Path
import subprocess
import sys

from clock_observer import (
    capture,
    holdover,
    power,
    prelude_evidence,
    stability as s,
    station,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.model import NS, Policy
from clock_observer.native import _require
from clock_observer.placement_evidence import _bytes
from utc_quorum.exchange import load_run
from verification import application_study

# The question concerns these recordings, not an interchangeable directory
# with the same label. Bind the outer seals and revalidate their contents.
B1 = {
    "idle": "05cf8504e7f0de000098b989e144a282e1bc3c359e9d484d43b2ad1175b4fbdf",
    "loaded": "9c00815ffeede5739aa2bae5978691e42d5d84ae86559d40ba88d0668ed92d98",
}
B8 = "44eddb3957992197c09bbaf79bfa48fc9a4298c5c36cf231205fdfdeb5bd80d4"
PASSIVE = "19fd27d3e9421ea480fdb15f34b0d166279afe26d2610a13163ad2181b40bb4b"
PILOT = "576900dff3efbb799b2aff407c1aac9c0c0403d9c2192ac4224fa2a13ed5e006"
PILOT_RECORDS = "63aba556eb950c4dbf78ce24cd3265dd9842ccc413b7fa2b594e06008a80abbd"
STATION = {
    "897d1ad6ba5de7a9d0b191da1d31604311a013d5cface52acf1db3d4cbc93eff": "idle",
    "a8174f21ba1ee92c47776dcce96133c9cea77b3ddd388a5c54b305e8c32575b7": "load",
    "23db893db30bc395fd254339317ff3953cf8e8e343a667769da88c558eaa0a1f": "idle",
    "028431695cc89cbc1e33d0b7d735431c5306ae9663ab52fd5f4a2ec4386b95fd": "idle",
    "e546b2a21e618fdb4725d74b25505f9aad3f9f0f87ab09449ba75bfef066cbde": "idle",
}


def seal(path: Path, expected: str) -> None:
    _require(sha(_bytes(path / "complete.json")) == expected, "changed recording seal")


def b1_record(path: Path, label: str) -> capture.Record:
    seal(path, B1[label])
    _require(
        (path / "observations.jsonl").stat().st_size <= 24_000_000
        and (path / "plan.json").stat().st_size <= 64000,
        "B1 size",
    )
    rec = capture.read(path)
    design = rec.plan
    _require(
        design["label"] == label
        and design["seconds"] == 480
        and design["qpc_hz"] == 10**7
        and design["period_ns"] == NS // 40
        and design["reads"] == 7
        and not design["watch"]
        and encode(design["policy"]) == encode(asdict(Policy()))
        and sha(encode(rec.complete)) == B1[label],
        "B1 schedule or identity",
    )
    return rec


def phase(begin: int, end: int, workers: list[tuple[int, int]]) -> int | None:
    """Distinct IDs for every run and gap. Never bridge a brief worker restart."""
    edges = [v for w in workers for v in w]
    _require(
        begin <= end and all(a < b for a, b in zip(edges, edges[1:])), "worker order"
    )
    i = bisect_right(edges, begin)
    return i if i == bisect_right(edges, end) else None


def interval(line: s.Trace, begin: int, end: int, stride: int = 4) -> dict:
    """Use wholly contained scheduled one-second windows. Empty spans stay empty."""
    samples = []
    for i, a in enumerate(line.rows):
        if not begin <= a.best[0] < end or i == 0:
            continue
        # Use only the original slot grid, never interpolated readings.
        if a.slot % stride or i + stride >= len(line.rows):
            continue
        if line.rows[i + stride].best[1] <= end and line.supports(i, i + stride):
            samples.append(line.measure(i, i + stride))
    return dict(eligible_span_ns=max(0, end - begin), **s.windows_summary(samples))


def recovery(
    line: s.Trace, workers: list[tuple[int, int]], stride: int = 4
) -> list[dict]:
    end = line.rows[-1].best[1]
    out = []
    for i, (a, b) in enumerate(workers):
        stop = workers[i + 1][0] if i + 1 < len(workers) else end
        out.append(
            dict(
                worker=i + 1,
                before=interval(line, max(a, b - 30 * NS), b, stride),
                early=interval(line, b, min(stop, b + 30 * NS), stride),
                late=interval(line, b + 30 * NS, min(stop, b + 120 * NS), stride),
            )
        )
    return out


def local(
    record: capture.Record, line: s.Trace, active: list[bool] | None = None
) -> dict:
    grid = record.plan
    scales = [
        s.local_scale(line, grid["period_ns"], grid["count"], ms, active)
        for ms in s.HORIZONS_MS
    ]
    return dict(
        samples=len(record.rows),
        segments=len(set(line.segment) - {0}),
        clock_epochs=record.complete["summary"]["epochs"],
        breaks=record.complete["summary"]["breaks"],
        missed=record.complete["summary"]["missed"],
        scales=scales,
        adjustment_disabled=sum(r.disabled for r in record.rows),
    )


def desktop(path: Path, label: str) -> dict:
    r = b1_record(path, label)
    line = s.Trace(r.rows, [v.epoch if v.state != "invalid" else 0 for v in r.points])
    return dict(label=label, seal=B1[label], **local(r, line))


def monitor(path: Path, watch: Path) -> dict:
    seal(path, B8)
    seal(watch, PASSIVE)
    series = prelude_evidence.load_trial(path, watch)
    w = series.watch
    _require(series.seal == B8 and w.seal == PASSIVE, "different B8 pair")
    workers = []
    for run in series.runs:
        job = run.trace.arm.receipt["worker"]
        if job is not None:
            workers.append((job["start_ns"], job["end_ns"]))
    labels = []
    states = []
    for row, pt, status, epoch in zip(
        w.clock.rows, w.clock.points, w.samples, w.labels, strict=True
    ):
        tag = phase(row.reads[0][0], status.battery_end, workers)
        valid = (
            tag is not None
            and pt.state != "invalid"
            and epoch
            and row.power == ("ac" if status.line == 1 else "battery")
        )
        labels.append((pt.epoch, epoch, tag) if valid else None)
        states.append((bool(tag and tag % 2), status.discharging))
    line = s.Trace(w.clock.rows, labels)
    groups = []
    for active in (False, True):
        for flag in (0, 1):
            use = [
                line.measure(i, i + 4)
                for i, r in enumerate(line.rows)
                if r.slot % 4 == 0
                and states[i] == (active, flag)
                and line.supports(i, i + 4)
            ]
            groups.append(
                dict(worker=active, discharging=flag, **s.windows_summary(use))
            )

    transitions = []
    for i, epoch in enumerate(w.labels):
        if not i or not epoch or not w.labels[i - 1] or w.labels[i - 1] == epoch:
            continue
        left, right = w.samples[i - 1], w.samples[i]
        # Clip to the contiguous side, even when the flag soon reverts.
        j = i - 1
        while j and line.segment[j] and line.segment[j - 1] == line.segment[j]:
            j -= 1
        k = i
        while (
            k + 1 < len(line.rows)
            and line.segment[k]
            and line.segment[k + 1] == line.segment[k]
        ):
            k += 1
        transitions.append(
            dict(
                slot=right.slot,
                line_changed=left.line != right.line,
                discharging=[left.discharging, right.discharging],
                before=interval(
                    line,
                    max(line.rows[j].best[0], left.battery_end - 30 * NS),
                    left.battery_end,
                ),
                after=interval(
                    line,
                    right.battery_end,
                    min(line.rows[k].best[1], right.battery_end + 30 * NS),
                ),
            )
        )
    summary = power.summary(w.samples)
    return dict(
        seal=B8,
        watch=PASSIVE,
        **local(w.clock, line, [active for active, _ in states]),
        workers=len(workers),
        status={
            key: summary[key]
            for key in (
                "epochs",
                "invalid",
                "stale",
                "reported_ac",
                "line_changes",
                "changes",
            )
        },
        strata_1s=groups,
        power_boundaries=transitions,
        recovery=recovery(line, workers),
    )


def stations(repo: Path, paths: list[Path]) -> list[dict]:
    _require(
        len(paths) == len({p.resolve(strict=True) for p in paths}) == len(STATION),
        "station roster",
    )
    result = []
    seen = set()
    with station.upstream(repo) as api:
        for folder in paths:
            track = station.load_station(folder, api)
            key = sha(encode(track.digests))
            _require(key in STATION and key not in seen, "unknown or reused session")
            seen.add(key)
            n = track.audit["requests"]
            result.append(
                dict(
                    evidence=key,
                    label=STATION[key],
                    hz=track.hz,
                    requests=n,
                    accepted=len(track.samples),
                    rejected=track.audit["rejected"],
                    losses=track.audit["own_losses"],
                    screen=track.audit["screen"],
                    scales=[
                        s.station_scale(track.samples, track.hz, n, lag)
                        for lag in s.LAGS
                    ],
                )
            )
    return sorted(result, key=lambda r: r["evidence"])


def pilot(path: Path) -> dict:
    raw = _bytes(path, 2_000_000)
    _require(
        sha(raw) == PILOT_RECORDS
        and application_study.pilot(path)["evidence"] == PILOT,
        "pilot identity",
    )
    rows, warnings = load_run(path, raw)
    _require(
        len(rows) == 40 and not warnings and all(r.ok for r in rows), "incomplete pilot"
    )
    packets = [holdover.Packet(r.q1_ns, r.t2_ns, r.t3_ns, r.q4_ns) for r in rows]
    return dict(
        evidence=PILOT,
        models=[holdover.certificate(packets, m) for m in (0, 10_000_000)],
    )


def study(
    b1: Path,
    trial: Path,
    watch: Path,
    network: Path,
    wht: Path,
    station_paths: list[Path],
) -> dict:
    sources = [
        Path(x)
        for x in (
            __file__,
            s.__file__,
            holdover.__file__,
            station.__file__,
            application_study.__file__,
        )
    ]
    pins = {f.name: sha(f.read_bytes()) for f in sources}
    plan = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B13.2.md"
    b1_runs = [desktop(b1 / label, label) for label in B1]
    b8 = monitor(trial, watch)
    radio = stations(wht, station_paths)
    network_result = pilot(network)
    enough = (
        all(any(t["n"] for t in v["scales"]) for v in [*b1_runs, b8])
        and all(any(t["forecasts"] for t in v["scales"]) for v in radio)
        and all(v["feasible"] for v in network_result["models"])
    )
    return dict(
        schema="wht/stability-study-v1",
        plan_sha256=sha(plan.read_bytes()),
        sources=pins,
        b1=b1_runs,
        b8=b8,
        station_pin=station.PIN,
        screen_ppm=100,
        stations=radio,
        pilot=network_result,
        sensitivity=holdover.sensitivity(),
        sufficient=enough,
        change_rate_limit=False,
        retained_ppm=holdover.PPM,
        calibrated_rate_ppm=None,
        utc_error_ns=None,
        campaign_pass=False,
        limits="Offline relative rates. ppt is parts per trillion. median2 is twice the signed median. No independent UTC reference.",
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("b1", "trial", "watch", "network", "wht", "output"):
        p.add_argument("--" + flag, required=True, type=Path)
    p.add_argument("--station", type=Path, nargs=5, required=True)
    a = p.parse_args()
    try:
        report = study(a.b1, a.trial, a.watch, a.network, a.wht, a.station)
        write_once(a.output, encode(report))
        return 0 if report["sufficient"] else 3
    except (ArithmeticError, application_study.Disagreement):
        logging.error("B13.2 mathematical check failed")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Study refused (%s). Check the original B1, B8, pilot and station inputs, full history and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
