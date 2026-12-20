"""Isolated B14.25 C++17 fixtures, sharing the pinned B14.23 timing primitives."""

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
from verification import native22, pace_native24 as old

PLAN = "300f70c221f49b843eb6eb7135e8a5a72c81f97852b5ee75ccab2f4239a66abd"
ROOT = Path(__file__).resolve().parents[1]


def sources(program: str) -> dict[str, bytes]:
    require(program in ("hybrid25", "receiver25"), "unknown program")
    files = {}
    if program == "hybrid25":
        files = old.sources()
        del files[old.SOURCE.name]
    f = ROOT / "verification" / (program + ".cpp")
    files[f.name] = f.read_bytes()
    return files


def pins(program: str) -> dict[str, str]:
    doc = ROOT / "docs/EXPERIMENT-B14.25.md"
    require(sha(doc.read_bytes()) == PLAN, "plan drift")
    return dict(old.pins() if program == "hybrid25" else {}) | {
        doc.name: PLAN,
        "native25.py": sha(Path(__file__).read_bytes()),
        **{k: sha(data) for k, data in sources(program).items()},
    }


@contextmanager
def build(program: str) -> Iterator[Path]:
    before = pins(program)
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
        for n, data in sources(program).items():
            require(sha(data) == before[n], "source drift")
            write_once(work / n, data)
        exe = work / (program + (".exe" if win else ""))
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
                program + ".cpp",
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
                program + ".cpp",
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
            require(pins(program) == before, "build changed")
            yield exe
        finally:
            native22.native19.retire_fixture(exe)


def invoke(exe: Path, request: str) -> str:
    return old.invoke(exe, request)
