"""B14.24B. Frozen receipts and positive validation-delay tolerances."""

from __future__ import annotations

import argparse
from collections import Counter
import logging
from pathlib import Path
import subprocess

from clock_observer import readiness24 as r, labels22, pace23 as records
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.labels22 import check
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    clock_archive as ca,
    interior23,
    labels22 as base,
    native22,
    pace23,
    pace_native23,
    study18,
    study20,
)

PLAN = "42ef6ad52dfea5173b5bcb8493a4197d334eaf737caf2ccde3698741a405b10d"
STARTUP = "7eddefbb2fcedec821739fd3a04ddf602da51f32d627cdc00a5a29e0a5d8d3b6"
INTERIOR = "40e2e921f2d8df07e501ef84cd81f92e361141396f2a67cbcf4a03db1f2e887e"


def pins() -> dict:
    root = Path(__file__).parents[1]
    require(
        sha((root / "docs/EXPERIMENT-B14.24.md").read_bytes()) == PLAN, "readiness plan"
    )
    return dict(
        plan=PLAN,
        prior=interior23.pins(),
        files={
            p.relative_to(root).as_posix(): sha(p.read_bytes())
            for p in (
                Path(__file__),
                Path(r.__file__),
                Path(interior23.__file__),
                Path(study18.__file__),
                Path(labels22.exact.__file__),
                Path(records.__file__),
            )
        },
    )


def historical(
    folder: Path, digest: str, exe: Path, streams: dict[str, Stream], inputs: dict
) -> dict:
    """Run the complete original audit before reusing any effective receipts."""
    require(digest in (STARTUP, INTERIOR), "original ledger")
    manifest = folder / "manifest.json"
    doc = study18.loaded(manifest, digest)
    source = pace23 if digest == STARTUP else interior23
    binding = dict(
        image=sha(exe.read_bytes()),
        sources=source.pins(),
        inputs=inputs,
        controls=sha(encode(pace23.controls(exe))),
    )
    work = source.schedule(streams)

    def verify() -> None:
        require(
            ca.digest(manifest, 4000000) == digest
            and source.pins() == binding["sources"]
            and sha(exe.read_bytes()) == binding["image"],
            "prior drift",
        )

    audit = pace23.ledger(exe, folder, digest, binding, work, verify)
    checked = 0
    summaries = {}
    for k, t in work.items():
        checked += audit["runs"][k]["offered"]
        if t.margin != 200000:
            continue
        raw = (folder / (k + ".txt")).read_bytes()
        require(sha(raw) == doc["transcripts"][k], "old trial changed")
        lines = raw.decode("ascii").splitlines()
        arrivals = {
            int(line.split()[1]): int(line.split()[2])
            for line in lines
            if line.startswith("Q ")
        }
        warm = int(lines[0].split()[4])
        lookup = r.Lookup(t.stream)
        stats: Counter[str] = Counter()
        affected = []
        for line in lines:
            if not line.startswith("E "):
                continue
            row = records._row(line)
            block = lookup.at(row.x, arrivals)
            result = block["decision"]
            stats[result] += 1
            check((row.state == "ok") == ("used" in block), "prior support")
            if row.state != "ok":
                continue
            check((row.low, row.high) == (block["low"], block["high"]), "old endpoints")
            if block["original"] > len(block["used"]):
                check(row.prefix <= warm + len(arrivals), "missing receipts")
                affected.append(
                    dict(
                        id=row.id,
                        old_width_ps=row.high - row.low,
                        new_width_ps=block.get("width_ps"),
                        observations=block["original"],
                        used=len(block["used"]),
                        omitted=block["original"] - len(block["used"]),
                        lower_change_ps=block.get("lower_change_ps"),
                        upper_change_ps=block.get("upper_change_ps"),
                        ready_minus_cutoff_ticks=row.ready - row.x - r.AS_OF,
                        frontier_to_compute_ticks=row.begin - row.frontier,
                        change=result,
                        completion_delta_ticks=row.done - row.deadline
                        if row.pop_seq
                        else None,
                    )
                )
        check(sum(stats.values()) == t.count, "old event count")
        summaries[k] = dict(counts=dict(stats), affected=affected)
    verify()
    return dict(manifest=digest, checked=checked, selected=summaries)


def check_native(exe: Path, stream: Stream, delay: int, expected: dict) -> None:
    """Independent C++ certificate and event answers with the common tail."""
    job = labels22.Job(
        stream,
        tuple(range(stream.start, stream.end, r.GRID)),
        lag=r.AS_OF,
        delay=r.COST + delay,
    )
    wire = native22.invoke(exe, job.request())
    audit = labels22.audit(job, wire)
    check(not audit["queue"]["counts"]["overload"], "native overflow")
    ticks = events = 0
    stop = stream.end - r.HARD
    last = stream.start
    gap = 0
    for line in wire.splitlines():
        v = line.split()
        if v[0] == "P" and v[3] == "ok" and int(v[1]) < stop:
            a, b = int(v[1]), min(int(v[2]), stop)
            gap = max(gap, a - last)
            last = b
            ticks += b - a
        elif v[0] == "E" and v[3] == "ok" and int(v[2]) < stop:
            events += 1
    check(
        (ticks, events, max(gap, stream.end - last))
        == (expected["ticks"], expected["events"], expected["gap_ticks"]),
        "C++ delay threshold",
    )


def run(
    baseline: Path, previous: Path, folders: list[Path], startup: Path, interior: Path
) -> dict:
    args = (baseline, previous, folders)
    inputs = base.inputs(*args)
    streams = study20.streams(*args)
    with pace_native23.build() as exe:
        former = [
            historical(f, d, exe, streams, inputs)
            for f, d in ((startup, STARTUP), (interior, INTERIOR))
        ]
    counts: Counter[str] = Counter()
    for audit in former:
        for t in audit["selected"].values():
            counts.update(t["counts"])
    check(
        sum(v["checked"] for v in former) == 2760 and sum(counts.values()) == 1800,
        "prior population",
    )
    sessions = {}
    with native22.build() as exe:
        image = sha(exe.read_bytes())
        for name, s in streams.items():
            result = r.geometry(s).describe()
            # Require compatibility for this archived comparison. Removing
            # a conflicting observation must never manufacture a pass.
            check(result["nominal_conflicts"] == 0, "nominal conflict")
            costs = result["boundary_costs"]
            for cost in costs:
                check_native(exe, s, cost, result["delays"][str(cost)])
            result["native_checks"] = costs
            sessions[name] = result
        require(sha(exe.read_bytes()) == image, "kernel drift")
    require(base.inputs(*args) == inputs, "changed archive")
    check(
        sum(v["events"] for v in sessions.values()) == 162210
        and sum(v["ticks"] for v in sessions.values()) == 81103990302,
        "archived denominator",
    )
    limits = [sessions[name]["last_passing_extra_ticks"] for name in study20.HOURS]
    return dict(
        inputs=inputs,
        prior=former,
        observed_counts=dict(counts),
        sessions=sessions,
        both_hours_extra_ticks=min(limits) if None not in limits else None,
        native_image=image,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--startup", type=Path)
    parser.add_argument("--interior", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    try:
        target = ca.output_path(a.output)
        args = (a.baseline, a.previous, a.station, a.startup, a.interior)
        require(all((v is None) == a.simulate for v in args), "mode")
        if not a.simulate:
            for folder in (a.startup, a.interior, *a.station):
                require(
                    not target.resolve().is_relative_to(ca.local(folder).resolve()),
                    "evidence collision",
                )
        sources = pins()
        control = r.geometry(study20.generated(True)).describe()
        check(
            control["delays"]["0"]["events"] > 0 and control["nominal_conflicts"] == 0,
            "control",
        )
        result = None if a.simulate else run(*args)
        require(pins() == sources, "source drift")
        write_once(
            target,
            encode(
                dict(
                    schema="wht/readiness24-v1",
                    sources=sources,
                    control=control,
                    historical=result,
                    hz=10000000,
                    qualified=False,
                    publication_authorized=False,
                    utc_error_ns=None,
                )
            ),
        )
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Readiness discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Readiness inputs refused (%s). Check the pinned ledgers, compiler and outputs.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
