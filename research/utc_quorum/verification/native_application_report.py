"""Strict offline B13.1 replay. Only the Python model and independent oracle execute."""

from __future__ import annotations

import argparse
from fractions import Fraction
import logging
from pathlib import Path
import re
import sys

from clock_observer import application as app, power
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_evidence import time_ns
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.native import _integer, _object, _require
from clock_observer.placement_evidence import _bytes
from clock_observer.provider_report import worker
from verification import (
    application_fixture as fixture,
    application_report as b12,
    application_trial as ref,
    native_application as native,
    native_application_trial as trial,
    power_watch,
)

LANES = ("native", "python")


def check_build(folder: Path, build: dict) -> None:
    hashes = {"binary_sha256", "compiler_sha256", "source_sha256"}
    _require(
        set(build) == hashes | {"compiler_version", "python", "architecture"}
        and all(re.fullmatch("[a-f0-9]{64}", build[k]) for k in hashes)
        and _integer(build["compiler_version"])
        and build["compiler_version"] > 0
        and re.fullmatch(r"cpython-3[0-9]{2}", build["python"]) is not None
        and build["architecture"] in ("win-arm64", "win-amd64", "win32")
        and build["source_sha256"] == native.digest(),
        "build metadata",
    )
    # Hash data only. Never import a library from a trial.
    binary = _bytes(folder / "native" / native.IMAGE, 16_000_000)
    _require(
        sha(binary) == build["binary_sha256"] and binary.startswith(b"MZ"),
        "native image digest",
    )
    pe = int.from_bytes(binary[60:64], "little")
    machine = {"win-arm64": 0xAA64, "win-amd64": 0x8664, "win32": 0x14C}[
        build["architecture"]
    ]
    _require(
        pe >= 64
        and binary[pe : pe + 4] == b"PE\0\0"
        and int.from_bytes(binary[pe + 4 : pe + 6], "little") == machine,
        "native architecture",
    )


def states(item: dict, start: int, frames: list[dict]) -> list[app.Snapshot]:
    engine = ref.warm(item, start)
    result = []
    for j, u in enumerate(frames):
        cut = start + j * ref.STEP
        fields = {"start", "published", "visible", "after"}
        _require(
            set(u) == fields | {"index", "generation", "expiry", "status"}
            and all(time_ns(u[k]) for k in fields)
            and cut
            <= u["start"]
            <= u["published"]
            <= u["visible"]
            <= u["after"]
            < cut + ref.STEP
            and _integer(u["index"])
            and u["index"] == j,
            "refresh time",
        )
        i = fixture.WARM + j
        s = engine.advance(engine.domain, i, cut, fixture.packets(i, cut))
        _require(
            _integer(u["generation"])
            and u["generation"] == s.generation
            and _integer(u["expiry"])
            and u["expiry"] == s.expiry
            and u["status"] == s.state == "tracking",
            "invalid refresh",
        )
        b12.confirm(
            s.rate == Fraction(1, 50000)
            and b12.fixture_oracle(cut, s.expiry - cut - 1)[3]
            and not b12.fixture_oracle(cut, s.expiry - cut)[3]
        )
        result.append(s)
    return result


def verify_reader(
    raw: dict,
    obs: dict,
    lane: str,
    j: int,
    frames: list[dict],
    models: list[app.Snapshot],
) -> dict:
    _require(raw["lane"] == lane, "reader order")
    d = {k: v for k, v in raw.items() if k not in ("lane", "offset", "pieces")}
    _require(
        set(d).isdisjoint({"event", "windows", "first"}),
        "reader redefined common event",
    )
    d.update(event=obs["event"], windows=obs["windows"], first=obs["first"])
    if d["check"] == "busy":
        a, b = (
            (d["begin"], d["returned"])
            if d["state"] == "busy"
            else (d["returned"], d["validated"])
        )
        _require(
            any(f["start"] <= b and f["after"] >= a for f in frames),
            "unwitnessed contention",
        )
    # A late publisher can leave the previous (expired) publication installed.
    if (
        j
        and d["event"] < frames[j]["visible"]
        and d["generation"] == models[j - 1].generation
    ):
        _require(
            d["begin"] <= frames[j]["visible"], "previous generation after replacement"
        )
        j -= 1
    state = models[j]
    later = frames[j + 1]["visible"] if j + 1 < len(frames) else None
    row = b12.check_call(d, frames[j], state, obs["first"], later)
    if d["utc"] is not None:
        v = app.project(state, d["event"])
        b12.confirm(
            encode([raw["offset"], raw["pieces"]]) == encode([v.offset, v.pieces])
        )
    else:
        _require(
            raw["offset"] is None and raw["pieces"] is None, "abstention with values"
        )
    return row


def period(
    path: Path, item: dict, r: dict, samples: list[power.Reading], labels: list[int]
) -> list[dict]:
    _require(
        set(r) == set(item) | {"start", "end", "worker", "calls", "updates"}
        and encode({k: r[k] for k in item}) == encode(item)
        and time_ns(r["start"])
        and time_ns(r["end"])
        and ref.CYCLES * ref.STEP <= r["end"] - r["start"] <= ref.LIMIT * app.NS,
        "period",
    )
    frames = b12.load_stream(path / "updates.jsonl", r["updates"], ref.CYCLES)
    calls = b12.load_stream(
        path / "calls.jsonl", r["calls"], ref.CYCLES * len(ref.PHASES)
    )
    models = states(item, r["start"], frames)
    results = []
    last: int = r["start"]
    for k, c in enumerate(calls):
        j, i = divmod(k, len(ref.PHASES))
        phase = ref.PHASES[i]
        _require(
            set(c) == {"cycle", "phase", "observation"}
            and _integer(c["cycle"])
            and c["cycle"] == j
            and _integer(c["phase"])
            and c["phase"] == phase,
            "schedule",
        )
        side = ref.first(item["index"], j, phase)
        lanes = trial.order(item["index"], j, phase)
        obs = c["observation"]
        row: dict = dict(
            phase=phase,
            workload=item["label"],
            period=item["index"],
            side=side,
            reader_first=lanes[0],
            covered=False,
            expected=phase <= 2200,
        )
        if obs is None:
            for lane in lanes:
                row[lane] = dict(covered=False, state="missing")
        else:
            cut = models[j].cut
            until = cut + (
                ref.PHASES[i + 1] * 10**6 if i + 1 < len(ref.PHASES) else ref.STEP
            )
            _require(
                set(obs) == {"event", "first", "windows", "readers"}
                and obs["first"] == side
                and time_ns(obs["event"])
                and max(last, cut + phase * 10**6) <= obs["event"] < cut + ref.STEP
                and type(obs["readers"]) is list
                and len(obs["readers"]) == 2
                and type(obs["windows"]) is list
                and len(obs["windows"]) == 3,
                "event",
            )
            first, second = obs["readers"]
            _require(first["validated"] <= second["begin"], "overlapping readers")
            for lane, d in zip(lanes, obs["readers"], strict=True):
                row[lane] = verify_reader(d, obs, lane, j, frames, models)
            last = row[lanes[1]]["stop"]
            _require(last <= r["end"], "outside period")
            covered = obs["event"] < until and power.coverage(
                samples, labels, min(frames[j]["start"], obs["event"]), last
            )
            row["covered"] = covered
            for lane in lanes:
                row[lane].update(
                    covered=covered,
                    late_entry=obs["event"] >= until,
                    late=last >= until,
                )
        results.append(row)
    return results


def arm_summary(events: list[dict]) -> dict:
    """Describe where the 50 µs threshold was crossed on the same calls."""
    result = b12.group(events)
    served = [e for e in events if e["covered"] and e["state"] == "ok"]
    before = sum(e["call"] > 50000 for e in served)
    return dict(
        **result,
        validation_span_ns=stats([e["total"] - e["call"] for e in served]),
        over_50us_before_validation=before,
        crossed_50us_during_validation=result["over_50us"] - before,
    )


def group(rows: list[dict]) -> dict:
    covered = [r for r in rows if r["covered"]]
    valid = [r for r in rows if r["expected"]]
    matched = [r for r in covered if all(r[lane]["state"] == "ok" for lane in LANES)]
    _require(all(r["expected"] for r in matched), "unexpected release phase")
    n = [r["native"]["total"] for r in matched]
    p = [r["python"]["total"] for r in matched]
    delta = [a - b for a, b in zip(n, p, strict=True)]
    arms = {lane: arm_summary([r[lane] for r in rows]) for lane in LANES}
    sufficient = (
        bool(rows)
        and bool(valid)
        and len(covered) * 100 >= 95 * len(rows)
        and len(matched) * 100 >= 95 * len(valid)
    )
    latency = arms["native"]["validated_ns"]
    targets = bool(
        sufficient
        and latency["n"]
        and latency["p95"] <= 50000
        and latency["median2"] <= 40000
    )
    return dict(
        planned=len(rows),
        covered=len(covered),
        expected=len(valid),
        paired=len(matched),
        **arms,
        paired_native_ns=stats(n),
        paired_python_ns=stats(p),
        difference_ns=stats(delta),
        native_faster=sum(v < 0 for v in delta),
        ties=delta.count(0),
        sufficient=sufficient,
        targets=targets,
        improved=bool(delta) and stats(n)["p95"] < stats(p)["p95"],
    )


def summarize(rows: list[dict]) -> dict:
    cells = []
    orders = []
    for label in ("idle", "loaded"):
        for side in ("application", "windows"):
            cell = [r for r in rows if r["workload"] == label and r["side"] == side]
            cells.append(dict(workload=label, first=side, **group(cell)))
            for lane in LANES:
                orders.append(
                    dict(
                        workload=label,
                        first=side,
                        reader_first=lane,
                        **group([r for r in cell if r["reader_first"] == lane]),
                    )
                )
    sufficient = all(g["sufficient"] for g in [*cells, *orders])
    tail = sufficient and all(g["native"]["cost"] for g in cells)
    median = sufficient and all(
        g["native"]["validated_ns"]["median2"] <= 40000 for g in cells
    )
    robust = (
        tail
        and median
        and all(g["targets"] for g in orders)
        and all(g["improved"] for g in cells)
    )
    return dict(
        overall=group(rows),
        cells=cells,
        orders=orders,
        by_first=[
            dict(
                reader_first=lane,
                **group([r for r in rows if r["reader_first"] == lane]),
            )
            for lane in LANES
        ],
        phases=[
            dict(phase_ms=p, **group([r for r in rows if r["phase"] == p]))
            for p in ref.PHASES
        ],
        periods=[
            dict(period=i, **group([r for r in rows if r["period"] == i]))
            for i in range(1, 5)
        ],
        sufficient=sufficient,
        p95_target=tail,
        median_target=median,
        robust_candidate=robust,
    )


def report(folder: Path) -> dict:
    header = _bytes(folder / "trial.json")
    plan = _object(header)
    check_build(folder, plan["build"])
    _require(
        header == encode(trial.design(plan["reference"]["trial_id"], plan["build"])),
        "source or plan drift",
    )
    power_path = folder / "power"
    seal = sha(_bytes(power_path / "complete.json"))
    paths = [folder / f"run-{i:02}" for i in range(1, 5)]
    receipts = [_bytes(path / "receipt.json") for path in paths]
    done = encode(
        dict(
            schema=trial.VERSION,
            trial_sha256=sha(header),
            receipts=[sha(x) for x in receipts],
            power_sha256=seal,
        )
    )
    _require(done == _bytes(folder / "complete.json"), "trial seal")
    meta, info, samples = power_watch.read(power_path)
    _require(
        info["reason"] == "stop"
        and meta["trial_sha256"] == sha(header)
        and _integer(meta["qpc_hz"])
        and meta["qpc_hz"] == 10**7
        and meta["seconds"] == ref.MAX_WATCH
        and sha(_bytes(power_path / "complete.json")) == seal,
        "wrong power witness",
    )
    labels = power.epochs(samples)
    last = samples[0].battery_end
    rows = []
    for path, item, data in zip(
        paths, plan["reference"]["runs"], receipts, strict=True
    ):
        r = _object(data)
        rows.extend(period(path, item, r, samples, labels))
        start, end = worker(r)
        _require(last < start < end <= samples[-1].begin, "worker overlap")
        last = end
    summary = power.summary(samples)
    return dict(
        schema="wht/native-application-cost-v1",
        seal=sha(done),
        build=plan["build"],
        power={
            k: summary[k]
            for k in (
                "samples",
                "reported_ac",
                "changes",
                "line_changes",
                "stale",
                "invalid",
            )
        },
        **summarize(rows),
        campaign_pass=False,
        utc_error_ns=None,
        limits="Windows cost on synthetic states. Difference is native minus Python. median2 is twice median. No UTC validation.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = report(args.trial)
        write_once(args.output, encode(result))
        sys.stdout.write(
            encode(
                {
                    k: result[k]
                    for k in (
                        "sufficient",
                        "p95_target",
                        "median_target",
                        "robust_candidate",
                    )
                }
            ).decode()
        )
        return 0 if result["sufficient"] else 3
    except b12.Disagreement:
        logging.error("B13.1 reader disagrees with the exact reference")
        return 1
    except ERRORS as exc:
        logging.error(
            "B13.1 refused (%s). Check receipts, matching source and unused destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
