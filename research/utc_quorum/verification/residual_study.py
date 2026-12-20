"""B14.2 offline holdover study. No acquisition or change to the serving clock."""

from __future__ import annotations

import argparse
import inspect
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    application as app,
    model,
    prelude_evidence,
    residual as r,
    residual_series as rs,
    stability,
    station,
)
from clock_observer.application import require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from clock_observer.witness import canonical
from verification import (
    reference_replay,
    residual_fixture,
    stability_study as old,
)
from verification.reference_replay import local_report

LOCAL = "f05724be5b2e1bb6aabbaa2391da7c0d9130077ea5caf96055c8770e753e883f"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.2.md"


def desktop(path: Path, label: str) -> dict:
    rec = old.b1_record(path, label)
    epochs = [p.epoch if p.state != "invalid" else 0 for p in rec.points]
    return dict(
        seal=old.B1[label],
        label=label,
        **rs.run(rs.windows(rec.rows, epochs, 40, rec.plan["count"], 40)),
    )


def monitor(trial: Path, watch: Path) -> dict:
    old.seal(trial, old.B8)
    old.seal(watch, old.PASSIVE)
    series = prelude_evidence.load_trial(trial, watch)
    w = series.watch
    require(series.seal == old.B8 and w.seal == old.PASSIVE, "changed B8 inputs")
    workers = []
    for run in series.runs:
        job = run.trace.arm.receipt["worker"]
        if job is not None:
            workers.append((job["start_ns"], job["end_ns"]))
    # Same B13.2 segmentation. Status cannot train a cut until it has arrived.
    labels = []
    active = []
    arrivals = []
    for row, pt, status, epoch in zip(
        w.clock.rows, w.clock.points, w.samples, w.labels, strict=True
    ):
        tag = old.phase(row.reads[0][0], status.battery_end, workers)
        valid = (
            tag is not None
            and pt.state != "invalid"
            and epoch
            and row.power == ("ac" if status.line == 1 else "battery")
        )
        labels.append((pt.epoch, epoch, tag) if valid else None)
        active.append(bool(tag and tag % 2))
        arrivals.append(status.battery_end)
    line = rs.windows(
        w.clock.rows,
        labels,
        4,
        w.clock.plan["count"],
        4,
        arrivals=arrivals,
        workers=active,
    )
    return dict(
        seal=old.B8,
        watch=old.PASSIVE,
        label="passive",
        workers=len(workers),
        **rs.run(line),
    )


def short_runs(folder: Path) -> list[dict]:
    old.seal(folder, LOCAL)
    verified = local_report(folder)
    raw = _bytes(folder / "complete.json")
    require(
        verified["sufficient"] and sha(raw) == verified["seal"] == LOCAL,
        "wrong B13.3 receipt",
    )
    periods = []
    for n, item in enumerate(canonical(raw)["periods"], 1):
        data = _bytes(folder / f"period-{n}.json", 4_000_000)
        require(sha(data) == item["sha256"], "period changed after replay")
        events, summary = reference_replay.replay(canonical(data))
        epochs = []
        rows = []
        releases = {}
        m = model.Model()
        for i, event in enumerate(events):
            if event is None:
                continue
            pt = m.push(event.wall)
            rows.append(event.wall)
            epochs.append(pt.epoch if pt.state != "invalid" else 0)
            pub = event.reply.publication
            value = event.reply.value
            releases[i] = rs.Release(
                event.q,
                event.status,
                value.guard if value else None,
                pub.snapshot.expiry if pub else None,
            )
        line = rs.windows(rows, epochs, 4, len(events), 1, releases=releases)
        periods.append(
            dict(label=summary["label"], period_sha256=item["sha256"], **rs.run(line))
        )
    return periods


def stations(repo: Path, paths: list[Path]) -> list[dict]:
    require(
        len(paths) == len({p.resolve(strict=True) for p in paths}) == len(old.STATION),
        "station roster",
    )
    results: dict[str, dict] = {}
    with station.upstream(repo) as api:
        for path in paths:
            track = station.load_station(path, api)
            key = sha(encode(track.digests))
            require(
                key in old.STATION and key not in results,
                "different or repeated station",
            )
            n = track.audit["requests"]
            results[key] = dict(
                evidence=key,
                label=old.STATION[key],
                screen=track.audit["screen"],
                rejected=track.audit["rejected"],
                losses=track.audit["own_losses"],
                **rs.run(rs.station(track.samples, track.hz, n)),
            )
    return [results[k] for k in sorted(results)]


def improves(cell: dict) -> bool:
    if not cell["n"]:
        return False
    contenders = cell["methods"]
    a = contenders["adaptive"]
    others = [m for k, m in contenders.items() if k != "adaptive"]
    return bool(others) and all(
        a["error_ns"]["abs_p95"] < v["error_ns"]["abs_p95"]
        and a["upper_ns"]["abs_p95"] < v["upper_ns"]["abs_p95"]
        and a["error_ns"]["abs_max"] <= v["error_ns"]["abs_max"]
        for v in others
    )


def historical(
    b1: Path,
    trial: Path,
    watch: Path,
    local: Path,
    wht: Path,
    station_paths: list[Path],
) -> dict:
    primary = [desktop(b1 / label, label) for label in old.B1] + [monitor(trial, watch)]
    short = short_runs(local)
    tsf = stations(wht, station_paths)
    checks = {}
    for lane in ("open", "assisted"):
        cells = {
            f"{row['label']}_{x['lag']}": improves(x[lane])
            for row in primary
            for x in row["horizons"]
            if x["lag"] in (5, 60)
        }
        checks[lane] = dict(
            cells=cells, advance=len(cells) == 6 and all(cells.values())
        )
    unsupported = []
    for group, records in (("primary", primary), ("short", short), ("station", tsf)):
        for row in records:
            cells_to_check = (
                row["horizons"] if group == "primary" else row["horizons"][:1]
            )
            for point in cells_to_check:
                if not point["open"]["n"]:
                    unsupported.append(
                        dict(
                            lane=group,
                            lag=point["lag"],
                            evidence=row["evidence"]
                            if group == "station"
                            else row["label"],
                        )
                    )
    return dict(
        primary=primary,
        short=short,
        receipt=LOCAL,
        stations=tsf,
        station_pin=station.PIN,
        decision=checks,
        unsupported=unsupported,
        sufficient=not unsupported,
    )


def report(inputs: dict[str, Any] | None = None) -> dict:
    files = [
        Path(__file__),
        *(
            Path(inspect.getfile(m))
            for m in (
                r,
                rs,
                app,
                model,
                prelude_evidence,
                stability,
                station,
                old,
                residual_fixture,
                reference_replay,
            )
        ),
    ]
    pins = {f.name: sha(f.read_bytes()) for f in files}
    policy = sha(PLAN.read_bytes())
    demo = residual_fixture.controls()
    history = historical(**inputs) if inputs is not None else None
    require(
        policy == sha(PLAN.read_bytes())
        and all(sha(f.read_bytes()) == pins[f.name] for f in files),
        "study source changed during execution",
    )
    return dict(
        schema="wht/residual-study-v1",
        kind="historical" if history else "synthetic",
        plan_sha256=policy,
        sources=pins,
        synthetic=demo,
        history=history,
        sufficient=history["sufficient"] if history else True,
        horizon_units=list(r.HORIZONS),
        illustrative_guard_ns=r.START,
        hypothesis_ppt=r.FLOOR,
        app_cap_ns=app.CAP,
        live_nominal_ppm=app.PPM,
        calibrated_rate_ppm=None,
        utc_error_ns=None,
        independent_events=0,
        change_guard=False,
        campaign_pass=False,
        limits="Conditional relative diagnostics. Assisted scores consume later telemetry. No physical UTC or release authority.",
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--simulate", action="store_true")
    p.add_argument("--output", required=True, type=Path)
    keys = ("b1", "trial", "watch", "local", "wht")
    for key in keys:
        p.add_argument("--" + key, type=Path)
    p.add_argument("--station", type=Path, nargs=5)
    args = p.parse_args()
    paths = {key: getattr(args, key) for key in keys}
    paths["station_paths"] = args.station
    if (args.simulate and any(paths.values())) or (
        not args.simulate and not all(paths.values())
    ):
        p.error("choose --simulate alone or supply the complete historical cohort")
    try:
        result = report(None if args.simulate else paths)
        write_once(args.output, encode(result))
        if not result["sufficient"]:
            logging.warning(
                "Insufficient coverage. Retain the report and inspect history.unsupported."
            )
            return 3
        return 0
    except (ArithmeticError, reference_replay.b12.Disagreement):
        logging.error("Residual calculation or release replay disagreed.")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Study refused (%s). Verify cohort, seals, full history and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
