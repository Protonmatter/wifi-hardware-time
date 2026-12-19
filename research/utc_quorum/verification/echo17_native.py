"""Build and inspect B14.17B images. Only the injected fixture is executed."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile

from clock_observer.capture import encode, sha, write_once
from verification.udp_offline import Disagreement, compiler, machine, retire_fixture

HERE = Path(__file__).resolve().parent
PLAN = HERE.parent / "docs" / "EXPERIMENT-B14.17.md"
PLAN_SHA = "41d1f950e5c4a8f90cd5fc56cb2d3bf565374a369d1e9b0834fbdcdc5f3638ce"
SOURCES = {
    "udp_timestamp.hpp": "94e242fcc2420f34dc4034ec3a8f8b58e69298e4a3339f681c053bcc587504c8",
    "udp_winsock.cpp": "e2e80b8808f9d0f02456554dcfa26afd7867b3d8d7a5b58924ec699861c81fd0",
    "echo17.hpp": "222cc6ba213f77d8d3226bd09e891c589deb9e401ad36020ec4a738c3e545ce9",
    "echo17_client.cpp": "220800d2bd927f1ffa04a61455aa97c64bbe8992fd27cbc181f50a12d510cb53",
    "echo17_fixture.cpp": "ad4adc86da91d87db4555c40fcbf055602da59ba211a5a44cea150fe01e95ecb",
}
LEDGER_SHA = "ec4ddb3ba7afadd1bcebb1a7c8edd66d2ba5cf6df71cd3a403e7b3aa2f244bfd"


def pins() -> dict[str, str]:
    paths = [HERE / name for name in SOURCES] + [PLAN, Path(__file__)]
    actual = {path.name: sha(path.read_bytes()) for path in paths}
    if not {**SOURCES, PLAN.name: PLAN_SHA}.items() <= actual.items():
        raise ValueError("unexpected B14.17 plan or native source")
    return actual


def ledger(data: bytes) -> list[dict]:
    # Frozen complete generated transcript including CRLF, internal order,
    # all failed-lookup bytes and both actual payload hashes.
    if sha(data) != LEDGER_SHA:
        raise Disagreement("injected client ledger differs")
    return [json.loads(line) for line in data.splitlines()]


def _build(destination: Path | None) -> dict:
    digests = pins()
    cc = compiler()
    if cc is None or cc.name.lower() != "cl.exe":
        raise OSError("Win64 MSVC developer shell required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    options = [
        str(cc),
        "/nologo",
        "/std:c++17",
        "/W4",
        "/WX",
        "/EHsc",
        "/O2",
        "/GR-",
        "/MD",
        "/Brepro",
    ]
    link = ["bcrypt.lib", "/link", "/INCREMENTAL:NO", "/Brepro"]
    dump = str(cc.with_name("dumpbin.exe"))
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        fixture = work / "echo17_fixture.exe"

        def run(args: list[str]) -> bytes:
            injected = args[0] == str(fixture)
            result = subprocess.run(
                args,
                cwd=work,
                env=env,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=10 if injected else 90,
            )
            if result.returncode:
                if injected and result.returncode == 1:
                    raise Disagreement("injected assertion failed")
                raise OSError(f"{Path(args[0]).name} failed ({result.returncode})")
            return result.stdout

        for name, expected in SOURCES.items():
            data = (HERE / name).read_bytes()
            if sha(data) != expected:
                raise ValueError("source changed before build")
            write_once(work / name, data)
        run(
            [
                *options,
                "echo17_client.cpp",
                "ws2_32.lib",
                *link,
                "/OUT:echo17_client.exe",
            ]
        )
        client = (work / "echo17_client.exe").read_bytes()
        imports = run([dump, "/imports", "echo17_client.exe"]).lower()
        required = (
            b"ws2_32.dll",
            b"wsaioctl",
            b"wsasendmsg",
            b"wsapoll",
            b"bcrypthash",
        )
        if not all(name in imports for name in required):
            raise ValueError("client imports")
        result: dict = dict(
            machine=machine(client),
            compiler_sha256=sha(cc.read_bytes()),
            client_sha256=sha(client),
            pins=digests,
        )
        if destination is None:
            run([*options, "echo17_fixture.cpp", *link, "/OUT:echo17_fixture.exe"])
            image = fixture.read_bytes()
            imports = run([dump, "/imports", fixture.name]).lower()
            if (
                machine(image) != result["machine"]
                or b"bcrypthash" not in imports
                or any(
                    term in imports
                    for term in (b"ws2_32", b"wsock32", b"mswsock", b"echo17_client")
                )
            ):
                raise ValueError("fixture import or machine mismatch")
            try:
                if run([str(fixture)]) != b"33 trials and argument controls passed\r\n":
                    raise Disagreement("fixture assertion roster")
                rows = ledger(run([str(fixture), "--ledger"]))
            finally:
                retire_fixture(fixture)
            result.update(
                schema="B14.17B-native-1",
                fixture_sha256=sha(image),
                ledger_sha256=LEDGER_SHA,
                cases=33,
                ledger=rows,
                qualified=False,
                live=False,
            )
    if pins() != digests:
        raise ValueError("source changed during build")
    if destination is not None:
        write_once(destination / "echo17_client.exe", client)
    return result


def compile_client(directory: Path) -> dict:
    """Build without executing. Caller must own a fresh private build directory."""
    if not directory.is_dir() or any(directory.iterdir()):
        raise ValueError("require existing empty client directory")
    return _build(directory)


def simulate() -> dict:
    return _build(None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--simulate", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists() or not args.output.parent.is_dir():
            raise ValueError("require fresh output path")
        write_once(args.output, encode(simulate()))
        return 0
    except Disagreement as exc:
        logging.error("%s", exc)
        return 1
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        logging.error("B14.17B simulation refused (%s)", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
