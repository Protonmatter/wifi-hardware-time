"""B14.21A. Measure or verify expiring readers under scripted producer loss."""

from __future__ import annotations
import argparse
import logging
from pathlib import Path
import subprocess
import time
from clock_observer import lease21 as audit
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_replay import Event
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    clock_archive as ca,
    native21 as native,
    study18 as prev,
    study20 as base,
)

# name, injection stage, stall ns, extra unannounced change
CASES = (
    ("steady", 0, 0, False),
    ("miss", 0, 0, False),
    ("replace", 1, 650000000, False),
    ("early", 1, 400000000, True),
    ("signal", 2, 400000000, True),
    ("lost", 3, 0, True),
    ("signalled", 4, 0, True),
    ("stop", 3, 0, False),
)


# The first timing block did not list the inherited Python parser. The
# previous B14.20 report and parent tree both bind these exact bytes.
READER_SHA = "747fded823f3f2f4f4fca03667509f39529bb0f3de84ec97c08b4b8602a9487e"
FIRST_LEDGER = "dda54d3901500da1e44029c63347ea77f1ec298aed3cd19249907336fdc6bdb9"
FIRST_RESERVATION = "3b3981070e400be099990b193eb8acb82ce9fb067bb0caeaf5a03de9eb1adb87"


def pins() -> dict[str, str]:
    result = native.pins()
    for path in (
        Path(audit.old.__file__),
        Path(audit.__file__),
        Path(base.__file__),
        Path(__file__),
    ):
        result[path.name] = sha(path.read_bytes())
    require(result.get("stream20.py") == READER_SHA, "inherited parser changed")
    return result


def capture_identity(sources: dict[str, str], digest: str | None) -> dict[str, str]:
    """Compare one frozen acquisition identity separately from this replay's sources."""
    require(sources.get("stream20.py") == READER_SHA, "unbound inherited parser")
    recorded = sources.copy()
    if digest == FIRST_LEDGER:
        # Only these two Python files changed after recording the original
        # block. Never relax the native image, inputs, payloads or order.
        del recorded["stream20.py"]
        recorded["study21.py"] = (
            "05cd29ceaa68db0453373409e68caa6a5944ed4c0cdd5629fb728ed8a9e9ed6a"
        )
        recorded["lease21.py"] = (
            "dcf5df90f02cd2f5f42a289993beeca5de4e03f3efbf0782bf3d2d8d2708bedb"
        )
    return recorded


def jobs(streams: dict[str, Stream]) -> dict[str, audit.Trial]:
    result = {}
    initial = base.generated(False).events[:4]
    for i, (case, stage, delay, early) in enumerate(CASES):
        rows = list(initial)
        if early:
            rows.insert(1, Event(rows[0].q + audit.HALF // 2, None))
        if case == "miss":
            del rows[1]
        s = Stream(0, 18_000_000, tuple(rows))
        for which in range(2):
            mode = (i + which) % 2
            for j in range(2):
                duration = audit.HALF * ((j + i + mode) % 2)
                tag = "lease" if duration else "open"
                result[f"{case}-{base.POLICIES[mode]}-{tag}"] = audit.Trial(
                    s,
                    1,
                    5_000_000,
                    mode,
                    0,
                    duration,
                    0,
                    2 if stage else 0,
                    stage,
                    delay,
                )
    if streams:
        require(set(streams) >= set(base.HOURS), "missing hour")
        for block in range(2):
            for step, h in enumerate(base.HOURS[:: 1 - 2 * block]):
                for turn in range(2):
                    phase = (turn + step) % 2
                    for choice in range(2):
                        mode = (choice + phase + base.HOURS.index(h) + block) % 2
                        name = f"{h}-b{block}-p{phase}-{base.POLICIES[mode]}"
                        result[name] = audit.Trial(
                            streams[h],
                            200,
                            2_000_000,
                            mode,
                            0,
                            10_000_000,
                            phase * (2_000_000 // 6),
                            0,
                            0,
                            0,
                        )
    return result


def controls(exe: Path) -> dict:
    if native.invoke(exe, "SELFTEST\n") != "OK\n":
        raise ArithmeticError("lease controls")
    return dict(
        native=True,
        generated={k: sha(v.request().encode("ascii")) for k, v in jobs({}).items()},
    )


def preference(out: dict) -> dict:
    comparisons = {}
    for left, right in (base.POLICIES, base.POLICIES[::-1]):
        pairs = {}
        for h in base.HOURS:
            for block in range(2):
                for phase in range(2):
                    key = f"{h}-b{block}-p{phase}"
                    a = out[key + "-" + left]
                    b = out[key + "-" + right]
                    require(
                        a["scheduled"] == b["scheduled"]
                        and a["offset_ns"] == b["offset_ns"],
                        "phase mismatch",
                    )
                    x, y = a["ns"]["finish"], b["ns"]["finish"]
                    pairs[key] = bool(
                        a["credited"]
                        and a["credited"] >= b["credited"]
                        and a["gap_ns"] <= b["gap_ns"]
                        and x
                        and y
                        and x["p95"] < y["p95"]
                    )
        comparisons[left] = dict(eligible=all(pairs.values()), pairs=pairs)
    return comparisons


def ledger(
    exe: Path,
    roster: dict[str, audit.Trial],
    folder: Path,
    digest: str | None,
    sources: dict,
) -> dict:
    require(
        time.get_clock_info("perf_counter").resolution == 1e-7, "requires 10 MHz QPC"
    )
    identity = dict(
        physical_tick_ns=audit.STEP,
        schema="wht/lease21-ledger-v1",
        sources=capture_identity(sources, digest),
        image=sha(exe.read_bytes()),
        order=list(roster),
        requests={k: sha(job.request().encode("ascii")) for k, job in roster.items()},
    )
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    if digest is None:
        ca.output_path(folder)
        folder.mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        entries = {}
        for name, job in roster.items():
            raw = native.invoke(exe, job.request())
            write_once(folder / f"{name}.txt", raw.encode("ascii"))
            entries[name] = sha(raw.encode("ascii"))
            audit.parse(job, raw)
        require(
            pins() == sources and sha(exe.read_bytes()) == identity["image"],
            "source or build changed",
        )
        payload = encode(dict(**identity, transcripts=entries))
        write_once(manifest, payload)
        digest = sha(payload)
    doc = prev.loaded(manifest, digest)
    require(
        doc.keys() == identity.keys() | {"transcripts"}
        and all(doc[k] == v for k, v in identity.items()),
        "reservation mismatch",
    )
    reservation_digest = ca.digest(reservation, 2000000)
    require(reservation_digest == sha(encode(identity)), "job identity")
    if digest == FIRST_LEDGER:
        require(reservation_digest == FIRST_RESERVATION, "original reservation changed")
    checks = doc["transcripts"]
    require(
        type(checks) is dict
        and checks.keys() == roster.keys()
        and {p.name for p in folder.iterdir()}
        == {reservation.name, manifest.name} | {k + ".txt" for k in roster},
        "transcript roster",
    )
    results = {}
    for name, job in roster.items():
        path = folder / f"{name}.txt"
        require(ca.digest(path, 40_000_000) == checks[name], "transcript digest")
        body = path.read_bytes()
        require(sha(body) == checks[name], "changed transcript")
        results[name] = audit.evaluate(job, body.decode("ascii"))
    require(ca.digest(manifest, 4_000_000) == digest, "changed manifest")
    return dict(
        manifest=digest,
        reservation=reservation_digest,
        parser_bound_on_replay_only=digest == FIRST_LEDGER,
        recorded_sources=doc["sources"],
        runs=results,
        preference=preference(results),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--simulate", action="store_true")
    action.add_argument("--measure", type=Path)
    action.add_argument("--replay", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            (args.replay is None) == (args.digest is None)
            and all(
                (x is None) == args.simulate
                for x in (args.baseline, args.previous, args.station)
            ),
            "mode",
        )
        folder = args.measure or args.replay
        if args.measure is not None:
            require(
                ca.output_path(folder).resolve() != target.resolve(), "output collision"
            )
        if args.replay is not None:
            require(
                ca.digest(folder / "manifest.json", 4_000_000) == args.digest
                and target.parent.resolve() != folder.resolve(),
                "replay identity",
            )
        src = pins()
        roster = (
            {}
            if args.simulate
            else jobs(base.streams(args.baseline, args.previous, args.station))
        )
        with native.build() as exe:
            image = sha(exe.read_bytes())
            report = dict(
                schema="wht/lease21-v1",
                sources=src,
                image=image,
                controls=controls(exe),
                series=None
                if args.simulate
                else ledger(exe, roster, folder, args.digest, src),
                qualified=False,
                publication_authorized=False,
                utc_error_ns=None,
            )
            require(
                pins() == src and sha(exe.read_bytes()) == image,
                "changed build or code",
            )
        write_once(target, encode(report))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Lease discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Lease rejected (%s). Preserve the original reservation.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
