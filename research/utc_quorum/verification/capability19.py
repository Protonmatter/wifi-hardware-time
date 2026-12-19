"""Read-only Windows timestamp support and active configuration, or file-only replay."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

from clock_observer.capture import encode, sha, write_once
from clock_observer.clock_closure import number
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca, loopback18 as base
from verification.udp_offline import compiler

HERE = Path(__file__).resolve().parent
IDENTITY = HERE / "identity19.ps1"
HELPER = HERE.parents[1] / "windows_timestamps" / "ndis_query_probe.c"
PLAN = HERE.parent / "docs" / "EXPERIMENT-B14.19.md"
PINS = {
    IDENTITY.name: "0e7ca704c1b70a80bc650a4e84405a47282ca1424ff657e322fcd77397f22395",
    HELPER.name: "ee9adfa33159f3c73eb55842fba1c923cfbb37f6118df2974811e607b774d4a4",
    PLAN.name: "c7b91db711c7702847b1d87b51f6bb9153a9d6345bb746593f1801ba00afd267",
}
IMAGE = "5e08163c50e3eb76ca552e7ca417cd67177af3a90edc9d6f035bd01829034bf0"
DRIVER = "ca884ce1a22113194f3c467f36abc39afb0c137e5a7a8e2697420438b21e4115"
KEYS = ("*PtpHardwareTimestamp", "*SoftwareTimestamp")
GENERAL = ("all_receive", "all_transmit", "tagged_transmit")
PTP = tuple(
    f"ptp_ipv{v}_{p}_{d}"
    for v in (4, 6)
    for p in ("event", "all")
    for d in ("receive", "transmit")
)
LAYER = ("hardware_capabilities", "software_capabilities")
OPS = ("supported", "active")


def pins() -> dict:
    result = base.sources()
    for f in (Path(__file__), IDENTITY, HELPER, PLAN):
        result[f.name] = sha(f.read_bytes())
    require(PINS.items() <= result.items(), "inventory drift")
    return result


def decimal(v: str) -> int:
    require(
        type(v) is str
        and 1 <= len(v) <= 20
        and v.isascii()
        and v.isdecimal()
        and str(int(v)) == v
        and number(int(v)),
        "counter",
    )
    return int(v)


def check_identity(d: dict) -> None:
    require(
        type(d) is dict
        and set(d)
        == set(
            "index guid luid driver version physical_entries up ethernet_up keywords".split()
        )
        and type(d["guid"]) is str
        and str(uuid.UUID(d["guid"])) == d["guid"]
        and uuid.UUID(d["guid"]).int != 0
        and number(d["index"])
        and 0 < d["index"] <= 0x7FFFFFFF
        and decimal(d["luid"]) > 0
        and d["driver"] == DRIVER
        and d["version"] == "1.0.4374.1300"
        and all(number(d[k]) for k in ("physical_entries", "up", "ethernet_up"))
        and d["physical_entries"] >= d["up"] > d["ethernet_up"]
        and type(d["keywords"]) is dict
        and set(d["keywords"]) == set(KEYS)
        and all(d["keywords"][k] in (None, "0", "1") for k in KEYS),
        "reviewed interface",
    )


def identity() -> dict:
    proc = subprocess.run(
        ["pwsh.exe", "-NoProfile", "-NonInteractive", "-File", str(IDENTITY)],
        timeout=30,
        stdin=subprocess.DEVNULL,
        capture_output=True,
    )
    require(proc.returncode == 0 and not proc.stderr, "adapter snapshot")
    d = json.loads(proc.stdout)
    check_identity(d)
    return d


def match(snap: dict, r: dict, mode: str) -> None:
    require(
        r["schema"] == "ndis-query/v1"
        and r["operation"] == mode
        and number(r["interface_index"])
        and r["interface_index"] == snap["index"]
        and r["interface_luid"] == snap["luid"]
        and r["interface_guid"] == snap["guid"],
        "query identity",
    )


def collect(folder: Path, work: Path, exe: Path, first: dict) -> list[dict]:
    obs = []
    for mode in OPS:
        require(sha(exe.read_bytes()) == IMAGE, "probe changed")
        p = subprocess.run(
            [str(exe), str(first["index"]), mode],
            cwd=work,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=15,
        )
        write_once(folder / (mode + ".json"), p.stdout)
        require(p.returncode == 0 and not p.stderr, "probe setup")
        row = json.loads(p.stdout)
        match(first, row, mode)
        obs.append(row)
    return obs


def capture(folder: Path) -> bytes:
    """Exactly two public API calls. No cross-timestamp command or provider registration."""
    base.fresh(folder)
    src = pins()
    cc = compiler()
    require(cc is not None and sha(cc.read_bytes()) == base.p.BUILDS[0][1], "compiler")
    folder.mkdir(exist_ok=False)
    ca.local(folder)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        work = ca.local(Path(temp))
        write_once(work / HELPER.name, HELPER.read_bytes())
        exe = work / "ndis_query_probe.exe"
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
        }
        subprocess.run(
            [
                str(cc),
                "/nologo",
                "/W4",
                "/WX",
                "/O2",
                "/Brepro",
                HELPER.name,
                "/link",
                "/Brepro",
                "/MACHINE:ARM64",
                "iphlpapi.lib",
                "advapi32.lib",
                "ole32.lib",
                "/OUT:" + exe.name,
            ],
            env=env,
            capture_output=True,
            cwd=work,
            timeout=90,
            check=True,
        )
        require(sha(exe.read_bytes()) == IMAGE and pins() == src, "query image")
        first = identity()
        write_once(
            folder / "reservation.json",
            encode(dict(sources=src, image=IMAGE, before=first)),
        )
        obs = collect(folder, work, exe, first)
        final = identity()
    raw = encode(
        dict(
            schema="wht/adapter-read-v1",
            before=first,
            after=final,
            sources=src,
            image=IMAGE,
            records=obs,
        )
    )
    write_once(folder / "adapter.json", raw)
    return raw


def api(rc: int, values: dict | None) -> dict:
    require(number(rc) and rc < 2**32, "return code")
    if rc:
        require(values is None, "error with output")
        return dict(
            error=rc, state="not_supported" if rc == 50 else "query_error", values=None
        )
    require(
        type(values) is dict
        and set(values)
        == {*LAYER, "hardware_clock_frequency_hz", "supports_cross_timestamp"},
        "capability fields",
    )
    assert values is not None
    decimal(values["hardware_clock_frequency_hz"])

    def bit(v: object) -> bool:
        return type(v) is int and v in (0, 1)

    require(bit(values["supports_cross_timestamp"]), "cross flag")
    for idx, layer in enumerate(LAYER):
        require(
            type(values[layer]) is dict
            and set(values[layer]) == set(GENERAL + (() if idx else PTP))
            and all(bit(v) for v in values[layer].values()),
            "packet flags",
        )
    return dict(error=0, state="returned", values=values)


def matrix(supported: dict, active: dict) -> dict:
    s, a = supported["values"], active["values"]
    if a is not None:
        require(
            not (any(a[LAYER[0]].values()) and any(a[LAYER[1]].values())),
            "mixed active modes",
        )
    if s is not None and a is not None:
        require(
            all(x <= s[k][flag] for k in LAYER for flag, x in a[k].items())
            and a["supports_cross_timestamp"] <= s["supports_cross_timestamp"],
            "active outside supported",
        )
        if a["supports_cross_timestamp"] and all(
            decimal(x["hardware_clock_frequency_hz"]) for x in (a, s)
        ):
            require(
                decimal(a["hardware_clock_frequency_hz"]) > 0
                and a["hardware_clock_frequency_hz"]
                == s["hardware_clock_frequency_hz"],
                "frequency mismatch",
            )
    rows = []
    for idx, layer in enumerate(LAYER):
        for flag in GENERAL + (() if idx else PTP):
            rows.append(
                dict(
                    layer=layer.partition("_")[0],
                    flag=flag,
                    supported=s[layer][flag] if s else None,
                    active=a[layer][flag] if a else None,
                )
            )
    consistency = "unobserved"
    if a is not None and s is not None:
        consistency = "subset"
    elif a is not None:
        consistency = "uncorroborated"
        if supported["error"] == 50 and (
            a["supports_cross_timestamp"] or any(x["active"] for x in rows)
        ):
            consistency = "conflicting"
    return dict(
        flags=rows,
        supported=supported,
        active=active,
        consistency=consistency,
        common_cross_scale=bool(
            a
            and s
            and a["supports_cross_timestamp"]
            and decimal(a["hardware_clock_frequency_hz"])
            and decimal(s["hardware_clock_frequency_hz"])
        ),
        provenance=None,
        qualified=False,
    )


def replay(raw: bytes, digest: str) -> dict:
    require(0 < len(raw) < 512000 and sha(raw) == digest, "adapter digest")
    doc = json.loads(raw)
    require(
        encode(doc) == raw
        and set(doc) == set("schema before after sources image records".split())
        and doc["schema"] == "wht/adapter-read-v1"
        and doc["sources"] == pins()
        and doc["image"] == IMAGE
        and encode(doc["before"]) == encode(doc["after"])
        and type(doc["records"]) is list
        and len(doc["records"]) == 2,
        "snapshot or identity drift",
    )
    snap = doc["before"]
    check_identity(snap)
    results = []
    previous = 0
    seen: set[str] = set()
    for i, (k, r) in enumerate(zip(OPS, doc["records"], strict=True)):
        require(
            type(r) is dict
            and set(r)
            == set(
                "schema operation interface_index interface_guid activity_id interface_luid oid pid tid qpc_frequency_hz qpc_before qpc_after return_code values markers_requested marker_begin_status marker_end_status activity_restore_status unregister_status kernel_activity_binding_established".split()
            ),
            "observation schema",
        )
        activity = r["activity_id"]
        require(
            type(activity) is str
            and activity not in seen
            and str(uuid.UUID(activity)) == activity
            and uuid.UUID(activity).int != 0
            and all(number(r[n]) and 0 < r[n] < 2**32 for n in ("pid", "tid"))
            and r["kernel_activity_binding_established"] is False,
            "call attribution",
        )
        seen.add(activity)
        begin = decimal(r["qpc_before"])
        end = decimal(r["qpc_after"])
        match(snap, r, k)
        require(
            r["oid"] == f"0x{0x00a00001 + i:08x}"
            and decimal(r["qpc_frequency_hz"]) == 10000000
            and previous <= begin <= end < 2**63
            and r["markers_requested"] is False
            and all(
                type(r[j]) is int and r[j] == 0
                for j in (
                    "marker_begin_status",
                    "marker_end_status",
                    "activity_restore_status",
                    "unregister_status",
                )
            ),
            "probe record",
        )
        results.append(dict(**api(r["return_code"], r["values"]), ticks=end - begin))
        previous = end
    return dict(
        schema="wht/adapter19-v1",
        snapshot={k: v for k, v in snap.items() if k not in ("index", "guid", "luid")},
        matrix=matrix(*results),
        sources=pins(),
        sha256=digest,
        origin_authenticated=False,
        qualified=False,
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    op = cli.add_mutually_exclusive_group(required=True)
    op.add_argument("--query", type=Path)
    op.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        require((a.replay is None) == (a.digest is None), "digest only for replay")
        if a.query is not None:
            require(
                base.fresh(a.query).resolve() != base.fresh(target).resolve(),
                "collision",
            )
            data = capture(a.query)
            digest = sha(data)
        else:
            require(ca.digest(a.replay, 512000) == a.digest, "saved adapter")
            data = a.replay.read_bytes()
            digest = a.digest
        write_once(ca.output_path(target), encode(replay(data, digest)))
        return 3
    except (*ERRORS, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Inventory refused (%s). Preserve any original files.", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
