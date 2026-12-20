"""B14.3 offline station clock study. Requires no radio or Windows APIs."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
import logging
from pathlib import Path
import subprocess

from clock_observer import soc_clock as sc, soc_predict, soc_replay, station
from clock_observer.application import number, require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from verification.stability_study import STATION

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.3.md"
# Median, p99 and maximum in ns, rounded to nearest in the October publication.
BASELINE = {
    146: (301663, 455667, 458616),
    289: (154490, 573644, 773644),
    297: (153283, 328451, 338086),
    3589: (158371, 313612, 429984),
    3585: (164172, 365790, 485208),
}


def extract(track: station.Station, raw: bytes) -> tuple[list[sc.Tag], int]:
    """Bind the raw counters to the exact groups already screened upstream."""
    require(
        track.hz == sc.HZ and sha(raw) == track.digests["raw-timing.jsonl"],
        "raw identity",
    )
    timing = [
        r
        for r in map(json.loads, raw.splitlines())
        if r["kind"] in ("command", "report", "soc_timer", "delay")
    ]
    require(all(number(v["raw_timestamp"]) for v in timing), "record timestamp")
    timing.sort(key=lambda v: v["raw_timestamp"])
    rows = []
    zero = 0
    index = 0
    for s in track.samples:
        while index < len(timing) and timing[index]["raw_timestamp"] < s.lower_qpc:
            index += 1
        group = timing[index : index + 4]
        require(
            [v["kind"] for v in group] == ["command", "report", "soc_timer", "delay"],
            "group order",
        )
        cmd, report, soc, delay = group
        tick = soc["soc_timer_raw"]
        require(
            cmd["action"] == 4
            and report["raw_timestamp"] == s.upper_qpc
            and report["tsf_raw"] == s.tsf_us
            and number(tick)
            and number(soc["g_tsf_raw"])
            and cmd["vdev"] == report["vdev"] == delay["vdev"]
            and (s.tsf_us - tick) & 0xFFFFFFFF == delay["tsf_delay_raw"]
            and delay["raw_timestamp"] <= s.available_qpc,
            "counter group",
        )
        rows.append(
            sc.Tag(
                s.sequence,
                s.lower_qpc,
                s.upper_qpc,
                s.available_qpc,
                cmd["raw_timestamp"],
                s.tsf_us,
                tick,
            )
        )
        zero += int(soc["g_tsf_raw"] == 0)
        index += 4
    sc.validate(rows)
    return rows, zero


def controls() -> dict:
    # Known 4 Hz fixture. Its 40 us window differs from the user's recordings.
    rows = []
    for i in range(401):
        start = sc.HZ + i * 2_500_095
        soc = 1_000_000 + i * 250_000
        rows.append(
            sc.Tag(i + 1, start, start + 400, start + 501, start + 10, soc, soc)
        )
    narrow = sc.prefix(rows)
    tested = [soc_replay.grid_report(rows, narrow, phase) for phase in (0, sc.HZ // 2)]
    broken = list(rows[:10])
    broken[5] = replace(broken[5], soc=broken[5].soc + 1500)
    contradiction = False
    try:
        sc.fit(broken)
    except sc.Incompatible:
        contradiction = True
    wide = [replace(r, hi=r.lo + 3000, ready=r.lo + 4000) for r in rows]
    ambiguity = sc.ambiguity(wide, True)
    if not (
        contradiction
        and all(t["meets_thresholds"] for t in tested)
        and ambiguity["above_100"]
        and all(a <= r.lo + 200 <= b for r, (a, b) in zip(rows, narrow, strict=True))
    ):
        raise ArithmeticError("clock controls disagree")
    return dict(
        narrow_pass=True, contradiction_rejected=True, grids=tested, wide=ambiguity
    )


def historical(repo: Path, folders: list[Path]) -> dict:
    require(
        len(folders) == len({p.resolve(strict=True) for p in folders}) == len(STATION),
        "need the five original station sessions",
    )
    results = []
    seen: set[str] = set()
    with station.upstream(repo) as api:
        for folder in folders:
            # Reject oversized or unrecognized input before invoking the pinned reader.
            files = [folder / name for name in (*station.REQUIRED, "workload.json")]
            require(
                all(not p.exists() or p.stat().st_size <= 12_000_000 for p in files),
                "oversized session",
            )
            expected = sha(encode(station._hashes(folder)))
            require(expected in STATION and expected not in seen, "station identity")
            track = station.load_station(folder, api)
            key = sha(encode(track.digests))
            require(key == expected, "session changed during screening")
            seen.add(key)
            rows, zero = extract(track, _bytes(folder / "raw-timing.jsonl", 12_000_000))
            n = track.audit["requests"]
            report = soc_replay.evaluate(rows)
            raw = report["grids"]["original"]["aligned"]
            checks = (raw["median_ns"], raw["p99_ns"], raw["max_ns"])
            if raw["planned"] != raw["settled"] or any(
                a - b not in (0, 1) for a, b in zip(checks, BASELINE[n], strict=True)
            ):
                raise ArithmeticError("original settlement differs")
            results.append(
                dict(
                    evidence=key,
                    condition=STATION[key],
                    requests=n,
                    accepted=len(rows),
                    rejected=track.audit["rejected"],
                    screen=track.audit["screen"],
                    global_zero=zero,
                    predictions=soc_predict.compare(rows),
                    **report,
                )
            )
    results.sort(key=lambda r: r["requests"])
    hours = [r for r in results if r["requests"] > 3000]
    require(
        len(hours) == 2 and {h["condition"] for h in hours} == {"idle", "load"},
        "hour cohort",
    )
    # Outward rate rounding can only make disjointness harder to demonstrate.
    disjoint = max(h["soc_rate"]["low_ppt"] for h in hours) > min(
        h["soc_rate"]["high_ppt"] for h in hours
    )
    return dict(
        sessions=results,
        station_pin=station.PIN,
        disjoint_hour_rates=disjoint,
        numeric_pass=all(h["width_pass"] for h in hours),
        ambiguity_witness=any(h["ambiguity"]["submission"]["above_100"] for h in hours),
    )


def report(repo: Path | None, folders: list[Path] | None) -> dict:
    require((repo is None) == (folders is None), "incomplete historical arguments")
    sources = [
        Path(p)
        for p in (
            __file__,
            sc.__file__,
            soc_predict.__file__,
            soc_replay.__file__,
            station.__file__,
        )
    ]
    return dict(
        schema="wht/soc-study-v1",
        kind="synthetic" if repo is None else "historical",
        plan_sha256=sha(PLAN.read_bytes()),
        sources={p.name: sha(p.read_bytes()) for p in sources},
        controls=controls(),
        historical=historical(repo, folders) if repo and folders is not None else None,
        rate_ppm=200,
        jump_us=25,
        physical_bound_proven=False,
        co_capture_verified=False,
        change_clock=False,
        utc_error_ns=None,
        campaign_pass=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            args.simulate == (args.wht is None and args.station is None),
            "choose exactly one study",
        )
        result = report(args.wht, args.station)
        write_once(args.output, encode(result))
        data = result["historical"]
        return (
            0
            if data is None or data["numeric_pass"] and not data["ambiguity_witness"]
            else 3
        )
    except ArithmeticError:
        logging.error("B14.3 control or baseline disagreement")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "B14.3 refused (%s). Check clock consistency, complete original inputs, offline Git objects and unused destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
