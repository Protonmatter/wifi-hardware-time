"""B14.18. No live acquisition. Serial native clock replay and station evidence."""

from __future__ import annotations

import argparse
import inspect
from collections.abc import Sequence
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import validation18 as ref, lag18, event_evidence18 as extra
from clock_observer.capture import sha, encode, write_once
from clock_observer.clock_closure import number
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event, windows
from clock_observer.station_handoff import require
from verification import (
    anchor_study as old,
    application18 as native,
    clock_archive as ca,
)


BASELINE = "cf6bfd6ffc16f5caddbc36cd066546dd289796682706e71b2a59531639fa010c"
FIXED = {
    "EXPERIMENT-B14.18.md": "e68e2a07b9a69bd2444c8b34c2c688912a7fa03796838a1dec1ff65a08ddd82d",
    "NOMINAL-B14.18B.md": "21da776b38efd59cbfd6d5e7c1164fe691544bd378bf383e440e93017f8fb073",
    "anchor18.cpp": "3235a1ee5eeea3fe38d37a39c275d9cbb05ebdaf015249b3f0c549d7259e8481",
}


def pins() -> dict:
    base = old.pins()
    docs = Path(__file__).parents[1] / "docs"
    files = [
        *(Path(inspect.getfile(m)) for m in (native, ref, lag18, extra)),
        Path(__file__),
        native.SOURCE,
        *(docs / name for name in FIXED if name.endswith(".md")),
    ]
    base.update({p.name: sha(p.read_bytes()) for p in files})
    require(FIXED.items() <= base.items(), "changed protocol or native source")
    return base


def loaded(path: Path, digest: str, limit: int = 4_000_000) -> dict:
    require(ca.digest(path, limit) == digest, "saved digest")
    data = path.read_bytes()
    obj = json.loads(data)
    require(
        type(obj) is dict and sha(data) == digest and encode(obj) == data,
        "noncanonical input",
    )
    return obj


def fetch(folder: Path, hashes: dict, worker: Any) -> ref.Stream:
    from clock_observer import station
    from verification.phase_study import sidecar

    prior = old.previous.previous.fs.prior
    raw = sidecar(folder, hashes, "requests.jsonl")
    live = sidecar(folder, hashes, "live-observer.jsonl")
    records = prior.joint.previous.checked(list(prior.joint.ar.records(live)), worker)[
        20
    ]
    terminals = [
        prior.joint.av.Terminal(
            x["qpc_request_before"],
            x["qpc_request_completed"],
            x["controller_receipt_qpc"],
        )
        for x in raw
    ]
    joins = prior.joint.av.join(terminals, records)
    blob = (folder / "sampler-session.json").read_bytes()
    require(
        sha(blob) == hashes["sampler-session.json"]
        and station._hashes(folder) == hashes,
        "input changed",
    )
    meta = json.loads(blob)
    return ref.Stream(
        meta["started_qpc"],
        meta["ended_qpc"],
        tuple(
            Event(
                j.q,
                Point(
                    j.receipt.lower,
                    j.group.report.at + 1,
                    j.group.report.value,
                    j.group.soc.value,
                )
                if j.valid
                else None,
            )
            for j in joins
        ),
    )


def read_all(baseline: dict, folders: Sequence[Path]) -> list[ref.Stream]:
    from clock_observer import station

    require(
        len(folders) == 5 and baseline["sources"] == old.pins(),
        "prior sources or inputs",
    )
    remaining = {x["session"]: x for x in baseline["sessions"]}
    data = {}
    with old.previous.previous.fs.prior.joint.previous.build() as worker:
        for folder in folders:
            hashes = station._hashes(ca.local(folder))
            ident = sha(encode(hashes))
            require(ident in remaining, "duplicate or unknown session")
            saved = remaining.pop(ident)
            s = fetch(folder, hashes, worker)
            w = windows(s.start, s.end, s.events)
            require(
                len(s.events) == saved["attempts"]
                and len(w) == saved["accepted"]
                and w[-1].epoch == saved["epochs"]
                and s.end - s.start == saved["ticks"],
                "roster changed",
            )
            data[ident] = s
    require(not remaining, "incomplete inputs")
    return [data[x["session"]] for x in baseline["sessions"]]


def fixed(
    exe: Path, s: ref.Stream, scenario: tuple[str, int], ready: list[int]
) -> dict:
    ns, observed, groups = ref.parse(
        s, native.invoke(exe, ref.request(s, scenario, ready))
    )
    if observed != ready or any(ns):
        raise ArithmeticError("fixed chronology")
    return ref.verify(s, scenario, observed, groups)


def controls(exe: Path) -> dict:
    # One delayed job finishes after a new receipt. The next job queues.
    samples = [
        Event(
            50000 + i * 10000380,
            Point(
                10000 + i * 10000380,
                12000 + i * 10000380,
                10000 + i * 1000038,
                50000 + i * 1000000,
            ),
        )
        for i in range(8)
    ]
    samples[5] = Event(samples[5].q, None)
    s = ref.Stream(0, samples[-1].q + 35000000, tuple(samples))
    costs = [1, 100, 101, 1050000000, 900, 400, 0, 5400]
    ready = ref.charge(s, costs)
    reports = [fixed(exe, s, m, ready) for m in ref.SCENARIOS]
    if any(r["superseded"] != 1 or r["revocations"] != 1 for r in reports):
        raise ArithmeticError("missing pause")
    return dict(
        queue=reports,
        lag=lag18.run(s.start, s.end, s.events, ready),
        event=extra.controls(),
    )


def fixed_trials(exe: Path, s: ref.Stream, prior: dict) -> list[dict]:
    trials: list[dict] = []
    for model in ref.SCENARIOS:
        for delay in (0, 10000):
            r = fixed(exe, s, model, [e.q + delay for e in s.events])
            ref.check_previous(r, prior["trials"][len(trials)])
            trials.append(dict(**r, delay_ticks=delay))
    return trials


def measure(exe: Path, s: ref.Stream) -> list[int]:
    ns, ready, groups = ref.parse(
        s, native.invoke(exe, ref.request(s, ref.PRIMARY, None))
    )
    if ready != ref.charge(s, ns):
        raise ArithmeticError("serial clock")
    # The second pass uses the same stamps, never the other run's timings.
    a = ref.verify(s, ref.PRIMARY, ready, groups)
    if a != fixed(exe, s, ref.PRIMARY, ready):
        raise ArithmeticError("charged replay")
    return ns


def ledger(exe: Path, data: list[ref.Stream], metadata: dict) -> dict:
    passes = []
    for _ in range(3):
        passes.append([measure(exe, s) for s in data])
    return dict(**metadata, passes=passes)


def validate(costs: dict, metadata: dict, data: list[ref.Stream]) -> None:
    require(
        set(costs) == set(metadata) | {"passes"}
        and all(encode(costs[k]) == encode(v) for k, v in metadata.items()),
        "ledger identity",
    )
    trials = costs["passes"]
    require(type(trials) is list and len(trials) == 3, "pass count")
    for trial in trials:
        require(type(trial) is list and len(trial) == len(data), "session count")
        for vector, s in zip(trial, data, strict=True):
            require(
                type(vector) is list
                and len(vector) == len(s.events)
                and all(number(x) and x <= ref.LIMIT for x in vector),
                "observations",
            )
            ref.charge(s, vector)


def charged(
    exe: Path, s: ref.Stream, runs: list[list[int]]
) -> tuple[list[dict], list[dict]]:
    rows = []
    most = [max(col) for col in zip(*runs, strict=True)]
    for label, ns in zip(
        ("first", "second", "third", "per_id_max"), [*runs, most], strict=True
    ):
        ready = ref.charge(s, ns)
        v = fixed(exe, s, ref.PRIMARY, ready)
        delay = [r - e.q for e, r in zip(s.events, ready, strict=True)]
        jobs = [x for e, x in zip(s.events, ns, strict=True) if e.p is not None]
        rows.append(
            dict(
                **v,
                run=label,
                work_ns=ref.summary(jobs),
                cost_digest=sha(encode(ns)),
                delay_ticks=ref.summary(delay),
                queued=sum(
                    q > (c + 99) // 100 + 1 for q, c in zip(delay, ns, strict=True)
                ),
            )
        )
    # Use the same conservative per-ID maximum schedule for every lag choice.
    return rows, lag18.run(s.start, s.end, s.events, ref.charge(s, most))


def history(
    exe: Path,
    baseline: dict,
    folders: list[Path],
    record: Path | None,
    replay: Path | None,
    digest: str | None,
    sources: dict,
) -> dict:
    data = read_all(baseline, folders)
    fixed_cases = [
        fixed_trials(exe, s, x) for s, x in zip(data, baseline["sessions"], strict=True)
    ]
    metadata = dict(
        schema="wht/clock-cost-v1",
        sources=sources,
        baseline=BASELINE,
        image=sha(exe.read_bytes()),
        inputs=[sha(ref.request(s, ref.PRIMARY, None).encode()) for s in data],
    )
    if record is not None:
        costs = ledger(exe, data, metadata)
        validate(costs, metadata, data)
        write_once(record, encode(costs))
        digest = sha(encode(costs))
    else:
        require(replay is not None and digest is not None, "costs")
        assert replay is not None and digest is not None
        costs = loaded(replay, digest)
        validate(costs, metadata, data)
    sessions = []
    for i, s in enumerate(data):
        rows = windows(s.start, s.end, s.events)
        actual, lag = charged(exe, s, [trial[i] for trial in costs["passes"]])
        sessions.append(
            dict(
                attempts=len(s.events),
                accepted=len(rows),
                total=s.end - s.start,
                condition=baseline["sessions"][i]["mode"],
                fixed=fixed_cases[i],
                charged=actual,
                lag=lag,
                witness=extra.session(rows),
            )
        )
    require(metadata["image"] == sha(exe.read_bytes()), "binary changed")
    return dict(
        baseline=BASELINE,
        cost_digest=digest,
        image=metadata["image"],
        sessions=sessions,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    op = parser.add_mutually_exclusive_group(required=True)
    op.add_argument("--simulate", action="store_true")
    op.add_argument("--record-costs", type=Path)
    op.add_argument("--replay-costs", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--station", nargs=5, type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            (args.replay_costs is None) == (args.digest is None)
            and (args.baseline is None) == args.simulate
            and (args.station is None) == args.simulate,
            "partial mode",
        )
        if args.record_costs:
            require(
                ca.output_path(args.record_costs).resolve() != target.resolve(),
                "collision",
            )
        prior = None if args.simulate else loaded(args.baseline, BASELINE)
        src = pins()
        with native.build() as exe:
            results = dict(
                schema="wht/application18-v1",
                sources=src,
                controls=controls(exe),
                historical=None,
                qualified=False,
                publication_authorized=False,
                utc_error_ns=None,
            )
            if prior is not None:
                results["historical"] = history(
                    exe,
                    prior,
                    args.station,
                    args.record_costs,
                    args.replay_costs,
                    args.digest,
                    src,
                )
        require(src == pins(), "study changed")
        write_once(target, encode(results))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Replay disagreement (%s)", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Study refused (%s). Check roster, local paths, build and input digests.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
