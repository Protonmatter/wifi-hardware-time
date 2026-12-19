"""B14.6B. Replay archived delivery and asynchronous readiness without device access."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    soc_clock,
    station,
    station_cadence as c,
    station_delivery as d,
)
from clock_observer.application import number, require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from verification import cadence_study as prior, phase_study, soc_study, stability_study

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.6B.md"
GroupMap = dict[int, tuple[int, int, int]]


def groups(raw: list[dict], live: list[dict]) -> GroupMap:
    """Join by the exact report log tick. Unscheduled groups are never positional matches."""
    order = ("report", "soc_timer", "delay")
    a = [e for e in raw if e["kind"] in order]
    b = [e for e in live if e["kind"] in order]
    require(bool(a) and len(a) == len(b) and len(a) % 3 == 0, "incomplete timing group")
    station.receipt_index(b)
    result: GroupMap = {}
    for i in range(0, len(b), 3):
        chunk = b[i : i + 3]
        for j, event in enumerate(chunk):
            require(
                encode(a[i + j])
                == encode({k: v for k, v in event.items() if k != "received_qpc"}),
                "live timing disagrees with original",
            )
        r, s, t = chunk
        start = r["raw_timestamp"]
        require(
            start not in result and start <= s["raw_timestamp"] <= t["raw_timestamp"],
            "repeated or unordered report",
        )
        result[start] = (t["raw_timestamp"], r["received_qpc"], t["received_qpc"])
    return result


def bind(i: int, req: dict, slot: dict, index: GroupMap, ok: bool) -> d.Delivery:
    at = slot["report_raw_qpc"]
    require(number(at) and at in index, "unmatched report")
    logged, e, delay = index[at]
    pair, full = prior.costs(i, req, slot, e, delay, ok)
    calls = slot["etw_flushes"]
    require(type(calls) is list and len(calls) <= 5, "invalid flush set")
    for call in calls:
        require(
            isinstance(call, dict)
            and all(
                number(call[k]) and call[k] == 0
                for k in ("status", "events_lost", "realtime_buffers_lost")
            ),
            "failed or lossy flush",
        )
    x = d.Delivery(
        slot["qpc_request_before"],
        slot["qpc_request_completed"],
        req["controller_receipt_qpc"],
        slot["report_wait_started_qpc"],
        slot["report_wait_finished_qpc"],
        slot["processing_finished_qpc"],
        at,
        logged,
        e,
        delay,
        tuple((f["started_qpc"], f["finished_qpc"]) for f in calls),
        ok,
        slot["skipped_slots"],
    )
    marks = d.joins(x)
    require(
        marks["pair"] == x.start + pair.ticks
        and marks["analysis"] == x.start + full.ticks,
        "delivery disagreement",
    )
    return x


def session(folder: Path, api: Any, seen: set[str]) -> dict:
    # Reuse the complete pinned B14.5 admission including its offline sample screen.
    key, _, pair, full, starts = prior._measure(folder, api, seen)
    digests = station._hashes(folder)
    require(sha(encode(digests)) == key, "changed after screening")

    def read(name: str) -> list[dict]:
        return phase_study.sidecar(folder, digests, name + ".jsonl")

    index = groups(read("raw-timing"), read("live-observer"))
    rows = []
    used: set[int] = set()
    for i, (req, slot, early, done, at) in enumerate(
        zip(
            read("requests"), read("sampler-schedule"), pair, full, starts, strict=True
        ),
        1,
    ):
        x = bind(i, req, slot, index, early.ok)
        t = d.joins(x)
        require(
            x.report not in used
            and x.start == at
            and early.ok == done.ok
            and early.skipped == done.skipped == x.skipped
            and t["pair"] == at + early.ticks
            and t["analysis"] == at + done.ticks,
            "changed operation or duplicate timing",
        )
        used.add(x.report)
        rows.append(x)
    require(station._hashes(folder) == digests, "changed while reading delivery")
    schedules = d.schedules(rows)
    ceiling = d.ceiling(rows) if len(rows) > 3000 else None
    if ceiling is not None:
        for case in schedules["fixed_holes"].values():
            lane = case["settled"]
            if (
                lane["ticks"] != ceiling["ticks"]
                or lane["supported_ticks"] > ceiling["supported_ticks"]
            ):
                raise ArithmeticError("bracket ceiling contradicted")
    for holes, label in ((True, "holes"), (False, "packed")):
        for name, costs in (("pair", pair), ("analysis", full)):
            if schedules["serial_" + label][name] != c.response(d.HZ, costs, holes):
                raise ArithmeticError("B14.5 schedule disagreement")
        if (
            schedules["fixed_" + label]["analysis"]
            != schedules["serial_" + label]["analysis"]
        ):
            raise ArithmeticError("changed serial occupancy")
    return dict(
        evidence=key,
        label=stability_study.STATION[key],
        unmatched_groups=len(index) - len(used),
        bracket_ceiling=ceiling,
        accounting=d.summary(rows),
        schedules=schedules,
    )


def historical(repo: Path, folders: list[Path]) -> dict:
    require(
        len(folders)
        == len({f.resolve(strict=True) for f in folders})
        == len(stability_study.STATION),
        "five different original sessions required",
    )
    seen: set[str] = set()
    with station.upstream(repo) as api:
        sessions = [session(f, api, seen) for f in folders]
    sessions.sort(key=lambda v: v["accounting"]["attempts"])
    hours = [r for r in sessions if r["accounting"]["attempts"] > 3000]
    require(
        seen == set(stability_study.STATION)
        and len(hours) == 2
        and {r["label"] for r in hours} == {"idle", "load"},
        "changed roster",
    )
    both = {
        mode: [
            k
            for k in d.JOINS
            if all(
                s["schedules"][mode][k][lane]["meets_995"]
                for s in hours
                for lane in ("immediate", "settled")
            )
        ]
        for mode in hours[0]["schedules"]
    }
    all_on_time = {
        name: [
            k
            for k in d.JOINS
            if all(s["accounting"][name]["misses"][k] == 0 for s in hours)
        ]
        for name in ("deadline", "cap")
    }
    return dict(
        station_pin=station.PIN,
        sessions=sessions,
        both_hours_995=both,
        both_hours_no_miss=all_on_time,
        decision="hold",
    )


def simulation() -> dict:
    # Each successive row crosses the threshold at a different join.
    def trial(io: int, delay: int, flushed: int, end: int) -> d.Delivery:
        return d.Delivery(
            0,
            io,
            io + 1,
            io + 2,
            flushed,
            end,
            250,
            300,
            delay - 1,
            delay,
            ((io + 2, flushed),),
            True,
            0,
        )

    rows = [
        trial(500_000, 510_000, 520_000, 530_000),
        trial(1_000, 500_000, 510_000, 520_000),
        trial(1_000, 100_000, 500_000, 510_000),
        trial(1_000, 100_000, 200_000, 500_000),
        trial(1_000, 100_000, 200_000, d.DEADLINE),
    ]
    result = d.summary(rows)
    stalled = [trial(1_000, 100_000, 200_000, 2_500_000), rows[-1]]
    fixed = d.play(stalled, "pair", False, True)
    shortened = d.play(stalled, "pair", False, False)
    if (
        result["deadline"]["misses"] != dict(raw_floor=1, pair=2, flushed=3, analysis=4)
        or fixed["busy"] != 1
        or shortened["busy"] != 0
        or fixed["slots"] != 3
    ):
        raise ArithmeticError("generated controls disagree")
    return dict(accounting=result, stall_fixed=fixed, stall_shortened=shortened)


def report(repo: Path | None, folders: list[Path] | None) -> dict:
    require((repo is None) == (folders is None), "incomplete inputs")
    sources = [
        Path(p)
        for p in (
            __file__,
            d.__file__,
            prior.__file__,
            c.__file__,
            soc_study.__file__,
            soc_clock.__file__,
            phase_study.__file__,
            station.__file__,
            stability_study.__file__,
        )
    ]
    return dict(
        schema="wht/delivery-study-v1",
        plan_sha256=sha(PLAN.read_bytes()),
        supplement_sha256=sha(
            PLAN.with_name("DELIVERY-CEILING-B14.6B.md").read_bytes()
        ),
        sources={p.name: sha(p.read_bytes()) for p in sources},
        kind="synthetic" if repo is None else "historical_and_counterfactual",
        assumptions=dict(
            qpc_hz=c.HZ,
            placement_ns=25_000,
            rate_ppm=200,
            limit_ns=c.LIMIT_NS,
            cadence_hz=d.HZ,
            service_deadline_ticks=d.DEADLINE,
            serial_cap_ticks=d.CAP,
            settlement_ticks=c.HZ // 2,
        ),
        synthetic=simulation(),
        historical=historical(repo, folders)
        if repo is not None and folders is not None
        else None,
        qualified=False,
        publishable=False,
        acquisition_authorized=False,
        change_policy=False,
        hardware_qualified=False,
        utc_qualified=False,
        utc_error_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--station", nargs=5, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            args.simulate == (args.wht is None and args.station is None),
            "choose one mode",
        )
        data = report(args.wht, args.station)
        write_once(args.output, encode(data))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("B14.6B control or exact accounting disagreement")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Delivery study refused (%s). Check five original sessions, local Git objects and a fresh output path.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
