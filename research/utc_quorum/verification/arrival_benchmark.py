"""Offline active-loop timing. No radio, clock synchronization or publication."""

from __future__ import annotations

import argparse
import inspect
import logging
from pathlib import Path
import platform
import subprocess
import sys
import time

from clock_observer import arrival_screen as ar
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import transition_study as ts

REPEATS = 64
ROUNDS = 12


def benchmark(worker: ts.Worker) -> dict:
    sources = [
        Path(__file__),
        ts.PLAN,
        ts.PLAN.with_name("COMPUTE-B14.10A.md"),
        ts.SOURCE,
        Path(inspect.getfile(ar)),
        Path(inspect.getfile(ts)),
    ]
    pins = {p.name: sha(p.read_bytes()) for p in sources}
    items = ts.generated()
    expected = worker.verify(items, 20)
    wire = (
        f"20 {len(items)}\n"
        + "".join(" ".join(map(str, v.words())) + "\n" for v in items)
    ).encode("ascii")

    def checksum() -> int:
        screen = ar.Screen(20)
        total = 0
        for item in items:
            d = screen.push(item)
            if d is not None:
                total += d.sequence + 3 * d.proximity + 7 * d.residual + d.elapsed
        screen.finish()
        return total

    target = REPEATS * checksum()

    def python_batch() -> int:
        checksum()
        start = time.perf_counter_ns()
        actual = sum(checksum() for _ in range(REPEATS))
        elapsed = time.perf_counter_ns() - start
        if actual != target or elapsed <= 0:
            raise ArithmeticError("Python verification")
        return elapsed

    def native_batch() -> int:
        require(sha(worker.exe.read_bytes()) == worker.digest, "worker changed")
        job = subprocess.run(
            [worker.exe, "--active-batch"],
            cwd=worker.exe.parent,
            input=wire,
            capture_output=True,
            timeout=15,
        )
        require(not job.returncode and not job.stderr, "worker execution")
        elapsed, actual = map(int, job.stdout.split())
        if actual != target or elapsed <= 0:
            raise ArithmeticError("native verification")
        return elapsed

    rounds = []
    for i in range(ROUNDS):
        if i % 2:
            native, python = native_batch(), python_batch()
        else:
            python, native = python_batch(), native_batch()
        rounds.append(
            dict(
                first="native" if i % 2 else "python",
                python_ns=python,
                native_ns=native,
            )
        )
    compiler = ts.ca.compiler()
    if not compiler or pins != {p.name: sha(p.read_bytes()) for p in sources}:
        raise ValueError("source or compiler changed")
    return dict(
        schema="wht/arrival-active-v1",
        sources=pins,
        worker=worker.digest,
        compiler_sha256=sha(Path(compiler).read_bytes()),
        python_version=sys.version.split()[0],
        machine=platform.machine(),
        input_sha256=sha(wire),
        records_per_stream=len(items),
        groups_per_stream=len(expected),
        repetitions=REPEATS,
        checksum=target,
        rounds=rounds,
        qualified=False,
        application_use=None,
        acquisition_authorized=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ts.ca.output_path(args.output)
        with ts.build() as worker:
            data = benchmark(worker)
        write_once(ts.ca.output_path(args.output), encode(data))
        return 0
    except ArithmeticError:
        logging.error("Active-loop verification failed.")
        return 1
    except (*ERRORS, subprocess.SubprocessError) as exc:
        logging.error(
            "Benchmark refused (%s). Check C++17 build and output.", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
