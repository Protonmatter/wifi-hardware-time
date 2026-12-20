"""Isolated B14.23B worker build. No archive access or measurement by default."""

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
from verification import native22
from verification.application18 import invoke as invoke

SOURCE = Path(__file__).with_name("pace23.cpp")
PLAN = "513a031b55455299af9cad00f07d8701d81b49c1cfe9593d31f810ea119c1c3c"
LABEL = "4996bd9a43aaad366ba3e773b7e847e4934b9b4adeb4711179ff75d76d99a5ce"


def sources() -> dict[str, bytes]:
    base = native22.sources()
    label = base.pop(native22.SOURCE.name)
    require(sha(label) == LABEL, "B14.22B kernel drift")
    return {
        **base,
        "label22.hpp": label.replace(b"int main(", b"int previous22_entry(", 1),
        SOURCE.name: SOURCE.read_bytes(),
    }


def pins() -> dict[str, str]:
    plan = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.23.md"
    require(sha(plan.read_bytes()) == PLAN, "B14.23 protocol drift")
    return {
        **native22.pins(),
        plan.name: PLAN,
        Path(__file__).name: sha(Path(__file__).read_bytes()),
        **{name: sha(data) for name, data in sources().items()},
    }


@contextmanager
def build() -> Iterator[Path]:
    win = os.name == "nt"
    cc = native22.native19.compiler() if win else shutil.which("c++")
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
        exe = work / ("pace23.exe" if win else "pace23")
        for name, data in sources().items():
            require(sha(data) == before[name], "paced worker source drift")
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
                "paced worker build failed: "
                + (job.stdout + job.stderr).decode(errors="replace")[-1600:]
            )
        try:
            require(before == pins(), "source drift during build")
            yield exe
        finally:
            native22.native19.retire_fixture(exe)
