"""B14.22B. Audit native station labels and optionally record or replay queue batches."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import subprocess

from clock_observer import labels22 as ref, station
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.labels22 import Job, check
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    clock_archive as ca,
    labels21 as previous,
    native22 as native,
    study20 as old,
    throughput22 as bench,
)


def pins() -> dict:
    paths = (
        Path(__file__),
        Path(ref.__file__),
        Path(bench.__file__),
        Path(old.prior.__file__),
        Path(station.__file__),
        Path(ca.__file__),
    )
    return dict(
        native=native.pins(),
        prior=previous.pins(),
        intake=old.prev.pins(),
        files={
            p.relative_to(native.SOURCE.parents[1]).as_posix(): sha(p.read_bytes())
            for p in paths
        },
    )


def check_job(exe: Path, job: Job, score: dict | None = None) -> dict:
    return ref.audit(job, native.invoke(exe, job.request()), score)


def boundary_cases() -> dict[str, Job]:
    """A positive correction is unavailable at Q+d. A revocation acts at Q itself."""
    origin = Event(4, Point(1, 1, 0, 1))
    cases = {}
    for label, word in (("original", 1000), ("changed", 2**64 - 1)):
        s = Stream(0, 40000, (origin, Event(10020, Point(10001, 10001, word, 2))))
        cases[label] = Job(s, (10029, 10030, 10031), lag=0, delay=10)
    revoked = Stream(
        0,
        40000,
        (origin, Event(10030, None), Event(11000, Point(10999, 10999, 1100, 3))),
    )
    cases["revoked"] = Job(revoked, (10029, 10030, 11010, 11011), lag=0, delay=10)
    ttl = ref.TTL + 1
    cases["limits"] = Job(
        Stream(0, ttl + 2, (origin,)),
        (4, 5, 23700000, 23700001, ttl - 1, ttl),
        lag=0,
        delay=0,
    )
    cases["pressure"] = Job(
        old.generated(True),
        tuple(x for x in range(0, 120000000, ref.LAG) for _ in range(3)),
        capacity=2,
    )
    return cases


def controls(exe: Path) -> dict:
    cases = {
        n: check_job(exe, j) for n, j in {**boundary_cases(), **bench.cases()}.items()
    }
    queues = {n: c["queue"] for n, c in cases.items()}
    check(
        queues["original"]["counts"]["ok"] == 3
        and queues["changed"]["counts"]["ok"] == 2
        and queues["changed"]["counts"]["contradiction"] == 1
        and queues["revoked"]["counts"]["ok"] == 2
        and queues["limits"]["counts"]["wide"] == 2
        and queues["pressure"]["counts"]["overload"] == 24,
        "causality or pressure control",
    )
    for name, peak, drops in (
        ("steady", 100, 0),
        ("full", 100, 0),
        ("burst", 100, 10000),
    ):
        q = queues[name]
        check(
            q["peak"] == peak
            and q["counts"]["overload"] == drops
            and q["counts"]["ok"] > 0
            and (not drops or q["recovered"] is not None),
            "load or recovery",
        )
    return cases


def inputs(baseline: Path, previous_report: Path, folders: list[Path]) -> dict:
    expected = old.prev.loaded(baseline, old.prev.BASELINE)
    sessions = sorted(sha(encode(station._hashes(ca.local(p)))) for p in folders)
    require(
        sessions == sorted(z["session"] for z in expected["sessions"])
        and ca.digest(previous_report, 4_000_000) == old.prior.BASELINE,
        "archive identities",
    )
    return dict(
        baseline=old.prev.BASELINE, previous=old.prior.BASELINE, sessions=sessions
    )


def history(
    exe: Path, baseline: Path, previous_report: Path, folders: list[Path]
) -> dict:
    saved = old.prev.loaded(baseline, old.prev.BASELINE)
    streams = old.streams(baseline, previous_report, folders)
    sessions = {}
    for (name, s), record in zip(streams.items(), saved["sessions"], strict=True):
        epochs = list(ref._epochs(s))
        cases = {}
        for delay in (ref.DELAY, 0):
            score = ref.exact.score(s, ref.exact.Design(delay=delay), (ref.LAG,))[0]
            for radius in (500, 250, 100):
                targets = (
                    tuple(range(s.start, s.end, 500_000))
                    if (delay, radius) == (ref.DELAY, 500)
                    else ()
                )
                job = Job(s, targets, delay=delay, radius=radius)
                result = check_job(exe, job, score)
                if targets:
                    check(
                        result["queue"]["counts"]["overload"] == 0
                        and result["queue"]["counts"]["ok"] > 0,
                        "archive queue",
                    )
                cases[f"d{delay}-r{radius}"] = result
        sessions[name] = dict(
            identity=record["session"],
            attempts=len(s.events),
            accepted=sum(len(ids) for _, _, ids in epochs),
            revocations=sum(e.p is None for e in s.events),
            epochs=len(epochs),
            ticks=s.end - s.start,
            unassigned=record["extras"],
            skips=record["skips"],
            cases=cases,
        )
    totals = {
        key: sum(v[key] for v in sessions.values())
        for key in (
            "attempts",
            "accepted",
            "revocations",
            "epochs",
            "ticks",
            "unassigned",
            "skips",
        )
    }
    check(
        tuple(totals.values()) == (7906, 7902, 4, 18, 81103990302, 14, 194),
        "historical population",
    )
    return dict(totals=totals, sessions=sessions)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--simulate", action="store_true")
    modes.add_argument("--measure", type=Path)
    modes.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--output", required=True, type=Path)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        archive = (a.baseline, a.previous, a.station)
        require(
            (a.replay is None) == (a.digest is None)
            and all((v is None) == a.simulate for v in archive),
            "mode",
        )
        folder = a.measure or a.replay
        if a.measure is not None:
            require(
                ca.output_path(folder).resolve() != target.resolve(), "output collision"
            )
        if a.replay is not None:
            require(
                ca.digest(folder / "manifest.json", 4_000_000) == a.digest
                and target.parent.resolve() != folder.resolve(),
                "replay identity",
            )
        src = pins()
        evidence = None if a.simulate else inputs(*archive)
        with native.build() as exe:
            image = sha(exe.read_bytes())
            control = controls(exe)
            historical = None if a.simulate else history(exe, *archive)
            binding = dict(
                image=image,
                sources=src,
                inputs=evidence,
                controls=sha(encode(control)),
                historical=sha(encode(historical)),
            )

            def recheck() -> None:
                require(
                    pins() == src
                    and sha(exe.read_bytes()) == image
                    and (a.simulate or inputs(*archive) == evidence),
                    "inputs changed",
                )

            timings = (
                None
                if folder is None
                else bench.ledger(exe, folder, a.digest, binding, control, recheck)
            )
            recheck()
        report = dict(
            schema="wht/labels22-v1",
            binding=binding,
            controls=control,
            historical=historical,
            timing=timings,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            hz=ref.exact.HZ,
        )
        write_once(target, encode(report))
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Native label discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Label request refused (%s). Check mode, inputs, pins and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
