"""B14.17B. Two ledgers, an isolated generator and an opt-in loopback supervisor."""

from __future__ import annotations

import argparse
from collections.abc import Callable
import ctypes
import json
import logging
import multiprocessing
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
from typing import Any

from clock_observer import echo_evidence as e
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca, echo17_native as native

LOCAL = "127.0.0.1"
COUNT = 8
# Only allow binaries reproduced by the offline builds for this experiment.
BUILDS = (
    (
        "ARM64",
        "dd57fcd0ac8fdb6a11f80f01189a76b15f97257611a5001838fa2fec72fcff2b",
        "c6cd5bfcfe0b7ef09361bea603931a3814873d5a7b9088525c0eb6b7ac746ee6",
    ),
    (
        "AMD64",
        "71b5252c224dc8729b7db863dde63ecff9d873a430799c51a6e371adb9015fa8",
        "53b649d6c55f1d5beb908ccff786b59b410b6d10263a28a5d26a7928cc1dee6c",
    ),
)


def reviewed(build: dict) -> None:
    require(
        type(build) is dict
        and set(build) == {"machine", "compiler_sha256", "client_sha256", "pins"}
        and build["pins"] == native.pins()
        and (build["machine"], build["compiler_sha256"], build["client_sha256"])
        in BUILDS,
        "unreviewed image",
    )


def pins() -> dict[str, str]:
    sources = native.pins()
    for p in (Path(__file__), Path(e.__file__)):
        sources[p.name] = sha(p.read_bytes())
    return sources


def _unique(items: list[tuple[str, Any]]) -> dict:
    out = dict(items)
    require(len(out) == len(items), "duplicate key")
    return out


def _invalid(_: str) -> None:
    raise ValueError("invalid number")


def ledger(data: bytes) -> list[dict]:
    require(0 < len(data) <= 100000 and data.endswith(b"\n"), "incomplete ledger")
    lines = data.splitlines()
    require(len(lines) <= 100, "operation limit")
    rows = [
        json.loads(line, object_pairs_hook=_unique, parse_constant=_invalid)
        for line in lines
    ]
    require(all(type(x) is dict for x in rows), "invalid record")
    return rows


def serve(
    s: Any,
    client: int,
    peer: int,
    nonce: bytes,
    count: int,
    now: Callable[[], int],
    emit: Callable[[dict], None],
    stop: int = 2**63 - 1,
) -> None:
    """One exact echo per expected request. This function cannot choose an endpoint."""
    e.begin(client, peer, count, 10_000_000, False)
    last = 0

    def stamp() -> int:
        nonlocal last
        t = now()
        require(type(t) is int and last <= t < stop, "deadline or reversal")
        last = t
        return t

    def verify() -> None:
        require(
            s.getsockname() == (LOCAL, peer) and s.getpeername() == (LOCAL, client),
            "wrong socket",
        )

    for i in range(1, count + 1):
        expected = e.payload(nonce, i)
        verify()
        before = stamp()
        data = s.recv(33)
        after = stamp()
        require(data == expected, "unexpected, truncated or duplicate request")
        emit(e.peer_record("received", i, before, after, sha(data)))
        verify()
        before = stamp()
        n = s.send(data)
        after = stamp()
        require(n == len(data), "short echo")
        emit(e.peer_record("echoed", i, before, after, sha(data)))


def _child(channel: Any) -> None:
    """Private, time-bounded peer process. No listen address or arbitrary echo mode."""
    try:
        request = channel.recv_bytes(20)
        require(len(request) == 20, "peer startup")
        a, b = (
            int.from_bytes(request[:2], "little"),
            int.from_bytes(request[2:4], "little"),
        )
        nonce = request[4:]
        require(any(nonce) and nonce != e.TEST_NONCE, "invalid session")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)

        def read(name: str) -> int:
            x = ctypes.c_longlong()
            if not getattr(kernel, name)(ctypes.byref(x)):
                raise OSError("QPC failed")
            return x.value

        def now() -> int:
            return read("QueryPerformanceCounter")

        hz = read("QueryPerformanceFrequency")
        header = e.begin(a, b, COUNT, hz, False)

        def emit(record: dict) -> None:
            channel.send_bytes(encode(record))

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.settimeout(2.5)
            s.bind((LOCAL, b))
            s.connect((LOCAL, a))
            emit(header)
            serve(s, a, b, nonce, COUNT, now, emit, now() + 12 * hz)
        emit(dict(op="end", received=COUNT, echoed=COUNT, closed=True))
    except (*ERRORS, EOFError, RuntimeError):
        raise SystemExit(2) from None
    finally:
        channel.close()


def _records(
    proc: Any, pipe: Any, client: Path, a: int, b: int, nonce: bytes, info: dict
) -> None:
    expiry = time.monotonic() + 15

    def read() -> dict:
        remaining = expiry - time.monotonic()
        require(remaining > 0 and pipe.poll(remaining), "peer timeout")
        return json.loads(
            pipe.recv_bytes(4096), object_pairs_hook=_unique, parse_constant=_invalid
        )

    pipe.send_bytes(a.to_bytes(2, "little") + b.to_bytes(2, "little") + nonce)
    peer = info["peer"]
    header = read()
    require(
        header == e.begin(a, b, COUNT, header["frequency"], False), "peer preflight"
    )
    peer.append(header)
    require(
        sha(client.read_bytes()) == info["build"]["client_sha256"] and proc.is_alive(),
        "client or peer changed",
    )
    timeout = min(12.0, expiry - time.monotonic())
    require(timeout > 0, "supervisor deadline")
    try:
        run = subprocess.run(
            [client, "--approved-loopback", str(a), str(b), str(COUNT)],
            cwd=client.parent,
            input=nonce.hex().encode("ascii") + b"\n",
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        info["client_partial"] = (exc.stdout or b"").hex()
        raise
    else:
        info["exit"] = run.returncode
        info["stderr_size"] = len(run.stderr)
        info["client_bytes"] = run.stdout.hex()
    finally:
        # Preserve queued evidence even on a failed or killed client. Never send again.
        try:
            for _ in range(2 * COUNT + 1):
                peer.append(read())
        except (EOFError, OSError, ValueError) as exc:
            info["peer_incomplete"] = type(exc).__name__
        finally:
            proc.join(max(0.0, expiry - time.monotonic()))
            info["peer_exit"] = proc.exitcode
    require(
        time.monotonic() < expiry
        and "peer_incomplete" not in info
        and proc.exitcode == 0
        and run.returncode == 3
        and not run.stderr,
        "incomplete run",
    )


def launch(folder: Path) -> str:
    """A single private run requires an explicit switch. Never called by replay."""
    require(os.name == "nt" and not folder.exists(), "new private path required")
    ca.output_path(folder)
    folder.mkdir(exist_ok=False)
    sources = pins()
    # The two child processes receive the nonce over pipes, never as an argument.
    nonce = secrets.token_bytes(16)
    require(any(nonce) and nonce != e.TEST_NONCE, "test session")
    a = 49152 + secrets.randbelow(16384)
    b = 49152 + secrets.randbelow(16384)
    require(a != b, "port collision")
    hashes = [sha(e.payload(nonce, i)) for i in range(1, COUNT + 1)]
    info: dict = dict(
        schema="wht/loopback-original-v1",
        sources=sources,
        peer=[],
        hashes=hashes,
        complete=False,
    )
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp)
        info["build"] = native.compile_client(target)
        reviewed(info["build"])
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=_child, args=(child,))
        write_once(
            folder / "reservation.json", encode(dict(count=COUNT, sources=sources))
        )
        try:
            proc.start()
            child.close()
            _records(proc, parent, target / "echo17_client.exe", a, b, nonce, info)
            e.audit(
                ledger(bytes.fromhex(info["client_bytes"])), info["peer"], hashes, False
            )
            require(sources == pins(), "changed build")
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
    return sha(data)


def saved(raw: bytes, digest: str) -> dict:
    """Check equality to a separately retained digest. It cannot attest origin."""
    require(0 < len(raw) < 512000 and sha(raw) == digest, "ledger digest")
    info = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid)
    source = pins()
    require(
        type(info) is dict
        and set(info)
        == set(
            "schema complete peer_stopped sources build exit peer_exit stderr_size hashes client_bytes peer".split()
        )
        and all(type(info[k]) is int for k in ("exit", "peer_exit", "stderr_size"))
        and type(info["hashes"]) is list
        and type(info["peer"]) is list
        and info.get("schema") == "wht/loopback-original-v1"
        and info["complete"] is True
        and info["peer_stopped"] is True
        and info["sources"] == source
        and info["exit"] == 3
        and info["peer_exit"] == 0
        and info["stderr_size"] == 0
        and len(info["hashes"]) == COUNT,
        "saved origin",
    )
    reviewed(info["build"])
    data = bytes.fromhex(info["client_bytes"])
    require(data.hex() == info["client_bytes"], "client encoding")
    rows = ledger(data)
    assoc = e.audit(rows, info["peer"], info["hashes"], False)
    return dict(
        schema="wht/echo-saved-v1",
        origin_authenticated=False,
        evidence="saved-loopback",
        original_sha256=digest,
        association=assoc,
        sources=source,
        machine=info["build"]["machine"],
        client_sha256=info["build"]["client_sha256"],
        qualified=False,
        clock_mapping=None,
        reference=None,
        known_capable_interface=False,
    )


def demo() -> dict:
    c, p, h = e.generated()
    assoc = e.audit(c, p, h, True)
    # A returned word with a single changed byte can still resemble a legitimate timestamp.
    v = e.fill(1, 1)
    return dict(
        schema="wht/echo-demo-v1",
        sources=pins(),
        live=False,
        association=assoc,
        partial_write_bytes=e.changed(v, v ^ 1),
        partial_status=e.classify(1, 1, 0, 8, v ^ 1),
        same_value_status=e.classify(1, 1, 0, 8, v),
        comparison_control=e.eligible(e.comparison()),
        known_capable_interface=False,
        chronology=[
            e.chronology(100, 160, 200 + d, t + d * late, 1)
            for t, late in ((115, 0), (200, 1))
            for d in (0, 50000)
        ],
        reference=None,
        qualified=False,
        clock_mapping=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--simulate", action="store_true")
    group.add_argument("--replay", type=Path)
    group.add_argument("--approved-loopback", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        require(
            (args.replay is None) == (args.digest is None),
            "supply the original digest on replay",
        )
        if args.simulate:
            result = demo()
        elif args.replay is not None:
            require(ca.digest(args.replay, 512000) == args.digest, "changed ledger")
            result = saved(args.replay.read_bytes(), args.digest)
        else:
            require(
                args.output.resolve() != args.approved_loopback.resolve(),
                "output collision",
            )
            digest = launch(args.approved_loopback)
            result = saved(
                (args.approved_loopback / "ledger.json").read_bytes(), digest
            )
        write_once(ca.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Independent control disagreed.")
        return 1
    except (*ERRORS, RuntimeError, EOFError, subprocess.SubprocessError) as exc:
        logging.error(
            "Peer control refused or incomplete (%s). Preserve any private record. Do not retry an attempted session.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
