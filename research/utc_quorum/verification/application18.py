"""Compile and run the offline native application clock on bounded ordered records."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from clock_observer.capture import write_once
from clock_observer.station_handoff import require
from verification.udp_offline import compiler, retire_fixture

SOURCE = Path(__file__).with_name("anchor18.cpp")


@contextmanager
def build() -> Iterator[Path]:
    win = os.name == "nt"
    cc = compiler() if win else shutil.which("c++")
    if not cc:
        raise OSError("a local C++17 compiler is required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        exe = work / ("clock18.exe" if win else "clock18")
        write_once(work / SOURCE.name, SOURCE.read_bytes())
        options = (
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
        compiled = subprocess.run(
            [str(cc), *options],
            cwd=work,
            env=env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=120,
        )
        if compiled.returncode:
            raise OSError(
                "clock18 compile failed: "
                + (compiled.stdout + compiled.stderr).decode(errors="replace")[-550:]
            )
        try:
            yield exe
        finally:
            retire_fixture(exe)


def invoke(path: Path, text: str) -> str:
    require(0 < len(text) <= 2_000_000, "wire length")
    p = subprocess.run(
        [path],
        cwd=path.parent,
        input=text.encode("ascii"),
        capture_output=True,
        timeout=60,
    )
    if p.returncode == 2 and not p.stdout:
        raise ValueError("native clock refused stream")
    if p.returncode or p.stderr or len(p.stdout) > 80_000_000:
        raise ArithmeticError("native clock process")
    return p.stdout.decode("ascii").replace("\r\n", "\n")
