"""Temporary C++17 build of the offline B14.22B queue and certificate writer."""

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
from verification import native19, udp_offline
from verification.application18 import invoke as invoke

SOURCE = Path(__file__).with_name("label22.cpp")
PLAN = "3f7bf6018b4b7a7ce8585203c4cd659c3136390af1dddca4de9dde7d24f2ab33"


def sources() -> dict[str, bytes]:
    raw = native19.application18.SOURCE.read_bytes()
    require(sha(raw) == native19.KERNEL, "station arithmetic drift")
    return {
        "anchor18.hpp": raw.replace(b"int main(", b"int previous18_entry(", 1),
        SOURCE.name: SOURCE.read_bytes(),
    }


def pins() -> dict[str, str]:
    doc = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.22.md"
    require(sha(doc.read_bytes()) == PLAN, "protocol drift")
    files = {
        **sources(),
        **{
            p.name: p.read_bytes()
            for p in (
                Path(__file__),
                Path(native19.__file__),
                Path(native19.application18.__file__),
                Path(udp_offline.__file__),
            )
        },
    }
    return {
        doc.name: PLAN,
        "anchor18.cpp": native19.KERNEL,
        **{name: sha(data) for name, data in files.items()},
    }


@contextmanager
def build() -> Iterator[Path]:
    win = os.name == "nt"
    cc = native19.compiler() if win else shutil.which("c++")
    if not cc:
        raise OSError("C++17 compiler required")
    before = pins()
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        exe = work / ("label22.exe" if win else "label22")
        for name, data in sources().items():
            require(sha(data) == before[name], "build input drift")
            write_once(work / name, data)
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
                "label build failed: "
                + (job.stdout + job.stderr).decode(errors="replace")[-1200:]
            )
        try:
            require(before == pins(), "source drift during build")
            yield exe
        finally:
            native19.retire_fixture(exe)
