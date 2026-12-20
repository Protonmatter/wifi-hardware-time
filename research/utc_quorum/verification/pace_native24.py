"""B14.24B. Temporary C++17 worker with the pinned B14.23 counter and sink."""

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
from verification import native22, pace_native23

SOURCE = Path(__file__).with_name("pace24.cpp")
PLAN = "42ef6ad52dfea5173b5bcb8493a4197d334eaf737caf2ccde3698741a405b10d"
PACE = "5a86302aff730f2daef4697c23f4593ed131e724cfcb6bea77fe93bda3f006c4"


def sources() -> dict[str, bytes]:
    base = pace_native23.sources()
    prior = base.pop(pace_native23.SOURCE.name)
    require(sha(prior) == PACE, "B14.23B worker drift")
    return {
        **base,
        "pace23.hpp": prior.replace(b"int main(", b"int previous23_entry(", 1),
        SOURCE.name: SOURCE.read_bytes(),
    }


def pins() -> dict[str, str]:
    plan = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.24.md"
    require(sha(plan.read_bytes()) == PLAN, "B14.24 protocol drift")
    return {
        **pace_native23.pins(),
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
        exe = work / ("pace24.exe" if win else "pace24")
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


def invoke(path: Path, text: str) -> str:
    # The longest accepted excerpt runs for over 60 seconds at 1x.
    require(0 < len(text) <= 2_000_000, "wire length")
    job = subprocess.run(
        [path],
        cwd=path.parent,
        input=text.encode("ascii"),
        capture_output=True,
        timeout=150,
    )
    if job.returncode == 2 and not job.stdout:
        raise ValueError("native paced worker refused stream")
    if job.returncode or job.stderr or len(job.stdout) > 80_000_000:
        raise ArithmeticError("native paced worker process")
    return job.stdout.decode("ascii").replace("\r\n", "\n")
