"""Temporary C++17 release build for offline B14.19A board tests."""

from __future__ import annotations
from collections.abc import Iterator
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from clock_observer.capture import sha, write_once
from clock_observer.station_handoff import require
from verification import application18
from verification.application18 import invoke as invoke
from verification.udp_offline import compiler, retire_fixture

SOURCE = Path(__file__).with_name("handoff19.cpp")
KERNEL = "3235a1ee5eeea3fe38d37a39c275d9cbb05ebdaf015249b3f0c549d7259e8481"


@contextmanager
def build() -> Iterator[Path]:
    win = os.name == "nt"
    cc = compiler() if win else shutil.which("c++")
    if not cc:
        raise OSError("C++17 toolchain required")
    kernel = application18.SOURCE.read_bytes()
    require(sha(kernel) == KERNEL, "station kernel drift")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        exe = work / ("handoff19.exe" if win else "handoff19")
        write_once(work / application18.SOURCE.name, kernel)
        write_once(work / SOURCE.name, SOURCE.read_bytes())
        opts = (
            [
                "/nologo",
                "/std:c++17",
                "/O2",
                "/EHsc",
                "/W4",
                "/WX",
                "/Brepro",
                SOURCE.name,
                "/link",
                "/INCREMENTAL:NO",
                "/Brepro",
                "/OUT:" + exe.name,
            ]
            if win
            else [
                "-std=c++17",
                "-O2",
                "-pthread",
                "-Wall",
                "-Wextra",
                "-Werror",
                SOURCE.name,
                "-o",
                exe.name,
            ]
        )
        job = subprocess.run(
            [str(cc), *opts],
            cwd=work,
            env=env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=120,
        )
        if job.returncode:
            raise OSError(
                "handoff build failed: "
                + (job.stdout + job.stderr).decode(errors="replace")[-620:]
            )
        try:
            yield exe
        finally:
            retire_fixture(exe)
