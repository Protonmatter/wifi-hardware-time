"""B14.18B. Explicit fixed-loopback control or strictly file-only corroboration."""

from __future__ import annotations

import argparse
from collections import Counter
import ctypes
from dataclasses import fields, replace
import logging
import multiprocessing
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
from typing import Any

from clock_observer import echo_evidence as e
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import echo17_peer as p, clock_archive as ca


def sources() -> dict[str, str]:
    pins = p.pins()
    required = {
        "echo17_peer.py": "1151be5ceb9d20bc507fce3977cfa94446336fb1e29ba859618ca3fa48fd19c7",
        "echo17_native.py": "e5ef59c921d5109c1a354ee226324a1f8b95c8691c6fe74405149cce1c019997",
        "echo_evidence.py": "cdd25459e9950a7210be8292f58cc897c0cd6b20a150ebaa00ead8c791f86ed3",
    }
    plan = Path(__file__).parents[1] / "docs/EXPERIMENT-B14.18.md"
    pins[plan.name] = sha(plan.read_bytes())
    required[plan.name] = (
        "e68e2a07b9a69bd2444c8b34c2c688912a7fa03796838a1dec1ff65a08ddd82d"
    )
    require(required.items() <= pins.items(), "supervisor source drift")
    pins[Path(__file__).name] = sha(Path(__file__).read_bytes())
    return pins


def fresh(path: Path) -> Path:
    require(
        os.name == "nt"
        and path.is_absolute()
        and len(path.drive) == 2
        and path.drive.endswith(":")
        and ".." not in path.parts,
        "local absolute path",
    )
    return ca.output_path(path)


class Gate:
    """Check exact header bytes before passing a peer to the existing collector."""

    def __init__(self, pipe: Any, expected: dict):
        self.pipe = pipe
        self.header = encode(expected)

    def send_bytes(self, data: bytes) -> None:
        self.pipe.send_bytes(data)

    def poll(self, timeout: float) -> bool:
        return bool(self.pipe.poll(timeout))

    def recv_bytes(self, size: int) -> bytes:
        data: bytes = self.pipe.recv_bytes(size)
        if self.header:
            require(data == self.header, "unexpected peer identity or clock")
            self.header = b""
        return data


def frequency() -> int:
    value = ctypes.c_longlong()
    if not ctypes.WinDLL("kernel32").QueryPerformanceFrequency(ctypes.byref(value)):
        raise OSError("QPC unavailable")
    require(value.value == 10_000_000, "unexpected frequency")
    return value.value


def acquire(folder: Path) -> tuple[bytes, str]:
    """One exclusive reservation. No destination, count, retry or fallback option."""
    fresh(folder)
    pins = sources()
    hz = frequency()
    nonce = secrets.token_bytes(16)
    a = 49152 + secrets.randbelow(16384)
    b = 49152 + secrets.randbelow(16384)
    require(any(nonce) and nonce != e.TEST_NONCE and a != b, "session collision")
    header = e.begin(a, b, p.COUNT, hz, False)
    folder.mkdir(exist_ok=False)
    ca.local(folder)
    info: dict = dict(
        schema="wht/loopback-original-v1",
        sources=p.pins(),
        peer=[],
        hashes=[sha(e.payload(nonce, i)) for i in range(1, p.COUNT + 1)],
        complete=False,
    )
    ctx = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        build = p.native.compile_client(work)
        p.reviewed(build)
        require(build["machine"] == "ARM64" and pins == sources(), "wrong build")
        info["build"] = build
        write_once(
            folder / "reservation.json",
            encode(dict(count=p.COUNT, sources=pins, build=build)),
        )
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=p._child, args=(child,))
        try:
            proc.start()
            child.close()
            p._records(
                proc,
                Gate(parent, header),
                work / "echo17_client.exe",
                a,
                b,
                nonce,
                info,
            )
            client = p.ledger(bytes.fromhex(info["client_bytes"]))
            e.audit(client, info["peer"], info["hashes"], False)
            require(
                client[0] == header and hz == frequency() and pins == sources(),
                "end check",
            )
            info["complete"] = True
        finally:
            parent.close()
            child.close()
            if proc.is_alive():
                proc.terminate()
                proc.join(2)
            if proc.is_alive():
                proc.kill()
                proc.join(1)
            info["peer_stopped"] = not proc.is_alive()
            data = encode(info)
            write_once(folder / "ledger.json", data)
    return data, sha(data)


def refusal(
    proof: e.Proof, send: int, received: int, lookup: int, stamp: int, error: int
) -> str:
    """Generated necessary eligibility and chronology gate. Never grants authority."""
    if not e.eligible(proof):
        return "unproved"
    order = e.chronology(send, received, lookup, stamp, error)
    return (
        "conditional"
        if order == "earlier_than_lookup" and stamp - error > send
        else "unresolved"
    )


def summarize(association: dict, digest: str | None) -> dict:
    rows = association["rows"]
    require(
        not association["qualified"]
        and association["source"] is None
        and association["qpc_hz"] == 10_000_000
        and len(rows) == association["echoes"],
        "association",
    )

    def stats(key: str) -> dict:
        values = sorted(r[key] for r in rows)
        return dict(
            min=values[0],
            middle_pair=values[(len(rows) - 1) // 2 : len(rows) // 2 + 1],
            max=values[-1],
        )

    return dict(
        schema="wht/loopback18-v1",
        sources=sources(),
        injected=association["injected"],
        original_sha256=digest,
        origin_authenticated=False,
        echoes=len(rows),
        unsent=association["unsent"],
        unsent_error=association["unsent_error"],
        unsent_changed=association["unsent_changed_bytes"],
        tx=dict(Counter(r["tx_status"] for r in rows)),
        rx=dict(Counter(r["rx_status"] for r in rows)),
        changed=dict(Counter(str(r["changed_bytes"]) for r in rows)),
        control_bytes=dict(Counter(str(r["control_bytes"]) for r in rows)),
        tx_lookups=sum(len(r["attempts"]) for r in rows),
        lookup_after_peer=sum(r["lookup_minus_peer_ticks"] > 0 for r in rows),
        ticks={
            k: stats(k)
            for k in (
                "round_trip_ticks",
                "peer_handling_ticks",
                "send_to_peer_ticks",
                "lookup_minus_peer_ticks",
            )
        },
        qpc_hz=association["qpc_hz"],
        source=None,
        qualified=False,
        comparison_nic=False,
        independent_reference=False,
        utc_error_ns=None,
    )


def replay(raw: bytes, digest: str) -> dict:
    saved = p.saved(raw, digest)
    require(
        saved["machine"] == "ARM64" and not saved["association"]["injected"],
        "wrong platform",
    )
    return summarize(saved["association"], digest)


def simulate() -> dict:
    proof = e.comparison()

    def removed(name: str) -> dict[str, Any]:
        return {name: False}

    test = (100, 160, 220, 120, 1)
    if refusal(proof, *test) != "conditional" or any(
        refusal(replace(proof, **removed(f.name)), *test) != "unproved"
        for f in fields(proof)
    ):
        raise ArithmeticError("eligibility")
    return summarize(e.audit(*e.generated(), True), None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--approved-loopback", type=Path)
    group.add_argument("--simulate", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            (args.replay is None) == (args.digest is None),
            "digest required only on replay",
        )
        target = ca.output_path(args.output)
        if args.simulate:
            score = simulate()
        elif args.replay is not None:
            require(ca.digest(args.replay, 512000) == args.digest, "digest mismatch")
            score = replay(args.replay.read_bytes(), args.digest)
        else:
            folder = fresh(args.approved_loopback)
            require(folder.resolve() != fresh(target).resolve(), "collision")
            score = replay(*acquire(folder))
        write_once(ca.output_path(target), encode(score))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Control disagreement.")
        return 1
    except (*ERRORS, RuntimeError, EOFError, subprocess.SubprocessError) as exc:
        logging.error(
            "Loopback refused or incomplete (%s). Retain private ledger and reservation.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
