"""Compile offline B14.21A with the frozen B14.20A clock, boards and controls."""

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
from verification import native19, native20
from verification.application18 import invoke as invoke

SOURCE = Path(__file__).with_name("stream21.cpp")
PLAN = "d7402a0a589832eb847cc6907cb1e4edaafaa9ab59b3e21e7d2cf4bd3d6f613a"
PRIOR = "d7193605ef38e62f367722d52d5e05775a36f082dffb0794efc33155a5d8bc49"
BUILDER = "8cd50dbe62d6f22b7086869123077e3bbb46d7f4da3f2cdee70ea34098344815"


def sources() -> dict[str, bytes]:
    require(sha(Path(native20.__file__).read_bytes()) == BUILDER, "builder drift")
    files = native20.sources()
    previous = files.pop("stream20.cpp")
    require(sha(previous) == PRIOR, "stream source drift")
    files["stream20.hpp"] = previous.replace(b"int main(", b"int prior20_entry(", 1)
    files[SOURCE.name] = SOURCE.read_bytes()
    return files


def pins() -> dict[str, str]:
    result = native20.pins()
    doc = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.21.md"
    require(sha(doc.read_bytes()) == PLAN, "protocol drift")
    result[doc.name] = PLAN
    result["native21.py"] = sha(Path(__file__).read_bytes())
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
        exe = work / ("stream21.exe" if win else "stream21")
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
