"""Read only pinned local files. Count labels, never infer physical ordering."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile

from clock_observer.capture import encode, sha, write_once
from clock_observer.clock_closure import number
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca

PLAN = Path(__file__).parents[1] / "docs" / "EXPERIMENT-B14.15A.md"
PLAN_SHA = "df3401bf6a3868aca1829df17a4c35717b3cfaf6099af1c59745c296aa273182"
BASE = "3ee3777c23f0fd0a89cb1e4d1dc1311157d0b7d38703c5bcaa03799994cc8dc7"
CPP = Path(__file__).with_name("producer_scan.cpp")
NAMES = tuple(
    """soc_timer: tsf_delay= qtimer qtime soc_timer soc_time q_timer qmaster
qslave mac_timer audio_sync time_sync timesync tsf_sync tsf_capture capture_tsf
tbtt_qtime global_timestamp rx_timestamp tx_timestamp hw_timestamp hardware_timestamp
cross_timestamp crosstimestamp mgmt_rx_reo tsf_id timestamp1 timestamp2 soc_before
soc_after qtime_before qtime_after""".split()
)
EXTRA = ("repeat_qtime", "repeat_soc_timer", "soc_with_qtime")


def pins() -> dict[str, str]:
    data = {
        p.name: sha(p.read_bytes())
        for p in (PLAN, CPP, Path(__file__), Path(ca.__file__))
    }
    require(data[PLAN.name] == PLAN_SHA, "protocol changed")
    return data


def tally(rows: Iterable[bytes]) -> dict[str, int]:
    counts = dict.fromkeys(NAMES + EXTRA, 0)
    for raw in rows:
        s = raw.lower()
        for name in NAMES:
            counts[name] += int(name.encode() in s)
        counts["repeat_qtime"] += int(s.count(b"qtime") > 1)
        counts["repeat_soc_timer"] += int(s.count(b"soc_timer") > 1)
        counts["soc_with_qtime"] += int(b"qtime" in s and b"soc_timer" in s)
    return counts


def validate(data: dict, old: dict) -> dict[str, int]:
    header = old["header"]
    expected = [
        header[k]
        for k in ("clock_type", "perf_frequency_hz", "events_lost", "buffers_lost")
    ]
    n = data["events"]
    hits = data["hits"]
    require(
        number(n)
        and n == sum(k["count"] for k in old["buckets"])
        and data["header"] == expected
        and all(number(x) for x in data["header"])
        and set(hits) == set(NAMES + EXTRA)
        and all(number(v) and v <= n for v in hits.values()),
        "counts or loss",
    )
    require(
        all(hits[k] == old["markers"][k] for k in set(NAMES) & ca.MARKERS)
        and hits["repeat_qtime"] <= hits["qtime"]
        and hits["repeat_soc_timer"] <= hits["soc_timer"]
        and hits["soc_with_qtime"] <= min(hits["soc_timer"], hits["qtime"]),
        "control mismatch",
    )
    require(
        number(data["context"]) and data["context"] <= hits["timesync"],
        "marker context",
    )
    return dict(hits)


@contextmanager
def build() -> Iterator[Path]:
    cc = ca.compiler()
    if not cc or (os.name == "nt" and Path(cc).name.lower() != "cl.exe"):
        raise OSError("C++17 compiler required")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        code = CPP.read_bytes()
        (Path(d) / CPP.name).write_bytes(code)
        exe = Path(d) / ("markers.exe" if os.name == "nt" else "markers")
        cmd = (
            [
                "/nologo",
                "/std:c++17",
                "/W4",
                "/WX",
                "/EHsc",
                "/O2",
                CPP.name,
                "/Fe" + exe.name,
                "advapi32.lib",
                "/link",
                "/Brepro",
            ]
            if os.name == "nt"
            else [
                "-std=c++17",
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                CPP.name,
                "-o",
                exe.name,
            ]
        )
        subprocess.run(
            [cc, *cmd], cwd=d, env=env, capture_output=True, check=True, timeout=90
        )
        test = subprocess.run(
            [exe, "--self-test"], cwd=d, capture_output=True, timeout=15
        )
        if test.returncode or test.stderr or json.loads(test.stdout) != list(NAMES):
            raise ArithmeticError("marker controls")
        yield exe


def audit(driver: Path, copy: Path, roots: list[Path], baseline: Path) -> dict:
    sources = pins()
    old = ca.local(baseline)
    require(ca.digest(old, 8 << 20) == BASE, "prior audit required")
    raw = old.read_bytes()
    require(sha(raw) == BASE, "audit changed")
    prior = json.loads(raw)
    meta = ca.catalog(driver, copy)
    require(
        meta == prior["build"]
        and sources["clock_archive.py"] == prior["sources"]["clock_archive.py"],
        "source/build",
    )
    rows = ca.local(copy).read_bytes()
    require(sha(rows) == ca.CATALOG, "catalog changed")
    catalog = tally(rows.splitlines())
    roster = ca.inventory(roots)
    files = prior["files"]
    require(
        len(files) == 53 and {f.key for f in roster} == {p["sha256"] for p in files},
        "inventory",
    )
    totals: Counter[str] = Counter()
    present: Counter[str] = Counter()
    delivered = lost = registry_context = 0
    with build() as exe:
        image = sha(exe.read_bytes())
        for item in files:
            same = [v for v in roster if v.key == item["sha256"]]
            require(
                [v.role for v in same] == item["copies"]
                and all(
                    v.size == item["size"] and v.side == item["side_sha256"]
                    for v in same
                )
                and all(ca.same_bytes(same[0].path, v.path) for v in same[1:]),
                "mirror or companion",
            )
            trace = ca.local(same[0].path)
            require(
                sha(exe.read_bytes()) == image
                and ca.digest(trace, 2**31) == item["sha256"],
                "worker or input changed",
            )
            run = subprocess.run(
                [exe, trace],
                cwd=exe.parent,
                capture_output=True,
                check=True,
                timeout=240,
            )
            require(not run.stderr and 0 < len(run.stdout) <= 8192, "file audit output")
            data = json.loads(run.stdout)
            hits = validate(data, item)
            if item["family"] == "registry":
                registry_context += data["context"]
            totals.update(hits)
            present.update({k: int(v > 0) for k, v in hits.items()})
            delivered += data["events"]
            lost += data["header"][2]
    require(
        roster == ca.inventory(roots)
        and ca.catalog(driver, copy) == meta
        and pins() == sources
        and ca.digest(old, 8 << 20) == BASE,
        "input drift",
    )
    return dict(
        schema="wht/producer-audit-v1",
        sources=sources,
        baseline=BASE,
        driver=ca.DRIVER,
        catalog=ca.CATALOG,
        rows=len(rows.splitlines()),
        catalog_hits=catalog,
        paths=len(roster),
        files=len(files),
        events=delivered,
        events_lost=lost,
        registry_non_wlan_id0_176_timesync=registry_context,
        hits=dict(totals),
        files_with_label=dict(present),
        triple_established=False,
        reference_established=False,
        qualified=False,
        acquisition_authorized=False,
        publication_authorized=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("audit", "driver", "catalog-copy", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--roots", type=Path, nargs=3, required=True)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        report = audit(args.driver, args.catalog_copy, args.roots, args.audit)
        write_once(ca.output_path(args.output), encode(report))
        return 3
    except ArithmeticError:
        logging.error("Native search controls disagreed.")
        return 1
    except (*ERRORS, subprocess.SubprocessError, RuntimeError) as e:
        logging.error(
            "Producer audit refused (%s). Check pins, roots, compiler and fresh output.",
            type(e).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
