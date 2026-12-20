"""Build a fresh offline C++ worker and compare all result fields."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sysconfig
import tempfile

from clock_observer import station_handoff as h

SOURCE = Path(__file__).with_name("station_handoff.cpp")
Trace = Sequence[h.Event]


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def serialize(events: Trace) -> bytes:
    if not 1 <= len(events) <= 32:
        raise ValueError("invalid operation length")
    words = [str(len(events))]
    for e in events:
        words.extend(map(str, e.words()))
    return (" ".join(words) + "\n").encode("ascii")


@dataclass(frozen=True)
class Worker:
    path: Path
    metadata: dict[str, str]

    def invoke(self, mode: str, data: bytes) -> list[list[int]]:
        if (
            mode not in ("synthetic", "archive", "benchmark", "paced")
            or fingerprint(self.path.read_bytes()) != self.metadata["image_sha256"]
        ):
            raise ValueError("changed worker or invalid mode")
        job = subprocess.run(
            [str(self.path), mode],
            input=data,
            capture_output=True,
            timeout=120 if mode == "paced" else 60,
            cwd=self.path.parent,
        )
        if job.returncode == 1:
            raise ArithmeticError("worker control failed")
        if job.returncode or job.stderr:
            raise ValueError("worker refused input")
        return [[int(v) for v in row.split()] for row in job.stdout.splitlines()]

    def verify(
        self, traces: Sequence[Trace], expected: Sequence[h.Result], archive: bool
    ) -> None:
        if (
            not 1 <= len(traces) <= 16384
            or len(expected) != len(traces)
            or type(archive) is not bool
        ):
            raise ValueError("invalid trace batch")
        data = f"{len(traces)}\n".encode() + b"".join(map(serialize, traces))
        rows = self.invoke("archive" if archive else "synthetic", data)
        if len(rows) != len(expected):
            raise ArithmeticError("worker result count")
        for i, (v, y) in enumerate(zip(rows, expected, strict=True)):
            if v != [
                h.REASONS.index(y.reason),
                int(y.pending),
                y.center_ns,
                y.placement_ns,
                y.radius_units,
            ]:
                raise ArithmeticError(f"worker disagrees at position {i}")

    def benchmark(self, first: Trace, second: Trace) -> dict:
        trials = [first, second]
        self.verify(trials, [h.decide(t) for t in trials], False)
        values = self.invoke("benchmark", serialize(first) + serialize(second))
        if len(values) != 10000 or any(
            len(r) != 3 or not 0 <= r[0] <= r[1] <= r[2] for r in values
        ):
            raise ArithmeticError("invalid timing rows")
        return dict(
            unit="ns",
            warmups_per_batch=100,
            results_per_batch=2000,
            timings=summary(values),
            batches=[summary(values[i : i + 2000]) for i in range(0, 10000, 2000)],
            columns=["first", "handled", "returned"],
            elapsed=values,
        )


def pace_summary(values: list[list[int]]) -> dict:
    if len(values) != 300 or any(
        len(v) != 5
        or not 0 <= v[0] <= v[1] <= v[2]
        or v[3] < 0
        or not 0 <= v[4] - v[3] - v[2] <= 1
        for v in values
    ):
        raise ArithmeticError("invalid quiet timing rows")
    names = ("first", "handled", "returned", "dispatch_late", "target_to_return")
    return dict(
        unit="ns",
        warmups_per_batch=5,
        results_per_batch=60,
        quiet_ms=200,
        columns=list(names),
        elapsed=values,
        timings=summary(values, names),
        batches=[summary(values[i : i + 60], names) for i in range(0, 300, 60)],
    )


def summary(
    values: list[list[int]], names: tuple[str, ...] = ("first", "handled", "returned")
) -> dict:
    result = {}
    for name, series in zip(names, zip(*values, strict=True), strict=True):
        a = sorted(series)
        result[name] = {
            k: a[(len(a) * q - 1) // 1000]
            for k, q in (
                ("p50", 500),
                ("p95", 950),
                ("p99", 990),
                ("p999", 999),
                ("maximum", 1000),
            )
        }
        result[name].update(
            over_100us=sum(v > 100000 for v in a), over_2ms=sum(v > 2000000 for v in a)
        )
    return result


def compiler() -> str | None:
    if os.name == "nt":
        return shutil.which(os.environ.get("WIFI_TIME_NATIVE_CC") or "cl.exe")
    return shutil.which("c++")


@contextmanager
def build() -> Iterator[Worker]:
    cc = compiler()
    if not cc or (os.name == "nt" and Path(cc).name.lower() != "cl.exe"):
        raise OSError("C++17 toolchain unavailable")
    program = Path(cc).resolve(strict=True)
    source = SOURCE.read_bytes().replace(b"\r\n", b"\n")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / SOURCE.name).write_bytes(source)
        name = "handoff.exe" if os.name == "nt" else "handoff"
        options = (
            [
                "/nologo",
                "/std:c++17",
                "/W4",
                "/WX",
                "/EHsc",
                "/O2",
                "/MD",
                SOURCE.name,
                "/Fe" + name,
                "/link",
                "/INCREMENTAL:NO",
                "/Brepro",
            ]
            if os.name == "nt"
            else [
                "-std=c++17",
                "-O2",
                "-pthread",
                "-Wall",
                "-Wextra",
                "-Werror",
                SOURCE.name,
                "-o",
                name,
            ]
        )
        result = subprocess.run(
            [str(program), *options], cwd=work, env=env, capture_output=True, timeout=90
        )
        if result.returncode or source != SOURCE.read_bytes().replace(b"\r\n", b"\n"):
            raise OSError("native compilation failed or source changed")
        image = work / name
        yield Worker(
            image,
            dict(
                source_sha256=fingerprint(source),
                compiler_sha256=fingerprint(program.read_bytes()),
                image_sha256=fingerprint(image.read_bytes()),
                architecture=sysconfig.get_platform(),
                toolchain="msvc" if os.name == "nt" else "c++17",
            ),
        )
