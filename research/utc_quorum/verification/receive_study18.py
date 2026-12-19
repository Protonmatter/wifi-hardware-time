"""Counterbalanced loopback study. Only --approved-loopback may start the client."""

from __future__ import annotations
import argparse
from collections import Counter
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
    receive18 as rx,
)

IMAGES = (
    "e3ae3b4cf077894d1f6e1877ace04e0868ee4dc91da2b4ed56ac5c0991f676c9",
    "2d3e7e1c8c9cf13aa7a11a3a6e47ee54f5d1d5a95601126c5f60cbe65384fdd1",
)


def sources() -> dict[str, str]:
    pins = {**base.sources(), **rx.pins()}
    require(
        pins["loopback18.py"]
        == "3e937a923e94aa9921ee5ea5c3eebd887a63d537fb006444b88f576e4727e7cd"
        and pins["receive18.py"]
        == "388dbb70caa56dba64f8ba8f97d8f9a04ba7af2c400dba6765068cd2f762e606",
        "unverified supervisor",
    )
    pins[Path(__file__).name] = sha(Path(__file__).read_bytes())
    return pins


def expected(odd: bool) -> dict:
    require(type(odd) is bool, "assignment")
    return dict(
        machine="ARM64",
        compiler_sha256=p.BUILDS[0][1],
        client_sha256=IMAGES[int(odd)],
        pins=rx.pins(),
    )


def extract(rows: list[dict]) -> tuple[list[dict], list[int]]:
    """Verify one exact supplemental record for each receive. Require a sole timestamp."""
    seq = iter(rows)
    stripped = []
    changed = []
    for item in seq:
        require(item["op"] != "prefill", "orphan control")
        stripped.append(item)
        if item["op"] != "rx":
            continue
        r = next(seq, None)
        require(r is not None and type(r) is dict, "missing prefill")
        if r is None:
            raise ValueError("missing prefill")
        initial = (0x80 + item["id"]) * 0x0101010101010101
        value = item["raw"]
        n = e.changed(initial, value)
        proof = dict(
            op="prefill",
            id=item["id"],
            tries=item["tries"],
            capacity=96,
            control=24,
            header_bytes=16,
            length=24,
            level=65535,
            type=12298,
            initial=initial,
            raw=value,
            changed=n,
        )
        require(
            encode(proof) == encode(r)
            and item["control"] == 24
            and item["status"] == ("zero" if value == 0 else "raw"),
            "ancillary evidence",
        )
        changed.append(n)
    return stripped, changed


def check(info: dict) -> dict:
    require(
        set(info)
        == set(
            "schema sources odd build peer hashes complete peer_stopped client_bytes exit peer_exit stderr_size".split()
        )
        and info["schema"] == "wht/receive-original-v1"
        and info["sources"] == sources()
        and info["build"] == expected(info["odd"])
        and info["peer_stopped"] is True
        and info["complete"] is True
        and encode([info["exit"], info["peer_exit"], info["stderr_size"]])
        == encode([3, 0, 0])
        and type(info["hashes"]) is list
        and len(info["hashes"]) == p.COUNT,
        "supervisor evidence",
    )
    raw = bytes.fromhex(info["client_bytes"])
    require(raw.hex() == info["client_bytes"], "encoding")
    rows, changes = extract(p.ledger(raw))
    a = e.audit(rows, info["peer"], info["hashes"], False)
    require(a["qpc_hz"] == 10_000_000 and len(changes) == p.COUNT, "clock or tally")
    send = {v["id"]: v["after"] for v in rows if v["op"] == "send"}
    lookup = {v["id"]: v["before"] for v in rows if v["op"] == "tx" and v["tries"] == 1}
    arms = {}
    for delayed in (False, True):
        ids = [i for i in send if ((i % 2) == info["odd"]) == delayed]
        lags = [lookup[i] - send[i] for i in ids]
        require(
            len(ids) == 4 and (not delayed or min(lags) >= 50000), "delay not verified"
        )
        # First lookup entry, never a later successful poll.
        gaps = [lookup[i] - info["peer"][2 * i - 1]["after"] for i in ids]
        arms["delayed" if delayed else "immediate"] = dict(
            count=len(ids),
            delay_ticks=sorted(lags),
            lookup_minus_peer_ticks=sorted(gaps),
            after_peer=sum(k > 0 for k in gaps),
            tx=dict(Counter(a["rows"][i - 1]["tx_status"] for i in ids)),
            rx=dict(Counter(a["rows"][i - 1]["rx_status"] for i in ids)),
        )
    return dict(
        schema="wht/receive18-v1",
        sources=info["sources"],
        injected=False,
        odd=info["odd"],
        client_sha256=info["build"]["client_sha256"],
        association=base.summarize(a, sha(encode(info))),
        rx_changes=dict(Counter(str(k) for k in changes)),
        arms=arms,
        delay_separated=min(arms["delayed"]["delay_ticks"])
        > max(arms["immediate"]["delay_ticks"]),
        qualified=False,
        clock_source=None,
    )


def replay(raw: bytes, digest: str) -> dict:
    require(0 < len(raw) < 512000 and sha(raw) == digest, "digest")
    info = json.loads(raw)
    require(type(info) is dict and encode(info) == raw, "ledger")
    return check(info)


def complete(info: dict, stopped: bool) -> None:
    # No incomplete or unaudited session can acquire the completion mark.
    require(
        stopped and info["complete"] is False, "peer still active or already closed"
    )
    check(dict(info, peer_stopped=True, complete=True))
    info["complete"] = True


def acquire(folder: Path, odd: bool) -> dict:
    """An exclusive local supervisor reuses the original peer, call bridge and gate."""
    base.fresh(folder)
    build = expected(odd)
    pins = sources()
    hz = base.frequency()
    a, b = (49152 + secrets.randbelow(16384) for _ in range(2))
    nonce = secrets.token_bytes(16)
    require(any(nonce) and nonce != e.TEST_NONCE and a != b, "session collision")
    header = e.begin(a, b, p.COUNT, hz, False)
    folder.mkdir(exist_ok=False)
    ca.local(folder)
    info: dict = dict(
        schema="wht/receive-original-v1",
        sources=pins,
        odd=odd,
        build=build,
        peer=[],
        hashes=[sha(e.payload(nonce, i)) for i in range(1, p.COUNT + 1)],
        complete=False,
    )
    ctx = multiprocessing.get_context("spawn")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        require(rx.build(work, odd) == build and sources() == pins, "image drift")
        write_once(
            folder / "reservation.json",
            encode(dict(build=build, sources=pins, count=p.COUNT, odd=odd)),
        )
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=p._child, args=(child,))
        try:
            proc.start()
            child.close()
            p._records(
                proc,
                base.Gate(parent, header),
                work / "echo17_client.exe",
                a,
                b,
                nonce,
                info,
            )
            require(hz == base.frequency() and pins == sources(), "changed source")
            complete(info, not proc.is_alive())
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
    return replay(data, sha(data))


def simulate() -> dict:
    cases = []
    for odd in (False, True):
        fixture = rx.simulate(odd)
        clean, counts = extract(fixture["ledger"])
        require(
            clean[0]["injected"] is True and counts == [0, 4, 8, 0, 8, 8, 8, 8],
            "injected controls",
        )
        cases.append(
            dict(odd=odd, changed=counts, ledger_sha256=fixture["ledger_sha256"])
        )
    return dict(
        schema="wht/receive18-generated-v1",
        injected=True,
        cases=cases,
        sources=sources(),
        qualified=False,
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--approved-loopback", type=Path)
    mode.add_argument("--replay", type=Path)
    mode.add_argument("--simulate", action="store_true")
    cli.add_argument("--delay", choices=("even", "odd"))
    cli.add_argument("--digest")
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        require(
            (args.digest is None) == (args.replay is None)
            and (args.delay is None) == (args.approved_loopback is None),
            "mode",
        )
        output = ca.output_path(args.output)
        if args.simulate:
            result = simulate()
        elif args.replay is not None:
            require(ca.digest(args.replay, 512000) == args.digest, "changed data")
            result = replay(args.replay.read_bytes(), args.digest)
        else:
            folder = base.fresh(args.approved_loopback)
            require(folder.resolve() != base.fresh(output).resolve(), "collision")
            result = acquire(folder, args.delay == "odd")
        write_once(ca.output_path(output), encode(result))
        return 0 if args.simulate else 3
    except (ArithmeticError, rx.Disagreement):
        logging.error("Generated control or arithmetic disagreement.")
        return 1
    except (*ERRORS, RuntimeError, EOFError, subprocess.SubprocessError) as exc:
        logging.error(
            "Receive study refused or incomplete (%s). Preserve private records.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
