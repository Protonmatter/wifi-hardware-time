"""Build two B14.20A storage policies with the same pinned B14.19A checks."""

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
from verification import ingress19, native19
from verification.application18 import invoke as invoke

SOURCE = Path(__file__).with_name("stream20.cpp")
PLAN = "960b54808b0747752fed9de7ee9dfeb90fbc46ccf662aefdf3ed0cebedb64644"
INGRESS = "b48fe8438a4bc527c79114280b7900010c9e05035aba2181134d15c311f19e78"


def sources() -> dict[str, bytes]:
    kernel = native19.application18.SOURCE.read_bytes()
    raw = ingress19.variant(True)
    require(sha(kernel) == native19.KERNEL and sha(raw) == INGRESS, "prior drift")
    # Retain the original shared board and its controls. Derive the pool board
    # from the exact same source, changing only the storage and access guards.
    shared = raw.decode("ascii")
    begin = shared.index("class Board {")
    ring = shared[begin : shared.index("struct Attempt {")]
    start = ring.index("        std::lock_guard<std::shared_mutex> guard(lock);")
    stop = ring.index("    Reply lookup(")
    ring = (
        ring[:start]
        + """        std::lock_guard<std::mutex> order(writers);
        return f.id == latest && pool.publish(f, stamp);
    }

"""
        + ring[stop:]
    )
    for old, new, count in (
        ("Board", "Ring", 2),
        ("std::shared_mutex lock;", "Pool pool;", 1),
        ("Frame current{};", "", 1),
        ("friend void controls();", "friend void ring_controls();", 1),
        (
            "std::shared_lock<std::shared_mutex> guard(lock, std::try_to_lock);",
            "Pin guard(pool);",
            2,
        ),
        ("current.", "guard->", ring.count("current.")),
    ):
        require(ring.count(old) == count and count > 0, "board shape")
        ring = ring.replace(old, new)
    return {
        "anchor18.cpp": kernel,
        "ingress19.hpp": shared.replace("int main(", "int prior_entry(").encode(
            "ascii"
        ),
        "ring20.hpp": ring.encode("ascii"),
        SOURCE.name: SOURCE.read_bytes(),
    }


def pins() -> dict[str, str]:
    result = ingress19.pins()
    doc = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.20.md"
    require(sha(doc.read_bytes()) == PLAN, "protocol drift")
    result[doc.name] = PLAN
    result["native20.py"] = sha(Path(__file__).read_bytes())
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
        exe = work / ("stream20.exe" if win else "stream20")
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
