"""Compile the offline B14.8B experiment from a pinned B14.7 owner."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sysconfig
import tempfile

from . import handoff_controls as cases, native_handoff as old

SOURCE = Path(__file__).with_name("station_notification.cpp")
PIN = "7b6981f426d2c3b8e4d950df626134cb3a3b372878f42e87b7aea8b8235250bd"


def arms() -> tuple[str, ...]:
    portable = ("stream", "condition")
    return portable + ("event", "preposted") if os.name == "nt" else portable


class Worker(old.Worker):
    """The C++ driver compares every enabled arm before returning one reference row."""

    def measure(self, *, smoke: bool = False) -> tuple[list[list[int]], int]:
        if os.name != "nt":
            raise OSError("measurement requires Windows")
        if old.fingerprint(self.path.read_bytes()) != self.metadata["image_sha256"]:
            raise ValueError("changed notification executable")
        traces = [cases.sample(), cases.sample(True)]
        reply = subprocess.run(
            [str(self.path), "smoke" if smoke else "measure"],
            input=b"".join(map(old.serialize, traces)),
            cwd=self.path.parent,
            capture_output=True,
            timeout=30 if smoke else 390,
        )
        if reply.returncode == 1:
            raise ArithmeticError("unexpected timing decision")
        if reply.returncode or reply.stderr:
            raise ValueError("notification measurement failed")
        head, *rows = reply.stdout.splitlines()
        frequency = int(head)
        if not 0 < frequency <= 10**10:
            raise ValueError("invalid counter frequency")
        return [[int(v) for v in row.split()] for row in rows], frequency


def inputs() -> dict[str, bytes]:
    files = {
        p.name: p.read_bytes().replace(b"\r\n", b"\n") for p in (SOURCE, old.SOURCE)
    }
    if old.fingerprint(files[old.SOURCE.name]) != PIN:
        raise ValueError("unrecognized B14.7 owner")
    return files


@contextmanager
def build() -> Iterator[Worker]:
    cc = old.compiler()
    if not cc or (os.name == "nt" and Path(cc).name.lower() != "cl.exe"):
        raise OSError("local C++17 toolchain required")
    compiler = Path(cc).resolve(strict=True)
    files = inputs()
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name, data in files.items():
            (folder / name).write_bytes(data)
        image = folder / ("notification.exe" if os.name == "nt" else "notification")
        opts = (
            [
                "/nologo",
                "/std:c++17",
                "/W4",
                "/WX",
                "/EHsc",
                "/O2",
                "/MD",
                SOURCE.name,
                "/Fe" + image.name,
                "/link",
                "/INCREMENTAL:NO",
                "/Brepro",
            ]
            if os.name == "nt"
            else [
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-pthread",
                "-O2",
                SOURCE.name,
                "-o",
                image.name,
            ]
        )
        run = subprocess.run(
            [str(compiler), *opts], cwd=folder, env=env, timeout=90, capture_output=True
        )
        if run.returncode or files != inputs():
            raise OSError("build failed or changed sources")
        yield Worker(
            image,
            dict(
                source_sha256=old.fingerprint(files[SOURCE.name]),
                owner_sha256=PIN,
                image_sha256=old.fingerprint(image.read_bytes()),
                compiler_sha256=old.fingerprint(compiler.read_bytes()),
                architecture=sysconfig.get_platform(),
                toolchain="msvc" if os.name == "nt" else "c++17",
            ),
        )
