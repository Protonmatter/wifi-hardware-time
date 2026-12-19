"""B14.16B generated Windows UDP controls. No DLL load, socket or peer option."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from clock_observer.capture import encode, sha, write_once

HERE = Path(__file__).resolve().parent
PLAN = HERE.parent / "docs" / "EXPERIMENT-B14.16.md"
PLAN_SHA = "e1c5d11ac0136704255832b5e6b3255596ee4581cd703fba29bf812c3b1a0c85"
SOURCES = (
    (
        "udp_timestamp.hpp",
        "94e242fcc2420f34dc4034ec3a8f8b58e69298e4a3339f681c053bcc587504c8",
    ),
    (
        "udp_winsock.cpp",
        "e2e80b8808f9d0f02456554dcfa26afd7867b3d8d7a5b58924ec699861c81fd0",
    ),
    (
        "udp_fixture.cpp",
        "38488fa47e8f4df7a61bfb4abdef55833a78d38c8b5679dfb5f1c0c8e4dea111",
    ),
)
U64 = (1 << 64) - 1
U32 = (1 << 32) - 1


def pins() -> dict[str, str]:
    required = {**dict(SOURCES), PLAN.name: PLAN_SHA}
    paths = [HERE / name for name, _ in SOURCES] + [PLAN, Path(__file__)]
    digests = {p.name: sha(p.read_bytes()) for p in paths}
    if not required.items() <= digests.items():
        raise ValueError("UDP plan or native source changed")
    return digests


@dataclass(frozen=True)
class Record:
    status: str
    generation: int = 0
    identifier: int = 0
    before: int = 0
    after: int = 0
    error: int = 0
    size: int = 0
    control: int = 0
    flags: int = 0
    raw: int = 0
    tries: int = 0


def poll(
    before: int = 106,
    *,
    attempt: int = 1,
    identifier: int = 1,
    deadline: int = 200,
    error: int = 0,
    width: int = 8,
    raw: int = 120,
    duration: int = 1,
) -> Record:
    """Portable generated reference for one reserved TX lookup after a send at 104–105."""
    if before < 105 or before >= deadline:
        return Record("clock" if before < 105 else "expired", 9, identifier, before)
    after = before + duration
    if after < before:
        status = "clock"
    elif after >= deadline:
        status = "late"
    elif error == 10035:
        status = "pending" if attempt < 3 else "missing"
    elif error:
        status = "poll_error"
    elif width != 8:
        status = "width"
    else:
        status = "raw" if raw else "zero"
    value = raw if not error and width == 8 and after >= before else 0
    return Record(
        status,
        9,
        identifier,
        before,
        after,
        error,
        0 if error else width,
        raw=value,
        tries=attempt,
    )


def reference() -> dict[str, Record]:
    """Win64 ABI contract vector. No ctypes or platform socket imports."""

    def rx(
        status: str,
        *,
        owned: bool = True,
        size: int = 12,
        flags: int = 0,
        raw: int = 0,
        control: int = 24,
        t: int = 106,
    ) -> Record:
        return Record(status, 9, int(owned), t, t + 1, 0, size, control, flags, raw)

    def send(t: int, identifier: int) -> Record:
        return Record("sent", 9, identifier, t, t + 1, 0, 12, 24)

    return {
        "open": Record("configured", 9, 0, 102, 103),
        "reopen": Record("contract"),
        "capacity": Record("contract"),
        "prepare": Record("prepare_error", 9, 0, 100, 101, 10045),
        "config": Record("config_error", 9, 0, 102, 103, 10022),
        "failed_open": Record("closed"),
        "send_reversal": Record("clock", 9, 1, 104, control=24),
        "reversal_closed": Record("closed"),
        "echo_send": send(104, 1),
        "echo_tx": poll(raw=105),
        "echo_rx": rx("raw", raw=106, t=108),
        "rx": rx("raw", raw=120),
        "rx_chain": rx("raw", control=48, raw=120),
        "rx_empty": Record("empty", 9, 0, 106, 107, 10035),
        "rx_failure": Record("receive_error", 9, 0, 106, 107, 10040),
        "rx_short": rx("payload", owned=False, size=11),
        "rx_empty_payload": rx("payload", owned=False, size=0),
        "rx_truncated": rx("truncated", owned=False, flags=256),
        "rx_ctrunc": rx("truncated", owned=False, flags=512),
        "rx_partial": rx("truncated", owned=False, flags=32768),
        "rx_broadcast": rx("non_unicast", owned=False, flags=1024),
        "rx_source": Record("peer", generation=9, error=10057),
        "rx_generation": rx("unowned", owned=False),
        "rx_id": rx("unowned", owned=False),
        "rx_zero": rx("zero"),
        "rx_high": rx("raw", raw=U64),
        "rx_level": rx("level"),
        "rx_type": rx("absent"),
        "rx_missing": rx("absent", control=0),
        "rx_overflow": rx("oversize", control=U32),
        "rx_header": rx("header", control=15),
        "rx_len_zero": rx("length"),
        "rx_len_wrap": rx("length"),
        "rx_len_short": rx("width"),
        "rx_duplicate": rx("duplicate", control=48),
        "rx_tail": rx("header", control=25),
        "rx_padding": rx("padding", control=21),
        "rx_replay": rx("replay", owned=False, t=108),
        "rx_limit": Record("read_limit"),
        "send_error": Record("send_error", 9, 1, 104, 105, 10055, 0, 24),
        "send_failed_echo": rx("unowned", owned=False),
        "after_error": send(108, 2),
        "send_short": Record("partial", 9, 1, 104, 105, 0, 9, 24),
        "send_expired": Record("expired", 9, 1, 104, control=24),
        "send_late": Record("late_send", 9, 1, 104, 105, 0, 12, 24),
        "send_max": send(104, U32),
        "send_wrap": Record("id_exhausted"),
        "buffer": Record("pressure"),
        "second": poll(108, identifier=2),
        "first": poll(110),
        "repeat": Record("inactive", 9, 1),
        "roster": Record("roster_full"),
        "tx_short": poll(width=7),
        "tx_long": poll(width=9),
        "tx_error": poll(error=10022),
        "tx_zero": poll(raw=0),
        "tx_high": poll(raw=U64),
        "tx_reverse": poll(duration=-1),
        "tx_reset": poll(10),
        "tx_before": poll(198),
        "tx_equal": poll(199),
        "tx_after": poll(200),
        "tx_late_pending": poll(deadline=107, error=10035),
        "tx_late_repoll": Record("inactive", 9, 1),
        "tx_stale": Record("inactive", 8, 1),
        "tx_unknown": Record("inactive", 9, 2),
        "pending": poll(error=10035),
        "recovered": poll(108, attempt=2),
        "missing": poll(110, attempt=3, error=10035),
        "after_timeout": Record("inactive", 9, 1),
        "next_id": send(112, 2),
        "possible_overflow": Record("pressure"),
    }


def expected() -> dict[str, str]:
    return {key: row.status for key, row in reference().items()}


class Disagreement(Exception):
    """Generated fixture failed an assertion or differed from the reference."""


def verify(data: bytes) -> dict[str, Record]:
    rows: dict[str, Record] = {}
    truth = reference()
    lines = data.decode("ascii").splitlines()
    if len(lines) != len(truth):
        raise Disagreement("fixture roster")
    for name, line in zip(truth, lines, strict=True):
        parts = line.split(" ")
        if len(parts) != 12 or parts[0] != name:
            raise Disagreement("fixture order or width")
        fields = [int(x) for x in parts[2:]]
        row = Record(parts[1], *fields)
        if row != truth[name] or parts[2:] != list(map(str, fields)):
            raise Disagreement(f"unexpected record for {name}")
        rows[name] = row
    return rows


def compiler() -> Path | None:
    if os.name != "nt":
        return None
    found = shutil.which(os.environ.get("WIFI_TIME_NATIVE_CC") or "cl.exe")
    return Path(found).resolve(strict=True) if found else None


def machine(image: bytes) -> str:
    start = int.from_bytes(image[60:64], "little")
    if image[:2] != b"MZ" or image[start : start + 4] != b"PE\0\0":
        raise ValueError("invalid PE")
    code = int.from_bytes(image[start + 4 : start + 6], "little")
    if code not in (0xAA64, 0x8664):
        raise ValueError("64-bit Windows compiler required")
    return "ARM64" if code == 0xAA64 else "AMD64"


def retire_fixture(image: Path) -> None:
    """A just-exited x64 executable on ARM64 can remain briefly mapped."""
    for delay in (0.025, 0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            image.unlink()
            return
        except PermissionError:
            time.sleep(delay)
    image.unlink()  # A persistent denial is an error.


def simulate() -> dict:
    digests = pins()
    cc = compiler()
    if cc is None or cc.name.lower() != "cl.exe":
        raise OSError("MSVC Win64 developer shell required")
    dump = cc.with_name("dumpbin.exe")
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
        "/O2",
        "/MD",
        "/GR-",  # Avoid path-dependent RTTI names for anonymous fixture types.
        "/EHsc",
        "/Brepro",
    ]
    link = ["/link", "/INCREMENTAL:NO", "/Brepro"]
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)

        def run(cmd: list[str], timeout: int = 90) -> bytes:
            status = subprocess.run(
                cmd, cwd=work, env=env, timeout=timeout, capture_output=True
            )
            if status.returncode:
                if cmd[0] == str(work / "fixture.exe") and status.returncode == 1:
                    raise Disagreement("fixture assertion")
                raise OSError(f"{Path(cmd[0]).name} failed ({status.returncode})")
            return status.stdout

        for name, digest in SOURCES:
            content = (HERE / name).read_bytes()
            if sha(content) != digest:
                raise ValueError("source changed before build")
            write_once(work / name, content)
        run(
            [
                *options,
                "udp_winsock.cpp",
                "ws2_32.lib",
                *link,
                "/DLL",
                "/OUT:binding.dll",
            ]
        )
        run([*options, "udp_fixture.cpp", *link, "/OUT:fixture.exe"])
        binding = (work / "binding.dll").read_bytes()
        fixture = (work / "fixture.exe").read_bytes()
        arch = machine(binding)
        imports = run([str(dump), "/imports", "binding.dll"]).lower()
        isolated = run([str(dump), "/imports", "fixture.exe"]).lower()
        if machine(fixture) != arch or not all(
            item in imports
            for item in (
                b"ws2_32.dll",
                b"wsaioctl",
                b"wsasendmsg",
                b"queryperformancecounter",
            )
        ):
            raise ValueError("native adapter import or machine mismatch")
        if b"kernel32.dll" not in isolated or any(
            item in isolated
            for item in (b"ws2_32", b"wsock32", b"mswsock", b"binding.dll")
        ):
            raise ValueError("fixture import check")
        image = work / "fixture.exe"
        try:
            rows = verify(run([str(image)], 10))
        finally:
            retire_fixture(image)
    if pins() != digests:
        raise ValueError("inputs changed during simulation")
    return dict(
        schema="B14.16B-udp-1",
        pins=digests,
        machine=arch,
        native_linked=True,
        fixture_isolated=True,
        live=False,
        qualified=False,
        cases=len(rows),
        decisions={name: r.status for name, r in rows.items()},
        records={name: asdict(r) for name, r in rows.items()},
        generated_software_qpc_ticks={
            "send_entry_to_tx": rows["echo_tx"].raw - rows["echo_send"].before,
            "rx_to_receive_return": rows["echo_rx"].after - rows["echo_rx"].raw,
        },
        compiler_sha256=sha(cc.read_bytes()),
        adapter_sha256=sha(binding),
        fixture_sha256=sha(fixture),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--simulate", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.output.exists() or not args.output.parent.is_dir():
            raise ValueError("require a new file in an existing directory")
        write_once(args.output, encode(simulate()))
        return 0
    except Disagreement as exc:
        logging.error("%s", exc)
        return 1
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        logging.error("UDP simulation refused (%s)", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
