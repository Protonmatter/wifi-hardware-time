"""B14.19B. One explicit loopback session, or strictly offline generation and replay."""

from __future__ import annotations

import argparse
import json
import logging
import multiprocessing
from pathlib import Path
import secrets
import subprocess
import tempfile

from clock_observer import echo_evidence as e
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import (
    clock_archive as ca,
    echo17_peer as p,
    loopback18 as base,
    option_evidence19 as evidence,
    option_native19 as native,
)

IMAGES = {
    "off": "dfa8b3f82bc1b2991e9a07d085484e6bffcfae58bf8a1d7805ef8509e1baa815",
    "rx": "1f44e645bac9575890316c28879588347c7207242edc354480c3816728ee0308",
    "tx": "3cf42262be450f61a5b59470c374f6a8b0cfcddeba7bce553b9f571819c8b468",
    "both": "c6057a1a102817063c78bcfbba06da251c31b5419d7345d34089c12d2ace096c",
}
REQUIRED = {
    "loopback18.py": "3e937a923e94aa9921ee5ea5c3eebd887a63d537fb006444b88f576e4727e7cd",
    "option_native19.py": "01526bea28b53e0f917add4a7d5a95a6548115b7faab36602d824a6e938c6a12",
    "option_evidence19.py": "ea5107eeb9bba2f59336d92fce45cf18157539f8d81855b5e6d22639dafad092",
    "clock_archive.py": "ed72622b049a8b9698dbb420af63c6bad0c8f381745099303d5d3e76757eb0cc",
    "capture.py": "5768661dd371cc967fe9c58dcbef4549520181fc6f7917ae1f5840328091191b",
    "station_handoff.py": "9ea83187693fdd8fe84cb2c83a8fd4937c0ca652a7c6a9d58408ead3c957eeaa",
    "clock_closure.py": "a821f52e0d13ef853cb7d07cfd7a25b077b37b035e5ad474386926eae09929a9",
}


def sources() -> dict[str, str]:
    pins = {**base.sources(), **native.pins()}
    for path in (
        Path(__file__),
        Path(evidence.__file__),
        Path(ca.__file__),
        *(
            Path(e.__file__).parent / name
            for name in ("capture.py", "station_handoff.py", "clock_closure.py")
        ),
    ):
        pins[path.name] = sha(path.read_bytes())
    require(REQUIRED.items() <= pins.items(), "source drift")
    return pins


def expected(mode: str) -> dict:
    return dict(
        machine="ARM64",
        compiler_sha256=p.BUILDS[0][1],
        client_sha256=IMAGES[mode],
        pins=native.pins(),
    )


def simulate() -> dict:
    results = {}
    for mode in IMAGES:
        result = evidence.audit(mode, *evidence.generated(mode), True)
        tx = mode in ("tx", "both")
        if (
            result["rx"] != {"zero": 1, "absent": 1, "raw": 6}
            or result["rx_changes"] != {"0": 2, "4": 1, "8": 4}
            or result["tx"] != ({"zero": 1, "opaque": 7} if tx else {})
            or result["tx_lookups"] != (8 if tx else 0)
        ):
            raise ArithmeticError("generated result mismatch")
        results[mode] = result
    return dict(
        schema="wht/option19-generated-v1",
        sources=sources(),
        injected=True,
        qualified=False,
        modes=results,
    )


def _rows(raw: bytes) -> list[dict]:
    # Up to 104 exchange records plus header, setup, control and shutdown.
    require(
        0 < len(raw) <= 100000 and raw.endswith(b"\n") and len(raw.splitlines()) <= 115,
        "client framing",
    )
    return [
        json.loads(line, object_pairs_hook=p._unique, parse_constant=p._invalid)
        for line in raw.splitlines()
    ]


def replay(raw: bytes, digest: str) -> dict:
    """Recheck an original against a separately retained digest, without launch."""
    require(0 < len(raw) <= 512000 and sha(raw) == digest, "ledger digest")
    info = json.loads(raw, object_pairs_hook=p._unique, parse_constant=p._invalid)
    require(
        type(info) is dict
        and encode(info) == raw
        and set(info)
        == set(
            "schema sources mode build hashes peer client_bytes exit peer_exit stderr_size complete peer_stopped".split()
        ),
        "original schema",
    )
    mode = info["mode"]
    pins = sources()
    build = expected(mode)
    require(
        info["schema"] == "wht/option19-original-v1"
        and info["complete"] is True
        and info["peer_stopped"] is True
        and info["sources"] == pins
        and info["build"] == build
        and encode([info["exit"], info["peer_exit"], info["stderr_size"]])
        == encode([3, 0, 0]),
        "incomplete or wrong build",
    )
    data = bytes.fromhex(info["client_bytes"])
    require(data.hex() == info["client_bytes"], "noncanonical bytes")
    summary = evidence.audit(mode, _rows(data), info["peer"], info["hashes"], False)
    return dict(
        schema="wht/option19-v1",
        sources=pins,
        client_sha256=build["client_sha256"],
        original_sha256=digest,
        **summary,
    )


def _collect(info: dict, image: Path, header: dict, nonce: bytes) -> None:
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    proc = ctx.Process(target=p._child, args=(child,))
    try:
        proc.start()
        child.close()
        p._records(
            proc,
            base.Gate(parent, header),
            image,
            header["client_port"],
            header["peer_port"],
            nonce,
            info,
        )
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


def acquire(folder: Path, mode: str) -> tuple[bytes, str]:
    """Single-use private directory. No fallback, resend or alternate destination."""
    base.fresh(folder)
    pins = sources()
    build = expected(mode)
    hz = base.frequency()
    nonce = secrets.token_bytes(16)
    require(any(nonce) and nonce != e.TEST_NONCE, "invalid session")
    a, b = 49152 + secrets.randbelow(16384), 49152 + secrets.randbelow(16384)
    header = e.begin(a, b, p.COUNT, hz, False)
    folder.mkdir(exist_ok=False)
    ca.local(folder)
    info: dict = dict(
        schema="wht/option19-original-v1",
        sources=pins,
        mode=mode,
        peer=[],
        hashes=[sha(e.payload(nonce, i)) for i in range(1, p.COUNT + 1)],
        complete=False,
    )
    write_once(
        folder / "reservation.json",
        encode(dict(count=p.COUNT, mode=mode, sources=pins, expected=build)),
    )
    try:
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            work = ca.local(Path(tmp))
            info["build"] = native.build(work, mode)
            image = ca.local(work / "echo17_client.exe")
            require(
                info["build"] == build
                and sha(image.read_bytes()) == IMAGES[mode]
                and sources() == pins,
                "unreviewed client",
            )
            _collect(info, image, header, nonce)
            rows = _rows(bytes.fromhex(info["client_bytes"]))
            evidence.audit(mode, rows, info["peer"], info["hashes"], False)
            require(
                info["peer_stopped"] is True
                and encode(rows[0]) == encode(header)
                and base.frequency() == hz
                and sources() == pins,
                "end check",
            )
        info["complete"] = True
    finally:
        data = encode(info)
        write_once(folder / "ledger.json", data)
    return data, sha(data)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--simulate", action="store_true")
    group.add_argument("--replay", type=Path)
    group.add_argument("--approved-loopback", type=Path)
    parser.add_argument("--mode", choices=tuple(IMAGES))
    parser.add_argument("--digest")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            (args.approved_loopback is None) == (args.mode is None)
            and (args.replay is None) == (args.digest is None),
            "mode only for activation, digest only for replay",
        )
        target = ca.output_path(args.output)
        if args.simulate:
            score = simulate()
        elif args.replay is not None:
            require(ca.digest(args.replay, 512000) == args.digest, "digest mismatch")
            score = replay(args.replay.read_bytes(), args.digest)
        else:
            folder = base.fresh(args.approved_loopback)
            require(folder.resolve() != base.fresh(target).resolve(), "path collision")
            score = replay(*acquire(folder, args.mode))
        write_once(ca.output_path(target), encode(score))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Generated option comparison disagreed.")
        return 1
    except (*ERRORS, RuntimeError, EOFError, subprocess.SubprocessError) as exc:
        logging.error(
            "Option study refused or incomplete (%s). Preserve reservation and ledger.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
