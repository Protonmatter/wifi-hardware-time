"""Static build and one saved B4 transcript. No device, socket or packet entry point."""

from __future__ import annotations
import argparse
import json
import logging
from pathlib import Path
import re
import struct

from clock_observer.capture import encode, sha, write_once
from clock_observer.clock_closure import number
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca, udp_offline

CONTROL = "f50dd2303497b549756211a9ccc9bc17f69d2d3e9b3972904b9aea938db509e4"
KEYS = ("*softwaretimestamp", "*ptphardwaretimestamp")
INF = "84837cac37721a423a1459ec8f8e2f68015c09d0ec4c7ffdf6268701a9cfcbb7"
CAT = "76f90201bd8d4e24fdfaf15e4ae43480b9a02a6d7cb571fbe15322ffc0f0bfe1"
SDK = {
    "shared/mstcpip.h": (
        "73766ccfdf28d1005f5e40662f66c63fe221ee5d5eef82622e878e97e8ea1a32",
        "SIO_TIMESTAMPING TIMESTAMPING_CONFIG SO_TIMESTAMP SO_TIMESTAMP_ID SIO_GET_TX_TIMESTAMP",
    ),
    "shared/ws2def.h": (
        "57c53a7faa53bb1acfec935eb8e562b1f2d51069a7f30ac3dfa2e046dd6c304f",
        "WSA_CMSG_SPACE WSA_CMSG_LEN",
    ),
    "um/MSWSock.h": (
        "3b3e501df4fae9683e4216f909083ca1e0278efa99f8624655c6742439e8d5c7",
        "LPFN_WSARECVMSG WSAID_WSARECVMSG",
    ),
    "um/iphlpapi.h": (
        "639cf8963b00a11fdffa8955ef71e9ca2294f0fbb4193d5df3823e64ab8f5c51",
        "GetInterfaceActiveTimestampCapabilities GetInterfaceSupportedTimestampCapabilities CaptureInterfaceHardwareCrossTimestamp",
    ),
    "shared/ntddndis.h": (
        "c2d369a293e68fb895be2c2d7afad55af098ca395363f709c8c7eb6611852a40",
        "AllReceiveSw AllTransmitSw TaggedTransmitSw",
    ),
    "um/winsock2.h": (
        "15098cbb8780bf917b155e2a7df9201f9768717a26544ec3912fd32addcea2c7",
        "WSASendMsg",
    ),
}
INPUTS = {
    "precheck.json": "b38b33bfd05758f91c48af0b1e10af131ba02b53271012c5e5199a09403c9433",
    "pins.json": "00947ed22f0fff5735d8ba7c167f880a61f5738b72413325eb32e0ef64558b41",
    "armed.json": "52b252fa56a60a87ac2bc919e198c390fa274b6e24307db8014ed700b7026170",
    "wire.ndjson": "c96a1d33f1d882e562a2e49e7948db2137489fe42dfd83bdc6e125a436ba1e0b",
    "done.json": "2dda40bd461ac5f9d4e2473c131f904a4fccfa710b02d6170001487fb522b921",
}


def pins() -> dict[str, str]:
    p = Path(__file__)
    control = p.parents[1] / "docs" / "CONTROL-B14.16B.md"
    d = udp_offline.pins()
    for f in [p, p.with_name("udp_control.cpp"), control, Path(ca.__file__)]:
        d[f.name] = sha(f.read_bytes())
    require(d[control.name] == CONTROL, "control changed")
    return d


def inf_rows(data: str, unrelated: list[int] | None = None) -> dict[str, list[int]]:
    """Lexical counts by non-string section, strings section and inline comment.

    Does not resolve section activation, string expansion or registry state.
    """
    result = {name: [0, 0, 0] for name in KEYS}
    group = 0
    for line, raw in enumerate(data.casefold().splitlines(), 1):
        quoted = False
        body, comment = raw, ""
        for i, c in enumerate(raw):
            if c == '"':
                quoted = not quoted
            if c == ";" and not quoted:
                body, comment = raw[:i], raw[i + 1 :]
                break
        if quoted:
            # One unrelated value on the pinned build has an unmatched quote.
            # Never assign an ambiguous token or section to a keyword bucket.
            if (
                unrelated is None
                or any(k in raw for k in KEYS)
                or raw.lstrip().startswith("[")
            ):
                raise ValueError("ambiguous INF")
            unrelated.append(line)
            continue
        if body.strip().startswith("["):
            group = int(bool(re.fullmatch(r"\[strings(?:\.[^]]+)?\]", body.strip())))
        for key in KEYS:
            result[key][group] += int(key in body)
            result[key][2] += int(key in comment)
    return result


def read(path: Path, pin: str, limit: int = 8 << 20) -> bytes:
    require(ca.digest(path, limit) == pin, "input pin mismatch")
    data = ca.local(path).read_bytes()
    require(sha(data) == pin, "input changed")
    return data


def unpack(data: bytes, pin: str) -> dict:
    require(sha(data) == pin, "invalid record")
    value = json.loads(data)
    require(type(value) is dict, "object")
    return value


def inventory(driver: Path, copy: Path, sdk: Path) -> dict:
    ca.catalog(driver, copy)
    image = read(driver, ca.DRIVER, 64 << 20)
    offset = int.from_bytes(image[60:64], "little")
    require(
        image[:2] == b"MZ" and image[offset : offset + 6] == b"PE\0\0\x64\xaa",
        "driver architecture",
    )
    info = read(driver.with_suffix(".inf"), INF).decode("utf-16")
    read(driver.with_suffix(".cat"), CAT)
    headers = {}
    for path, (digest, terms) in SDK.items():
        rows = read(sdk / path, digest).decode("latin1").splitlines()
        lines = {}
        for key in terms.split():
            hits = [
                i + 1
                for i, line in enumerate(rows)
                if not line.strip().startswith(("//", "*"))
                and re.search(r"\b" + key + r"\b", line)
            ]
            require(bool(hits), "missing SDK token")
            lines[key] = hits
        headers[path] = dict(sha256=digest, lines=lines)
    require("1.0.4374.1300" in info, "driver version")
    unrelated: list[int] = []
    keywords = inf_rows(info, unrelated)
    return dict(
        driver=ca.DRIVER,
        version="1.0.4374.1300",
        machine="ARM64",
        catalog=ca.CATALOG,
        inf=INF,
        cat=CAT,
        keywords=keywords,
        unrelated_unmatched_quotes=unrelated,
        sdk="10.0.26100.0",
        headers=headers,
    )


def zero_lookup(rows: list[dict]) -> list[int]:
    """Strict validator of the one preserved result, never a live classifier."""
    require(len(rows) == 3, "length")
    a, b, c = rows
    last = 0
    for x, op, status, err, n, k in zip(
        rows,
        ("send", "tx", "tx"),
        ("sent", "pending", "zero"),
        (0, 10035, 0),
        (12, 0, 8),
        (0, 1, 2),
        strict=True,
    ):
        require(
            all(
                number(x[key])
                for key in (
                    "id",
                    "before",
                    "after",
                    "deadline",
                    "bytes",
                    "raw",
                    "error",
                    "tries",
                    "control",
                )
            )
            and x["id"] == 1
            and x["op"] == op
            and x["status"] == status
            and x["tries"] == k
            and x["error"] == err
            and x["bytes"] == n
            and x["raw"] == 0
            and x["control"] == (24 if k == 0 else 0)
            and x["deadline"] == a["deadline"]
            and last <= x["before"] <= x["after"] < x["deadline"],
            "wrong TX result",
        )
        last = x["after"]
    return [b["before"] - a["before"], c["after"] - a["before"]]


def saved(folder: Path, source: dict[str, str]) -> dict:
    payload = {k: read(folder / k, v) for k, v in INPUTS.items()}

    def row(k: str) -> dict:
        return unpack(payload[k], INPUTS[k])

    pre, manifest, run, done = map(
        row, ("precheck.json", "pins.json", "armed.json", "done.json")
    )
    require(
        done == dict(rc=1, stderr_bytes=0, hash=INPUTS["wire.ndjson"], unchanged=True)
        and run["preflight"] == INPUTS["precheck.json"]
        and run["roster"] == 8
        and run["timeout"] == 15
        and all(
            source[k] == manifest[k]
            for k in ("udp_control.cpp", "udp_winsock.cpp", "udp_timestamp.hpp")
        ),
        "run mismatch",
    )
    caps = {}
    for v, op in zip(
        pre["capabilities"], ("supported", "active", "cross"), strict=True
    ):
        require(
            v["operation"] == op
            and v["return_code"] == 23
            and v["values"] is None
            and not v["markers_requested"]
            and int(v["qpc_frequency_hz"]) == 10**7
            and v["interface_index"] == pre["route"]["ifindex"]
            and v["interface_guid"].casefold() == pre["route"]["guid"],
            "capability",
        )
        caps[op] = dict(
            error=23, values=None, ticks=int(v["qpc_after"]) - int(v["qpc_before"])
        )
    data = [json.loads(line) for line in payload["wire.ndjson"].splitlines()]
    require(
        data[0] == dict(op="begin", frequency=10000000)
        and data[-1]
        == dict(
            op="end",
            send_calls=1,
            receive_calls=0,
            poll_calls=2,
            final_route=True,
            exit=1,
        ),
        "call counts",
    )
    ops = data[1:-1]
    require(
        [x["op"] for x in ops]
        == "startup initial_route socket bind_connect configure route_binding send tx tx wait route_binding close cleanup".split(),
        "order",
    )
    zero_lookup(ops[6:9])
    require(
        ops[4]["status"] == "configured"
        and ops[9]["status"] == "timeout"
        and all(
            x["status"] == "ok"
            for x in ops
            if x["op"] not in ("configure", "send", "tx", "wait")
        ),
        "terminal status",
    )
    origin = ops[6]["before"]
    last = 0
    intervals = []
    for x in ops:
        require(last <= x["before"] <= x["after"], "clock order")
        last = x["after"]
        intervals.append(
            {
                **x,
                "before": x["before"] - origin,
                "after": x["after"] - origin,
                "deadline": x["deadline"] - origin if x["deadline"] else None,
            }
        )
    return dict(
        saved=True,
        capabilities=caps,
        raw_sha256=INPUTS["wire.ndjson"],
        build=manifest,
        qpc_hz=10**7,
        planned=8,
        attempted=1,
        unattempted=7,
        echoes=0,
        rx_calls=0,
        tx_usable=0,
        tx_zero=1,
        tx_overwrite_known=False,
        route_checks_passed=True,
        control_exit=1,
        terminal="wait_timeout",
        timeline=intervals,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("driver", "catalog-copy", "sdk", "private-control", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        source = pins()
        build = inventory(args.driver, args.catalog_copy, args.sdk)
        result = saved(args.private_control, source)
        require(source == pins(), "source drift")
        write_once(
            ca.output_path(args.output),
            encode(
                dict(
                    schema="wht/udp-evidence-v1",
                    sources=source,
                    inventory=build,
                    control=result,
                    qualified=False,
                    publication_authorized=False,
                    stamp_source=None,
                    clock_mapping=None,
                    rf_event=None,
                    utc_error_ns=None,
                )
            ),
        )
        return 3
    except ArithmeticError:
        logging.error("Evidence disagreement.")
        return 1
    except (*ERRORS, struct.error, RuntimeError) as exc:
        logging.error(
            "Saved audit refused (%s). Check source, build, SDK, private files and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
