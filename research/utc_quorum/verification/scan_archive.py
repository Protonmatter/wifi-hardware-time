"""B14.9A. Three saved scan controls and eight separate saved comparison ETLs."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import inspect
import json
import logging
import os
import re
from pathlib import Path
import subprocess
import tempfile

from clock_observer import source_discrimination as sd
from clock_observer.capture import sha, encode, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca

SOURCE = Path(__file__).with_name("scan_context.cpp")
PLAN = SOURCE.parents[1] / "docs" / "EXPERIMENT-B14.9A.md"
ROSTER = "acbd0a43182a6decf2595faa4903679e3184acee5aa42fd78e274c5555ed01a7"
CONTROLS = {"88f3b473": "A", "73f4c488": "B", "491568e4": "C"}


@contextmanager
def build() -> Iterator[Path]:
    compiler = ca.compiler()
    if not compiler or (os.name == "nt" and Path(compiler).name.lower() != "cl.exe"):
        raise OSError("C++17 compiler required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in {"CL", "_CL_", "LINK", "_LINK_"}
    }
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        exe = root / ("ctx.exe" if os.name == "nt" else "ctx")
        source = SOURCE.read_bytes()
        (root / SOURCE.name).write_bytes(source)
        flags = (
            [
                "/nologo",
                "/std:c++17",
                "/W4",
                "/WX",
                "/O2",
                "/EHsc",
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
        job = subprocess.run(
            [compiler, *flags], cwd=root, env=env, timeout=90, capture_output=True
        )
        require(
            job.returncode == 0 and SOURCE.read_bytes() == source, "compiler or source"
        )
        test = subprocess.run(
            [exe, "--self-test"], cwd=root, timeout=10, capture_output=True
        )
        if test.returncode or test.stderr or test.stdout:
            raise ArithmeticError("scan parser control")
        yield exe


def roster(
    compare: list[Path], other: list[Path]
) -> list[tuple[str, Path, str, dict[str, str]]]:
    require(len(compare) == 3 and len(other) == 8, "three and eight folders")
    files = []
    for label, roots in (("scan", compare), ("other", other)):
        for folder in roots:
            f = ca.local(folder)
            require(f.is_dir(), "missing folder")
            names = ["raw-timing.jsonl", "live-observer.jsonl"]
            if label == "scan":
                names += [
                    "scan-request.json",
                    "result.json",
                    "observer-cleanup.json",
                    "scan-context-final.json",
                ]
                try:
                    (f / "scan-client-notifications.json").lstat()
                except FileNotFoundError:
                    pass
                else:
                    names.append("scan-client-notifications.json")
            else:
                names += ["beacons.jsonl", "requests.jsonl"]
            pins = {name: ca.digest(f / name, 16 << 20) for name in names}
            files.append((label, f, ca.digest(f / "tsf.etl", 2**31), pins))
    rows = sorted((k, h, p) for k, _, h, p in files)
    require(
        len({h for _, h, _ in rows}) == 11 and sha(encode(rows).rstrip()) == ROSTER,
        "changed archive roster",
    )
    return sorted(files, key=lambda x: x[2])


def unpack(data: bytes, raw: list[dict]) -> tuple[list[int], list[int], dict]:
    require(0 < len(data) <= 8 << 20 and data.endswith(b"\n"), "invalid worker stream")
    lines = data.splitlines()
    end = lines.pop().split()
    require(
        len(end) == 10
        and end[0] == b"end"
        and all(v.isdigit() and len(v) <= 20 for v in end[1:])
        and len(lines) <= 100000,
        "missing footer",
    )
    n, wlan, selected, clock, hz, lost, buffers, low, high = map(int, end[1:])
    require(0 < low < high < 2**63 and selected <= wlan, "WlanLogger range")
    header, summary = raw[0], raw[-1]
    require(
        header["kind"] == "header"
        and summary["kind"] == "summary"
        and n == summary["events"] == wlan + summary["other_events"]
        and 0 < wlan == summary["wlan_events"] <= n <= 60000000
        and selected == len(lines)
        and clock == header["clock_type"] == 1
        and hz == header["perf_frequency_hz"] == 10_000_000
        and lost == header["events_lost"] >= 0
        and buffers
        == header["buffers_lost"]
        == summary["process_status"]
        == summary["close_status"]
        == 0
        and summary["matches"] == len(raw) - 2,
        "callback coverage",
    )
    marks = []
    starts = []
    callbacks = []
    near = [0, 0]
    previous = -1
    for row in lines:
        require(
            bool(re.fullmatch(rb"\d{1,2} \d{1,19} \d{1,5} \d{1,3}", row)),
            "numeric mark",
        )
        k, t, event, version = map(int, row.split())
        require(
            1 <= k <= 6
            and 0 <= event < 65536
            and 0 <= version < 256
            and sd.number(t)
            and t > previous
            and low <= t <= high
            and (k >= 5 or version == 0 and event == (19 if k == 4 else 1)),
            "unknown mark",
        )
        previous = t
        if k <= 2:
            require(event == 1, "timing event")
            marks.append(("command" if k == 1 else "report", t))
        elif k == 3:
            starts.append(t)
        elif k == 4:
            callbacks.append(t)
        else:
            near[k - 5] += 1
    require(
        marks
        == [
            (v["kind"], v["raw_timestamp"])
            for v in raw
            if v["kind"] in ("command", "report")
        ],
        "timing stream differs",
    )
    sd.ordered(starts)
    return (
        starts,
        callbacks,
        dict(
            events=n,
            loss=lost,
            starts=len(starts),
            callbacks=len(callbacks),
            near_starts=near[0],
            near_callbacks=near[1],
            span=(low, high),
        ),
    )


def study(folder: Path, key: str, pins: dict[str, str], data: bytes, kind: str) -> dict:
    from clock_observer import capture_records as cr

    def read(name: str) -> bytes:
        p = ca.local(folder / name)
        require(p.stat().st_size <= 16 << 20, "sidecar size")
        content = p.read_bytes()
        require(sha(content) == pins[name], "sidecar changed")
        return content

    def rows(name: str) -> list[dict]:
        return [json.loads(v) for v in read(name + ".jsonl").splitlines()]

    raw, live = rows("raw-timing"), rows("live-observer")
    starts, callbacks, status = unpack(data, raw)
    commands, groups = cr.parse(raw[1:-1], [v for v in live if v["kind"] in cr.FIELDS])
    marks = [v.at for v in commands]
    points = {v.at: sd.Point(v.at, v.tsf, v.soc) for v in groups}
    logs = list(points)
    nominal = (live[0]["qpc"], live[-1]["qpc"])
    low, high = status.pop("span")
    coverage = (max(low, nominal[0]), min(high, nominal[1]))
    joint = (coverage[0], min(coverage[1], sd.last_health(live)))
    require(
        all(
            coverage[0] <= q <= coverage[1]
            for q in [*starts, *logs, *marks, *callbacks]
        ),
        "outside observer",
    )
    views = {
        "all": logs,
        **{str(k): sd.candidates(logs, marks, k) for k in (2, 20, 100)},
    }
    windows = {
        k: sd.template(starts, v, coverage, lookback=0 if k == "all" else int(k))[0]
        for k, v in views.items()
    }
    candidates = views["20"]
    shifts = {
        str(step): sd.template(starts, candidates, coverage, step, lookback=20)[0]
        for step in sd.SHIFT
    }
    _, matched = sd.template(starts, candidates, coverage, lookback=20)
    first = [a for _, a, _ in matched]
    second = [b for _, _, b in matched]
    command_near = sorted(set(logs) - set(candidates))
    details = []
    for t, a, b in matched:
        details.append(
            dict(first_ticks=a - t, second_ticks=b - t, **sd.pair(points[a], points[b]))
        )
    extra = {}
    if kind == "scan":
        api = json.loads(read("scan-request.json"))
        result = json.loads(read("result.json"))
        cleanup = json.loads(read("observer-cleanup.json"))
        old = json.loads(read("scan-context-final.json"))
        counts = old["whole_trace_scan_summary"]
        require(
            not commands
            and len(starts) == 1
            and len(logs) == 2
            and api["api"] == "WlanScan"
            and api["status"]
            == api["private_requests"]
            == result["private_requests"]
            == 0
            and api["qpc_frequency_hz"] == 10_000_000
            and api["quiet_started_qpc"] < api["qpc_before"] <= api["qpc_after"]
            and result["success"] is False
            and result["scan_calls"] == 1
            and cleanup["observer_clean_stop"] is cleanup["evidence_drained"] is True
            and old["etl_sha256"].lower() == key
            and len(counts["scan_start_commands"]) == 1
            and len(counts["scan_callbacks"]) == len(callbacks),
            "scan control changed",
        )
        own = []
        if "scan-client-notifications.json" in pins:
            notices = json.loads(read("scan-client-notifications.json"))
            own = [
                v["qpc"] - api["qpc_before"]
                for v in notices["records"]
                if v["source"] == 8 and v["code"] == 7
            ]
        extra = dict(
            control=CONTROLS[key[:8]],
            accepted=False,
            api_to_start_ticks=starts[0] - api["qpc_before"],
            api_to_report_ticks=[q - api["qpc_before"] for q in logs],
            own_completion_ticks=own,
        )
        cache = []
    else:
        requests = rows("requests")
        require(
            len(requests) == len(marks)
            and all(
                x["sequence"] == j
                and x["firmware_action"] == 4
                and x["success"] is True
                and x["qpc_frequency_hz"] == 10_000_000
                and x["qpc_request_before"] <= q <= x["qpc_request_completed"]
                for j, (x, q) in enumerate(zip(requests, marks, strict=True), 1)
            ),
            "request mapping",
        )
        extra = dict(
            request_overlaps=sum(
                any(
                    x["qpc_request_before"] <= t <= x["qpc_request_completed"]
                    for x in requests
                )
                for t in candidates
            )
        )
        cache = rows("beacons")
    return dict(
        kind=kind,
        trace=key,
        **status,
        **extra,
        commands=len(marks),
        reports=len(logs),
        sensitivity=windows,
        shifts=shifts,
        nominal=sd.template(starts, candidates, nominal, lookback=20)[0],
        joint=sd.template(starts, candidates, joint, lookback=20)[0],
        joint_tail_ticks=joint[1] - starts[-1] if starts else None,
        control_kind="command_near",
        pairs=details,
        callback_delay_to_first_ticks=[
            min((c - a for c in callbacks if 0 <= c - a <= 100 * sd.MS), default=None)
            for a in first
        ],
        coverage=sd.cache_context(live, cache, candidates, status["loss"]),
        observer_close=live[-1]["close_status"],
        intact=status["loss"] == 0 and live[-1]["failed"] is False,
        notification=sd.notifications(
            live, first, second, command_near, loss=status["loss"]
        ),
        tail_after_last_start_ticks=coverage[1] - starts[-1] if starts else None,
    )


def audit(compare: list[Path], other: list[Path]) -> dict:
    from clock_observer import capture_records

    sd.check_constants()
    sources = [
        PLAN,
        SOURCE,
        Path(__file__),
        Path(inspect.getfile(sd)),
        Path(inspect.getfile(ca)),
        Path(inspect.getfile(sd.number)),
        Path(inspect.getfile(capture_records)),
        Path(inspect.getfile(require)),
    ]
    pins = {p.name: sha(p.read_bytes()) for p in sources}
    inputs = roster(compare, other)
    results = []
    with build() as worker:
        image = sha(worker.read_bytes())
        for kind, folder, key, files in inputs:
            require(sha(worker.read_bytes()) == image, "worker changed")
            job = subprocess.run(
                [worker, ca.local(folder / "tsf.etl")],
                cwd=worker.parent,
                capture_output=True,
                timeout=240,
            )
            require(not job.returncode and not job.stderr, "native scan audit failed")
            results.append(study(folder, key, files, job.stdout, kind))
    require(
        inputs == roster(compare, other)
        and pins == {p.name: sha(p.read_bytes()) for p in sources},
        "input changed",
    )
    return dict(
        schema="wht/scan-context-v1",
        sources=pins,
        roster=ROSTER,
        files=results,
        qualified=False,
        acquisition_authorized=False,
        physical_trigger_established=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--controls", nargs=3, type=Path, required=True)
    parser.add_argument("--other", nargs=8, type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        result = audit(args.controls, args.other)
        write_once(ca.output_path(args.output), encode(result))
        return 3
    except ArithmeticError:
        logging.error("Scan-context native control failed.")
        return 1
    except (*ERRORS, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Saved scan study refused (%s). Check Windows toolchain, roster and fresh destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
