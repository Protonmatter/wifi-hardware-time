"""B14.6A retrospective event identity. File-only, no acquisition path."""

from __future__ import annotations

import argparse
from dataclasses import replace
import inspect
import json
import logging
from pathlib import Path
import subprocess
from typing import Any, Sequence

from clock_observer import (
    capture_identity as ci,
    capture_records as cr,
    soc_clock as sc,
    station,
)
from clock_observer.application import number, require
from clock_observer.capture import sha, encode, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from verification import cadence_study as cadence, phase_study as phase, soc_study
from verification.stability_study import STATION

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.6A.md"
ACCEPT = 20_000  # original 2 ms diagnostic window at 10 MHz


def account(
    commands: Sequence[cr.Command],
    groups: Sequence[cr.Group],
    requests: Sequence[dict],
    slots: Sequence[dict],
    accepted: Sequence[sc.Tag],
) -> dict:
    reports = {v.at: v for v in groups}
    tags = {v.seq: v for v in accepted}
    n = len(requests)
    require(
        n > 0
        and len(commands) == n == len(slots)
        and len(reports) == len(groups)
        and len(tags) == len(accepted)
        and all(1 <= k <= n for k in tags),
        "population mismatch",
    )
    used: set[int] = set()
    responses: set[bytes] = set()
    checks = zero = early = late_early = last = delayed = 0
    for i, (cmd, req, slot) in enumerate(
        zip(commands, requests, slots, strict=True), 1
    ):
        require(
            all(
                number(req[k]) and number(slot[k]) and req[k] == slot[k]
                for k in ("sequence", "qpc_request_before", "qpc_request_completed")
            )
            and req["sequence"] == i
            and req["firmware_action"] == 4
            and all(
                req[k] is True
                for k in ("success", "terminal_success", "completion_established")
            )
            and type(slot["identity_checked"]) is bool,
            "different request or failed operation",
        )
        a, b = req["qpc_request_before"], req["qpc_request_completed"]
        finish = slot["processing_finished_qpc"]
        at = slot["report_raw_qpc"]
        seen = slot["report_received_qpc"]
        returned = req["controller_receipt_qpc"]
        require(
            all(number(z) for z in (at, seen, returned, finish, req["returned_bytes"]))
            and last < a <= cmd.at <= b <= returned <= finish
            and cmd.at <= at
            and at in reports
            and at not in used,
            "wrong report or operation order",
        )
        used.add(at)
        group = reports[at]
        require(
            group.vdev == cmd.vdev and group.received == seen <= finish,
            "wrong virtual interface or receipt",
        )
        # The controller may finish once it has the report. Preserve the
        # later receipt boundary before permitting the next scheduled request.
        delayed += int(group.delivered > finish)
        last = max(finish, group.delivered, at + 1)
        checks += int(slot["identity_checked"])
        body = bytes.fromhex(req["response_hex"])
        require(len(body) == req["returned_bytes"] == 100, "unexpected response size")
        responses.add(body)
        zero += int(not any(body))
        require((at - a <= ACCEPT) == (i in tags), "screen disposition changed")
        if i in tags:
            tag = tags[i]
            require(
                (tag.lo, tag.command, tag.hi, tag.tsf, tag.soc, tag.ready)
                == (
                    a,
                    cmd.at,
                    at,
                    group.tsf,
                    group.soc,
                    max(returned, group.delivered, at + 1),
                ),
                "screened values disagree",
            )
            early += int(at < b)
        else:
            late_early += int(at < b)
    return dict(
        attempts=n,
        accepted=len(tags),
        late=n - len(tags),
        unassigned=len(groups) - len(used),
        raw_groups=len(groups),
        field_after_processing=delayed,
        zero_global=sum(v.global_tsf == 0 for v in groups),
        distinct_tsf=len({v.tsf for v in groups}),
        distinct_soc=len({v.soc for v in groups}),
        distinct_vdev=len({v.vdev for v in groups}),
        all_zero_response=zero,
        response_variants=len(responses),
        checked_slots=checks,
        accepted_before_completion=early,
        late_before_completion=late_early,
        unassigned_edges=cr.neighbors(groups, used),
        unassigned_contexts=cr.contexts(groups, used),
    )


def context(live: list[dict]) -> dict:
    links = [v for v in live if v["kind"] == "connection"]
    health = [v for v in live if v["kind"] == "health"]
    require(
        bool(links)
        and bool(health)
        and all(
            row["connected"] is True
            and row["changed"] is False
            and row["query_status"] == 0
            and bool(row["association"])
            for row in links
        )
        and len({row["association"] for row in links}) == 1,
        "connection history",
    )
    require(
        all(
            row["query_status"] == 0
            and all(
                number(row[k]) and row[k] == 0
                for k in ("events_lost", "log_buffers_lost", "real_time_buffers_lost")
            )
            for row in health
        )
        and all(
            row["invalidates"] is False for row in live if row["kind"] == "lifecycle"
        ),
        "loss or invalidation",
    )
    return dict(connection_samples=len(links), health_samples=len(health))


def session(folder: Path, api: Any, seen: set[str]) -> dict:
    # The B14.5 reader enforces the exact roster and original clock screen.
    key, rows, _, analysis, starts = cadence._measure(folder, api, seen)
    digests = station._hashes(folder)
    require(sha(encode(digests)) == key, "different archive")

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, digests, name + ".jsonl")

    req, slots, live, raw = map(
        read, ("requests", "sampler-schedule", "live-observer", "raw-timing")
    )
    require(
        raw[0]["kind"] == "header"
        and raw[-1]["kind"] == "summary"
        and raw[0]["clock_type"] == 1
        and raw[0]["perf_frequency_hz"] == sc.HZ
        and raw[0]["events_lost"] == raw[0]["buffers_lost"] == 0,
        "capture clock or loss",
    )
    commands, groups = cr.parse(raw[1:-1], [v for v in live if v["kind"] in cr.FIELDS])
    session_bytes = _bytes(folder / "sampler-session.json", phase.MAX_BYTES)
    require(sha(session_bytes) == digests["sampler-session.json"], "session changed")
    begin = json.loads(session_bytes)["started_qpc"]
    run_bytes = _bytes(folder / "run-result.json", phase.MAX_BYTES)
    require(
        sha(run_bytes) == digests["run-result.json"]
        and json.loads(run_bytes)["firmware_sampling_validated"] is False,
        "unexpected firmware evidence status",
    )
    require(number(begin) and begin < starts[0], "invalid sampler epoch")
    boundaries = [begin] + [a + c.ticks for a, c in zip(starts, analysis, strict=True)]
    ledger = account(commands, groups, req, slots, rows)
    require(
        station._hashes(folder) == digests and len(starts) == ledger["attempts"],
        "changed data during audit",
    )
    segments = sc.segments(rows)
    comparisons = ci.pair_scan(segments)
    proofs = []
    for group in segments:
        primary = ci.witness(group)
        if primary["simultaneous"]:
            shift = primary["stale_translation_ps"]
            primary["stale_after_previous_operation"] = sum(
                (r.lo - boundaries[r.seq - 1]) * ci.TICK > shift for r in group
            )
        lower = [
            replace(v, command=req[v.seq - 1]["qpc_request_completed"]) for v in group
        ]
        # Empty individual intervals alone refute the "after completion"
        # placement. Only formulate a joint path if every window is nonempty.
        possible = all(
            v.command * ci.TICK + 2 * ci.MARGIN <= v.hi * ci.TICK for v in lower
        )
        after = bool(possible and ci.witness(lower, command=True)["simultaneous"])
        proofs.append(
            dict(
                count=len(group),
                submission=primary,
                command=ci.witness(group, command=True),
                all_after_completion=after,
            )
        )
    return dict(
        evidence=key,
        condition=STATION[key],
        ledger=ledger,
        firmware_sampling_validated=False,
        **context(live),
        pair_test=comparisons,
        segments=proofs,
    )


def historical(repo: Path, folders: list[Path]) -> dict:
    require(
        len(folders) == len({q.resolve(strict=True) for q in folders}) == len(STATION),
        "five distinct station recordings required",
    )
    seen: set[str] = set()
    with station.upstream(repo) as api:
        results = [session(q, api, seen) for q in folders]
    results.sort(key=lambda v: v["ledger"]["attempts"])
    require(seen == set(STATION), "incomplete archive")
    counts = {
        k: sum(v["ledger"][k] for v in results)
        for k in (
            "attempts",
            "accepted",
            "late",
            "unassigned",
            "raw_groups",
            "field_after_processing",
            "zero_global",
            "all_zero_response",
            "accepted_before_completion",
            "late_before_completion",
            "checked_slots",
        )
    }
    return dict(
        station_pin=station.PIN,
        counts=counts,
        sessions=results,
        physical_associations=0,
        validated_latches=0,
        measured_skew_ps=None,
        unresolved=[
            "firmware event class and original length",
            "counter source and link epoch",
            "solicited binding or autonomous event",
            "fresh hardware read",
            "TSF and SoC capture relation",
            "calibrated QPC event",
        ],
    )


def controls() -> dict:
    rows = [
        sc.Tag(
            i + 1,
            50_000_000 + i * 10_000_380,
            50_003_000 + i * 10_000_380,
            50_004_000 + i * 10_000_380,
            50_000_050 + i * 10_000_380,
            1_000_000 + i * 10**6,
            3_000_000 + i * 10**6,
        )
        for i in range(5)
    ]
    demo = ci.witness(rows)
    claim = cr.Claim(
        profile="solicited",
        identity="demo-epoch",
        timer=0,
        valid=True,
        schema=True,
        kind="station-counter",
        mapping=True,
        owned=True,
        continuous=True,
        new_capture=True,
        token=7,
        echo=7,
        exclusive=False,
        frame=None,
        tsf=(101, 108),
        soc=(104, 109),
        request=100,
        ready=120,
        same_event=True,
        calibrated=True,
    )
    autonomous = replace(
        claim, profile="autonomous", request=None, token=None, echo=None, frame="edge-1"
    )
    rejected = [
        cr.missing(v)
        for v in (
            replace(claim, echo=9),
            replace(claim, valid=False),
            replace(claim, new_capture=False),
            replace(claim, same_event=False),
            replace(claim, kind="beacon"),
            replace(autonomous, frame=None),
        )
    ]
    if (
        not demo["simultaneous"]
        or demo["order_swap_ps"] != 290_000_000
        or demo["stale_before_request"] != len(rows)
        or cr.missing(autonomous)
        or cr.skew_range(claim) != (-8, 4)
        or not all(rejected)
    ):
        raise ArithmeticError("synthetic identity checks")
    return dict(
        histories=demo,
        declared_skew_ticks=cr.skew_range(claim),
        autonomous_declaration_complete=True,
        missing=rejected,
        physical_evidence=False,
    )


def report(repo: Path | None, folders: list[Path] | None) -> dict:
    require((repo is None) == (folders is None), "partial historical inputs")
    files = [
        Path(__file__),
        *(
            Path(inspect.getfile(m))
            for m in (ci, cr, sc, station, cadence, phase, soc_study)
        ),
        PLAN,
        PLAN.with_name("IDENTITY-CONTROLS-B14.6A.md"),
    ]
    pins = {p.name: sha(p.read_bytes()) for p in files}
    example = controls()
    data = (
        historical(repo, folders) if repo is not None and folders is not None else None
    )
    require(
        all(sha(p.read_bytes()) == pins[p.name] for p in files), "study source changed"
    )
    return dict(
        schema="wht/capture-identity-v1",
        kind="synthetic" if data is None else "historical",
        sources=pins,
        plan_sha256=pins[PLAN.name],
        controls=example,
        historical=data,
        qualified=False,
        acquisition_authorized=False,
        change_policy=False,
        utc_error_ns=None,
        limits="Diagnostic record association and conditional histories only. No hardware freshness, shared latch, absolute time or radio accuracy established.",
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
            "choose one mode",
        )
        result = report(args.wht, args.station)
        write_once(args.output, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Capture identity control or witness verification failed.")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Identity study refused (%s). Check archive digests, chronology, Git history and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
