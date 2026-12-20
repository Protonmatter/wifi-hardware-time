"""Build the isolated B14.23A in-memory transaction fixture."""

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
from verification import native19
from verification.application18 import invoke as invoke

SOURCE = Path(__file__).with_name("commit23.cpp")
PLAN = "513a031b55455299af9cad00f07d8701d81b49c1cfe9593d31f810ea119c1c3c"


def pins() -> dict[str, str]:
    doc = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.23.md"
    require(sha(doc.read_bytes()) == PLAN, "protocol drift")
    return {p.name: sha(p.read_bytes()) for p in (doc, SOURCE, Path(__file__))}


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
        exe = work / ("commit23.exe" if win else "commit23")
        write_once(work / SOURCE.name, SOURCE.read_bytes())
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
                "transaction build failed: "
                + (job.stdout + job.stderr).decode(errors="replace")[-1200:]
            )
        try:
            yield exe
        finally:
            native19.retire_fixture(exe)
