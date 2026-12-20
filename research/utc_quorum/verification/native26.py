"""Isolated B14.26 one-scan C++17 fixture and pinned parent primitives."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

from clock_observer.capture import sha, write_once
from clock_observer.station_handoff import require
from verification import native22, native25, pace_native24 as old

PLAN = "d9477907e9afb0ae5e120f8c068c463ba34158297a0292a795ded43ce2239935"
ROOT = Path(__file__).resolve().parents[1]


def sources() -> dict[str, bytes]:
    files = native25.sources("hybrid25")
    del files["hybrid25.cpp"]
    f = ROOT / "verification/scan26.cpp"
    files[f.name] = f.read_bytes()
    return files


def pins() -> dict[str, str]:
    doc = ROOT / "docs/EXPERIMENT-B14.26.md"
    require(sha(doc.read_bytes()) == PLAN, "plan drift")
    return dict(native25.pins("hybrid25")) | {
        doc.name: PLAN,
        "native26.py": sha(Path(__file__).read_bytes()),
        **{k: sha(data) for k, data in sources().items()},
    }


@contextmanager
def build() -> Iterator[Path]:
    before = pins()
    win = os.name == "nt"
    cc = native22.native19.compiler() if win else shutil.which("c++")
    if not cc:
        raise OSError("C++17 compiler required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        for n, data in sources().items():
            require(sha(data) == before[n], "source drift")
            write_once(work / n, data)
        exe = work / ("scan26" + (".exe" if win else ""))
        args = (
            [
                "/nologo",
                "/std:c++17",
                "/O2",
                "/GR-",
                "/EHsc",
                "/W4",
                "/WX",
                "/Brepro",
                "scan26.cpp",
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
                "scan26.cpp",
                "-o",
                exe.name,
            ]
        )
        job = subprocess.run(
            [str(cc), *args],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=120,
        )
        if job.returncode:
            raise OSError(
                "native test build failed "
                + (job.stdout + job.stderr).decode(errors="replace")[-1100:]
            )
        try:
            require(pins() == before, "build changed")
            yield exe
        finally:
            native22.native19.retire_fixture(exe)


def invoke(exe: Path, request: str) -> str:
    return old.invoke(exe, request)
