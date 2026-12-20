"""Compile offline B14.22A with the frozen B14.21A clock, boards and controls."""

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
from verification import native19, native21
from verification.application18 import invoke as invoke

SOURCE = Path(__file__).with_name("stream22.cpp")
PLAN = "3f7bf6018b4b7a7ce8585203c4cd659c3136390af1dddca4de9dde7d24f2ab33"
PRIOR = "a9791c7f661d328a0a4e9c15cb54532d9da2351a1a23aaf28f845c5e9af4920a"
BUILDER = "58b3fce7522c7d69cb7a0e606191d7b760eafa78d6667ad3eba8805b878e9add"


def sources() -> dict[str, bytes]:
    require(sha(Path(native21.__file__).read_bytes()) == BUILDER, "builder drift")
    files = native21.sources()
    previous = files.pop("stream21.cpp")
    require(sha(previous) == PRIOR, "stream source drift")
    files["stream21.hpp"] = previous.replace(b"int main(", b"int prior21_entry(", 1)
    files[SOURCE.name] = SOURCE.read_bytes()
    return files


def pins() -> dict[str, str]:
    result = native21.pins()
    doc = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.22.md"
    require(sha(doc.read_bytes()) == PLAN, "protocol drift")
    result[doc.name] = PLAN
    result["authority_native22.py"] = sha(Path(__file__).read_bytes())
    result.update({name: sha(data) for name, data in sources().items()})
    return result


@contextmanager
def build() -> Iterator[Path]:
    win = os.name == "nt"
    cc = native19.compiler() if win else shutil.which("c++")
    if not cc:
        raise OSError("C++17 compiler required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        exe = work / ("stream22.exe" if win else "stream22")
        for name, data in sources().items():
            write_once(work / name, data)
        opts = (
            [
                "/nologo",
                "/std:c++17",
                "/O2",
                "/GR-",  # Avoid path-dependent RTTI names in generated fixture types.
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
                "stream build failed: "
                + (job.stdout + job.stderr).decode(errors="replace")[-1200:]
            )
        try:
            yield exe
        finally:
            native19.retire_fixture(exe)
