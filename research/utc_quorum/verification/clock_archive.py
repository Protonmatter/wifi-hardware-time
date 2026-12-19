"""B14.8A. Validate local build metadata and audit *saved* ETLs on Windows."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import inspect
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from clock_observer.clock_closure import number
from clock_observer.station_handoff import require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from verification.native_handoff import compiler

SOURCE = Path(__file__).with_name("clock_trace_audit.cpp")
PLAN = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.8A.md"
CATALOG = "44f472870771bb5022764e62e29c1f5625d53b47b0e0a79cd86849b5a446bbaa"
DRIVER = "ca884ce1a22113194f3c467f36abc39afb0c137e5a7a8e2697420438b21e4115"
TIMING = "ade7bae1edde5d0d76322605fa15704808c7e5f03bb76ab69c4d2c7583388069"
OTHER = "dee3cd7098c75c47554beb7534d875f35fe36aac00a9a0595344b0528647069a"
WLAN = "bb6f5b93-635c-47be-816f-e895e77064a8"
ROLES = {
    68: "allocate",
    69: "reallocate",
    70: "free",
    20767: "calculated TSF2 and offset",
    20768: "calculated TSF1 and offset",
    20769: "calculated PMM and TQM",
    20770: "current TSF2 and offset",
    20771: "current TSF1 and offset",
    20772: "scheduler, PMM and TQM",
    20773: "QTimer time and ticks",
    20774: "MAC1 TSF2 scratch",
    20775: "MAC1 TSF1 scratch",
    20776: "MAC0 TSF2 scratch",
    20777: "MAC0 TSF1 scratch",
    22349: "virtual interface up",
    22439: "last beacon",
    25041: "automatic report",
    25948: "interface state",
    25949: "action",
    25950: "report and source selectors",
}
MARKERS = frozenset(
    """
    curr_qtime qtimer_ticks hwsch_global_usec pmm_global tqm_time curr_tsf1_time
    curr_tsf2_time tsf_1_offset tsf_2_offset calc_tsf wlan_vdev_tsf_report
    wlan_vdev_tsf_tstamp_action wlan_pdev_tsf_auto_report update_tsf_offsets
    tsf_alloc tsf_realloc tsf_free fwlog soc_timer: tsf_delay= tsf_id qtimer_low
    tqm_low tsf_fr:
    qtimer tsf1 tsf2 pmm_ hwsch_ tsf_offset tqm_ tsf_sync
""".split()
)


def local(p: Path) -> Path:
    # Reject remote names before resolving or reading. Use only pre-reviewed local roots.
    p = p.absolute()
    require(
        os.name == "nt"
        and re.fullmatch("[a-zA-Z]:", p.drive) is not None
        and ":" not in str(p)[2:]
        and ".." not in p.parts,
        "local drive required",
    )
    import ctypes

    require(ctypes.windll.kernel32.GetDriveTypeW(p.anchor) == 3, "fixed drive required")
    for part in (*reversed(p.parents), p):
        require(not part.lstat().st_file_attributes & 1024, "reparse point")
    return p


def output_path(p: Path) -> Path:
    """Require a fresh plain filename on an existing local Windows directory."""
    require(
        p.name not in ("", "..")
        and ":" not in p.name
        and not p.name.endswith((".", " "))
        and not str(p).startswith(("//", "\\\\")),
        "plain output path required",
    )
    if os.name == "nt":
        require(
            not os.path.isreserved(p.name)
            if hasattr(os.path, "isreserved")
            else not p.is_reserved(),
            "reserved output name",
        )
        local(p.parent)
    try:
        p.lstat()
    except FileNotFoundError:
        return p
    raise ValueError("output already exists")


def digest(p: Path, limit: int) -> str:
    p = local(p)
    require(p.is_file() and 0 < p.stat().st_size <= limit, "file size")
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def definitions(data: bytes) -> list[dict]:
    lines = data.splitlines()
    require(bool(lines) and lines[0] == b"VERSION:268535144", "catalog version")
    records: dict[int, dict] = {}
    for i, row in enumerate(lines, 1):
        raw = row.partition(b",")[0]
        if not raw.isdigit() or int(raw) not in ROLES:
            continue
        key = int(raw)
        match = re.fullmatch(rb"[0-9]+,([iI]*),\[ ([a-z_0-9.]+) : ([0-9]+) \] .+", row)
        require(key not in records and match is not None, "invalid catalog row")
        if match is None:
            raise ValueError("catalog row")
        sig, unit, line = match.groups()
        records[key] = dict(
            id=key,
            role=ROLES[key],
            signature=sig.decode(),
            unit=unit.decode(),
            line=int(line),
            ordinal=i,
            row_sha256=sha(row),
        )
    require(records.keys() == ROLES.keys(), "incomplete catalog")
    return [records[k] for k in sorted(records)]


def catalog(driver: Path, copy: Path) -> dict:
    driver, copy = map(local, (driver, copy))
    paired = local(driver.with_name("Data20.msc"))
    require(
        driver.name.lower() == "qcwlanhmt8380.sys"
        and digest(driver, 64 << 20) == DRIVER
        and not paired.samefile(copy)
        and digest(paired, 1510137) == digest(copy, 1510137) == CATALOG,
        "build mismatch",
    )
    data = paired.read_bytes()
    require(
        len(data) == 1510137 and sha(data) == CATALOG and data == copy.read_bytes(),
        "catalog changed",
    )
    return dict(
        catalog_sha256=CATALOG,
        driver_sha256=DRIVER,
        version=268535144,
        definitions=definitions(data),
        runtime_match_established=False,
    )


@dataclass(frozen=True)
class Trace:
    role: str
    path: Path
    key: str
    size: int
    side: str


def same_bytes(a: Path, b: Path) -> bool:
    """Require distinct files with identical content before counting once."""
    if a.samefile(b):
        return False
    with a.open("rb") as left, b.open("rb") as right:
        while True:
            block = left.read(1 << 20)
            if block != right.read(1 << 20):
                return False
            if not block:
                return True


def inventory(roots: list[Path]) -> list[Trace]:
    require(
        len(roots) == 3 and len(set(map(local, roots))) == 3, "three roots required"
    )
    result = []
    for role, root in zip(("primary", "mirror", "bound"), roots, strict=True):
        # Some non-ETL fixture directories exceed MAX_PATH. Do not silently
        # skip their contents or permit an input to supply a device path.
        prefix = "\\\\?\\"
        for base, dirs, files in os.walk(prefix + str(local(root)), onerror=fail_walk):
            for name in dirs:
                require(
                    not (Path(base) / name).lstat().st_file_attributes & 1024,
                    "directory reparse point",
                )
            for name in files:
                if not name.lower().endswith(".etl"):
                    continue
                p = Path(base.removeprefix(prefix)) / name
                key = digest(p, 2**31)
                side = p.with_name("raw-timing.jsonl")
                pin = "-"
                if name == "tsf.etl":
                    try:
                        side.lstat()
                    except FileNotFoundError:
                        pass
                    else:
                        pin = digest(side, 2 << 20)
                result.append(Trace(role, p, key, p.stat().st_size, pin))
                require(len(result) <= 96, "additional ETLs")
    timing = sorted(
        [x.role, x.key, x.size, x.side] for x in result if x.path.name == "tsf.etl"
    )
    other = sorted(
        [x.role, x.path.stem, x.key, x.size] for x in result if x.path.name != "tsf.etl"
    )
    require(
        sha(encode(timing).rstrip()) == TIMING and sha(encode(other).rstrip()) == OTHER,
        "archive roster changed",
    )
    return sorted(result, key=lambda x: (x.key, x.role, str(x.path)))


def fail_walk(exc: OSError) -> None:
    raise exc


@contextmanager
def build() -> Iterator[Path]:
    cc = compiler()
    require(
        cc is not None and (os.name != "nt" or Path(cc).name.lower() == "cl.exe"),
        "compiler",
    )
    if not cc:
        raise OSError("compiler unavailable")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        code = SOURCE.read_bytes().replace(b"\r\n", b"\n")
        (work / SOURCE.name).write_bytes(code)
        exe = work / ("scan.exe" if os.name == "nt" else "scan")
        flags = (
            [
                "/nologo",
                "/utf-8",
                "/std:c++17",
                "/W4",
                "/WX",
                "/EHsc",
                "/O2",
                SOURCE.name,
                "/Fe" + exe.name,
                "advapi32.lib",
                "/link",
                "/Brepro",
            ]
            if os.name == "nt"
            else [
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O2",
                SOURCE.name,
                "-o",
                exe.name,
            ]
        )
        result = subprocess.run(
            [cc, *flags], cwd=d, env=env, capture_output=True, timeout=90
        )
        require(
            result.returncode == 0
            and code == SOURCE.read_bytes().replace(b"\r\n", b"\n"),
            "build",
        )
        test = subprocess.run(
            [exe, "--self-test"], cwd=d, capture_output=True, timeout=10
        )
        if test.returncode or test.stdout or test.stderr:
            raise ArithmeticError("native controls")
        yield exe


# Separate transcription of the four audit_trace_bytes.py text families.
PATTERNS = (
    rb"WMI_VDEV_TSF_TSTAMP_ACTION_CMDID: vdev_id=(\d+) tsf_action=(\d+)",
    rb"OL: receive WMI_VDEV_TSF_REPORT_EVENTID on (-?\d+), tsf: (\d+) (\d+)",
    rb"OL: g_tsf: (-?\d+) (-?\d+); soc_timer: (\d+) (\d+)",
    rb"OL: set vdev-(-?\d+) tsf_delay=(\d+)",
)
KINDS = ("command", "report", "soc_timer", "delay")
MASK = 2**32 - 1


def decode(k: int, at: int, data: bytes) -> dict | None:
    require(
        number(k)
        and k < 4
        and number(at)
        and at < 2**63
        and type(data) is bytes
        and 0 < len(data) <= 65535,
        "selected record",
    )
    m = re.fullmatch(PATTERNS[k] + rb"(?:\r?\n)?\x00", data)
    if m is None or any(len(x) > 11 for x in m.groups()):
        return None
    values = list(map(int, m.groups()))
    signed = (0, 1, 2, 1)[k]
    if any(
        not (-(2**31) <= v < 2**31 if i < signed else 0 <= v <= MASK)
        for i, v in enumerate(values)
    ):
        return None
    a, b, *rest = [v & MASK for v in values]
    row = dict(kind=KINDS[k], raw_timestamp=at)
    if k == 0:
        row.update(vdev=a, action=b)
    elif k == 1:
        row.update(vdev=a, tsf_low=b, tsf_high=rest[0], tsf_raw=b | rest[0] << 32)
    elif k == 2:
        row.update(g_tsf_raw=a | b << 32, soc_timer_raw=rest[0] | rest[1] << 32)
    else:
        row.update(vdev=a, tsf_delay_raw=b)
    return row


def summarize(obj: dict, side: bytes | None) -> dict:
    events = obj["events"]
    markers = obj["markers"]
    require(
        number(events)
        and 0 < events <= 60000000
        and obj["status"] == [0, 0]
        and set(markers) == MARKERS
        and all(number(v) and v <= events for v in markers.values())
        and len(obj["header"]) == 4
        and all(number(x) for x in obj["header"])
        and 0 < len(obj["buckets"]) <= 4096,
        "invalid event summary",
    )
    clock, hz, lost, buffers = obj["header"]
    header = dict(
        kind="header",
        clock_type=clock,
        perf_frequency_hz=hz,
        events_lost=lost,
        buffers_lost=buffers,
    )
    buckets = []
    counts: dict[tuple[str, int, int], int] = {}
    for raw, event, ver, n, size, lo, hi, empty, ext in obj["buckets"]:
        provider = str(uuid.UUID(bytes_le=bytes.fromhex(raw)))
        key = provider, event, ver
        require(
            key not in counts
            and all(number(x) for x in (event, ver, n, size, lo, hi, empty, ext))
            and event < 65536
            and ver < 256
            and n > 0
            and lo <= hi <= 65535
            and n * lo <= size <= n * hi
            and empty <= n
            and ext <= n,
            "invalid bucket",
        )
        counts[key] = n
        buckets.append(
            dict(
                provider=provider,
                id=event,
                version=ver,
                count=n,
                bytes=size,
                min_length=lo,
                max_length=hi,
                empty=empty,
                extended=ext,
            )
        )
    wlan = sum(n for (p, _, _), n in counts.items() if p == WLAN)
    selected = obj["selected"]
    require(
        sum(counts.values()) == events
        and len(selected) <= min(50000, counts.get((WLAN, 1, 0), 0)),
        "callback reconciliation",
    )
    kinds: Counter[str] = Counter()
    actions: Counter[int] = Counter()
    decoded = []
    extra = tail = tail_bytes = nonzero = missing = total = global_zero = 0
    for k, at, extended, h in selected:
        require(number(extended) and extended < 65536, "extended data")
        data = bytes.fromhex(h)
        total += len(data)
        require(total <= 8388608, "export limit")
        _, sep, end = data.partition(b"\x00")
        missing += int(not sep)
        tail += int(bool(end))
        tail_bytes += len(end)
        nonzero += int(any(end))
        extra += int(extended > 0)
        row = decode(k, at, data)
        if row is None or extended:
            continue
        kinds[row["kind"]] += 1
        if k == 0:
            actions[row["action"]] += 1
        if k == 2:
            global_zero += int(row["g_tsf_raw"] == 0)
        decoded.append(row)
    summary = dict(
        kind="summary",
        events=events,
        wlan_events=wlan,
        other_events=events - wlan,
        matches=len(decoded),
        process_status=0,
        close_status=0,
    )
    check = "absent"
    if side is not None:
        saved = [json.loads(line) for line in side.splitlines()]
        check = (
            "match"
            if (
                len(selected) == len(decoded)
                and encode(saved) == encode([header, *decoded, summary])
            )
            else "different"
        )
    return dict(
        header=header,
        summary=summary,
        sidecar=check,
        buckets=buckets,
        markers=markers,
        selected=len(selected),
        selected_bytes=total,
        selected_extended=extra,
        missing_nul=missing,
        tail=tail,
        tail_bytes=tail_bytes,
        nonzero_tail=nonzero,
        unsupported=events - len(decoded),
        unresolved_candidates=len(selected) - len(decoded),
        decoded=dict(kinds),
        actions={str(k): v for k, v in actions.items()},
        global_zero=global_zero,
    )


def analyze(trace: Trace, exe: Path) -> dict:
    local(trace.path)
    job = subprocess.run(
        [exe, trace.path], cwd=exe.parent, capture_output=True, timeout=240
    )
    require(
        not job.returncode and not job.stderr and 0 < len(job.stdout) <= 24 << 20,
        "offline decoder failed",
    )
    side = None
    if trace.side != "-":
        side = local(trace.path.with_name("raw-timing.jsonl")).read_bytes()
        require(sha(side) == trace.side, "changed sidecar")
    return summarize(json.loads(job.stdout), side)


def audit(driver: Path, copy: Path, roots: list[Path]) -> dict:
    sources = [
        PLAN,
        SOURCE,
        Path(__file__),
        Path(inspect.getfile(number)),
        Path(inspect.getfile(require)),
    ]
    pins = {p.name: sha(p.read_bytes()) for p in sources}
    meta = catalog(driver, copy)
    inputs = inventory(roots)
    files = []
    with build() as exe:
        image = sha(exe.read_bytes())
        for key in sorted({x.key for x in inputs}):
            same = [x for x in inputs if x.key == key]
            trace = same[0]
            require(
                len({(x.side, x.size) for x in same}) == 1
                and sha(exe.read_bytes()) == image,
                "different companion or worker",
            )
            for mirror in same[1:]:
                require(
                    same_bytes(local(trace.path), local(mirror.path)), "mirror differs"
                )
            data = analyze(trace, exe)
            files.append(
                dict(
                    sha256=key,
                    size=trace.size,
                    family=trace.path.stem,
                    copies=[x.role for x in same],
                    side_sha256=trace.side,
                    **data,
                )
            )
    require(
        len(files) == 53
        and inputs == inventory(roots)
        and meta == catalog(driver, copy)
        and pins == {p.name: sha(p.read_bytes()) for p in sources},
        "evidence changed",
    )
    return dict(
        schema="wht/saved-clock-audit-v1",
        sources=pins,
        build=meta,
        timing_sha256=TIMING,
        other_sha256=OTHER,
        files=files,
        qualified=False,
        acquisition_authorized=False,
        raw_firmware_event_established=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--driver", type=Path, required=True)
    parser.add_argument("--catalog-copy", type=Path, required=True)
    parser.add_argument(
        "--roots",
        type=Path,
        nargs=3,
        required=True,
        metavar=("PRIMARY", "MIRROR", "BOUND"),
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output_path(args.output)
        result = audit(args.driver, args.catalog_copy, args.roots)
        write_once(output_path(args.output), encode(result))
        return 3
    except ArithmeticError:
        logging.error("Native marker or selection self-test failed.")
        return 1
    except (*ERRORS, subprocess.SubprocessError) as exc:
        logging.error(
            "Saved trace audit refused (%s). Check local roots, build pins, compiler and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
