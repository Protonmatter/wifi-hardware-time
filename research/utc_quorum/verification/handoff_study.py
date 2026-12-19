"""B14.7 station handoff. File replay or generated events only, no live mode."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import nullcontext
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    capture_records as cr,
    station,
    station_cadence,
    station_delivery as delivery,
    station_handoff as h,
)
from clock_observer.application import require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from verification import (
    cadence_study as cadence,
    capture_identity_study as identity,
    delivery_study,
    phase_study as phase,
    soc_study,
    stability_study,
)
from verification import handoff_controls as cases, native_handoff as native

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.7.md"


def archived(
    i: int, x: delivery.Delivery, group: cr.Group, soc_arrival: int
) -> tuple[h.Event, ...]:
    """Host keys only. Unknown hardware echo and calibration remain absent.

    Gate and read are negative probes at the full join, not measured callbacks.
    """

    def event(k: int, at: int, *payload: int) -> h.Event:
        return h.Event(k, at, 1, i, *payload)

    require(
        x.report == group.at
        and x.received == group.received <= soc_arrival <= group.delivered == x.delay,
        "different group arrival",
    )
    end = delivery.joins(x)["analysis"]
    cutoff = x.start + 2 * station_cadence.HZ
    observed = [
        event(h.TERMINAL, x.controller, 1, 1, 1, 1),
        event(h.REPORT, group.received, group.tsf, 0, group.vdev + 1, 0),
        event(h.SOC, soc_arrival, group.soc),
        event(h.DELAY, x.delay, (group.tsf - group.soc) & cr.MASK),
        event(h.MARK, x.processed),
    ]
    return (
        event(h.BEGIN, x.start, i, 1, group.vdev + 1, cutoff),
        *sorted(observed, key=lambda e: e.at),
        event(h.GATE, end, int(x.ok), 1, cutoff),
        event(h.READ, end, 1, 0, group.vdev + 1),
    )


def session(
    folder: Path, api: Any, seen: set[str], worker: native.Worker | None
) -> dict:
    key, tags, pair, full, starts = cadence._measure(folder, api, seen)
    digests = station._hashes(folder)
    require(sha(encode(digests)) == key, "changed recording")

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, digests, name + ".jsonl")

    requests, slots, raw, live = map(
        read, ("requests", "sampler-schedule", "raw-timing", "live-observer")
    )
    header = raw[0]
    require(
        header["kind"] == "header"
        and raw[-1]["kind"] == "summary"
        and header["clock_type"] == 1
        and header["perf_frequency_hz"] == station_cadence.HZ
        and header["events_lost"] == header["buffers_lost"] == 0,
        "domain or loss",
    )
    timing = [v for v in live if v["kind"] in cr.FIELDS]
    commands, groups = cr.parse(raw[1:-1], timing)
    ledger = identity.account(commands, groups, requests, slots, tags)
    context = identity.context(live)
    result = _bytes(folder / "run-result.json", phase.MAX_BYTES)
    require(
        sha(result) == digests["run-result.json"]
        and json.loads(result)["firmware_sampling_validated"] is False
        and ledger["all_zero_response"] == len(slots),
        "changed evidence status",
    )
    mapping = delivery_study.groups(raw, live)
    soc = [v["received_qpc"] for v in timing if v["kind"] == "soc_timer"]
    by_report = {g.at: (g, t) for g, t in zip(groups, soc, strict=True)}
    traces: list[native.Trace] = []
    wanted = []
    outcomes: Counter[str] = Counter()
    after = pair_misses = analysis_misses = skips = 0
    for i, (req, s, early, done, start) in enumerate(
        zip(requests, slots, pair, full, starts, strict=True), 1
    ):
        x = delivery_study.bind(i, req, s, mapping, early.ok)
        marks = delivery.joins(x)
        require(
            x.start == start
            and early.ok == done.ok
            and early.skipped == x.skipped == done.skipped
            and marks["analysis"] == start + done.ticks
            and marks["pair"] == start + early.ticks,
            "archive cost mismatch",
        )
        g, stamp = by_report.pop(x.report)
        events = archived(i, x, g, stamp)
        traces.append(events)
        wanted.append(h.Result("unqualified" if x.ok else "late", False))
        after += x.delay > x.processed
        pair_misses += early.ticks > delivery.DEADLINE
        analysis_misses += done.ticks > delivery.DEADLINE
        skips += x.skipped
    for g, t in by_report.values():
        # No permit. Never attach a neighboring operation's host identity.
        traces.append(
            (
                h.Event(h.REPORT, g.received, 0, 0, g.tsf),
                h.Event(h.SOC, t, 0, 0, g.soc),
                h.Event(h.DELAY, g.delivered, 0, 0, (g.tsf - g.soc) & cr.MASK),
            )
        )
        wanted.append(h.Result("orphan", False))
    require(
        after == ledger["field_after_processing"]
        and len(by_report) == ledger["unassigned"]
        and len(traces) == len(groups)
        and station._hashes(folder) == digests,
        "archive join",
    )
    for trace, expected in zip(traces, wanted, strict=True):
        actual = h.decide(trace, archive=True)
        if actual != expected:
            raise ArithmeticError("historical refusal mismatch")
        outcomes[actual.reason] += 1
    if worker:
        worker.verify(traces, wanted, True)
    return dict(
        evidence=key,
        label=stability_study.STATION[key],
        requests=len(slots),
        groups=len(groups),
        outcomes=dict(outcomes),
        after_processing=after,
        recorded_skips=skips,
        zero_response=ledger["all_zero_response"],
        pair_misses=pair_misses,
        analysis_misses=analysis_misses,
        context=context,
    )


def historical(repo: Path, folders: list[Path], worker: native.Worker | None) -> dict:
    require(
        len(folders)
        == len({p.resolve(strict=True) for p in folders})
        == len(stability_study.STATION),
        "need the five different original folders",
    )
    seen: set[str] = set()
    with station.upstream(repo) as api:
        sessions = [session(f, api, seen, worker) for f in folders]
    require(seen == set(stability_study.STATION), "incomplete roster")
    sessions.sort(key=lambda s: s["requests"])
    total: Counter[str] = Counter()
    for item in sessions:
        total.update(item["outcomes"])
    hours = [s for s in sessions if s["requests"] > 3000]
    checks = (
        sum(s["requests"] for s in sessions),
        sum(s["after_processing"] for s in sessions),
        sum(s["pair_misses"] for s in hours),
        sum(s["analysis_misses"] for s in hours),
    )
    if total != Counter(unqualified=7902, late=4, orphan=14) or checks != (
        7906,
        54,
        29,
        40,
    ):
        raise ArithmeticError("identity or delivery baseline changed")
    return dict(
        station_pin=station.PIN,
        sessions=sessions,
        outcomes=dict(total),
        eligible=0,
        decision="hold",
    )


def sources() -> dict[str, str]:
    paths = [
        Path(p)
        for p in (
            __file__,
            native.SOURCE,
            h.__file__,
            cases.__file__,
            native.__file__,
            station.__file__,
            identity.__file__,
            cr.__file__,
            delivery.__file__,
            delivery_study.__file__,
            cadence.__file__,
            phase.__file__,
            soc_study.__file__,
            stability_study.__file__,
            station_cadence.__file__,
        )
    ]
    return {p.name: sha(p.read_bytes().replace(b"\r\n", b"\n")) for p in paths}


def report(
    repo: Path | None,
    folders: list[Path] | None,
    *,
    compiled: bool = False,
    benchmark: bool = False,
    paced: bool = False,
) -> dict:
    require(not paced or benchmark, "paced is a benchmark supplement")
    require(
        (repo is None) == (folders is None) and not (benchmark and repo is not None),
        "incompatible inputs",
    )
    pins = sources()
    with native.build() if compiled or benchmark else nullcontext(None) as worker:
        controls = cases.controls(worker)
        history = (
            historical(repo, folders, worker)
            if repo is not None and folders is not None
            else None
        )
        performance = None
        if worker and benchmark:
            performance = dict(
                build=worker.metadata,
                **worker.benchmark(cases.sample(), cases.sample(True)),
            )
            if paced:
                data = native.serialize(cases.sample()) + native.serialize(
                    cases.sample(True)
                )
                performance["paced"] = native.pace_summary(worker.invoke("paced", data))
    require(pins == sources(), "changed analysis source")
    return dict(
        schema="wht/station-handoff-v1",
        kind="benchmark" if benchmark else "historical" if history else "synthetic",
        native_checked=compiled or benchmark,
        sources=pins,
        plan_sha256=sha(PLAN.read_bytes()),
        supplement_sha256=sha(PLAN.with_name("QUIET-B14.7.md").read_bytes()),
        synthetic=controls,
        historical=history,
        performance=performance,
        qualified=False,
        publishable=False,
        acquisition_authorized=False,
        hardware_qualified=False,
        change_policy=False,
        utc_qualified=False,
        utc_error_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--benchmark", action="store_true")
    mode.add_argument("--wht", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument(
        "--paced",
        action="store_true",
        help="also measure after 200 ms quiet periods in benchmark mode",
    )
    parser.add_argument(
        "--native",
        action="store_true",
        help="compile worker and require integer parity",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            (args.wht is None) == (args.station is None) and not args.output.exists(),
            "check input and output paths",
        )
        data = report(
            args.wht,
            args.station,
            compiled=args.native,
            benchmark=args.benchmark,
            paced=args.paced,
        )
        write_once(args.output, encode(data))
        return 3 if args.wht is not None else 0
    except ArithmeticError:
        logging.error("Station handoff control or parity mismatch")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Handoff refused (%s). Check original inputs, Git history, C++17 compiler and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
