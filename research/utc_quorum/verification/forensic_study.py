"""File-only B14.14A. Conditional forensics and generated protocol checks."""

from __future__ import annotations

import argparse
import inspect
import json
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import (
    case_timeline as ct,
    counter_worlds as cw,
    placement_states as st,
    placement_range as stability,
    short_protocol as gate,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import correction_study as prior

BASELINE = "1be1179192d99818b522e3d2b5e29145e0a530b25544182c65172c3a112cbbb2"
PLAN = "70f7f5eae12c30836eecdfb6dc1ca53cc72e42eae5510a68d368fd427f779755"


SUPPLEMENT = "82daadd05d433a62e2700ec44ba9b7ad4a9ada037a72350f555e618bba2f10ec"


def sources() -> dict[str, str]:
    doc = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.14A.md"
    files = [
        Path(inspect.getfile(m))
        for m in (
            ct,
            stability,
            cw,
            st,
            gate,
            encode,
            require,
            prior,
            prior.joint,
            prior.motion,
            prior.lag,
            prior.Window,
            prior.Point,
            prior.joint.ca,
            prior.joint.jf.number,
        )
    ]
    files.extend([Path(__file__), doc])
    files.append(doc.with_name("STABILITY-B14.14A.md"))
    pins = {p.name: sha(p.read_bytes()) for p in files}
    require(pins[doc.name] == PLAN, "protocol drift")
    require(pins["STABILITY-B14.14A.md"] == SUPPLEMENT, "supplement drift")
    return pins


def controls() -> dict:
    points = [
        prior.Point(
            1000 + i * 10**7,
            3000 + i * 10**7,
            10**6 * (i + 1) - (97 if i == 2 else 0),
            10**7 + 999962 * i,
        )
        for i in range(5)
    ]
    worlds = cw.solve(points, 2, points[2].lo + 100, points[2].hi)
    cycle = not st.consistent([[0, 2, 9], [9, 0, 2], [-5, 9, 0]])
    if not worlds["windows"]["submission"]["split"] or not cycle:
        raise ArithmeticError("witness control")
    return dict(**gate.controls(), worlds=worlds, cycle_rejected=cycle)


def session(folder: Path, pins: dict, base: dict, worker: Any) -> dict:
    from clock_observer import station, source_discrimination as sd
    from verification import (
        phase_study as phase,
        delivery_study as delivery,
        capture_identity_study as identity,
    )

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, pins, name + ".jsonl")

    req = read("requests")
    live = read("live-observer")
    raw = read("raw-timing")
    cache = phase.cache(read("beacons"))
    slots = read("sampler-schedule")
    state = identity.context(live)
    spans = (live[0]["qpc"], sd.last_health(live))
    terminals = [
        prior.joint.av.Terminal(
            r["qpc_request_before"],
            r["qpc_request_completed"],
            r["controller_receipt_qpc"],
        )
        for r in req
    ]
    groups = prior.joint.previous.checked(list(prior.joint.ar.records(live)), worker)[
        20
    ]
    joins = prior.joint.av.join(terminals, groups)
    extras = [g for g in groups if g.candidate is None]
    late = [j for j in joins if not j.valid]
    events = [
        prior.Event(
            j.q,
            prior.Point(
                j.receipt.lower,
                j.group.report.at + 1,
                j.group.report.value,
                j.group.soc.value,
            )
            if j.valid
            else None,
        )
        for j in joins
    ]
    blob = (folder / "sampler-session.json").read_bytes()
    require(sha(blob) == pins["sampler-session.json"], "metadata changed")
    meta = json.loads(blob)
    start, end = meta["started_qpc"], meta["ended_qpc"]
    rows = prior.windows(start, end, events)
    prior.motion.check(rows)
    require(
        len(rows) == base["accepted"]
        and len(joins) == base["attempts"]
        and len(late) == base["late"]
        and len(extras) == base["extras"]
        and rows[-1].epoch == base["epochs"]
        and end - start == base["ticks"],
        "population",
    )
    lookup = {j.q: (i, j) for i, j in enumerate(joins)}
    samples = []
    for w in rows:
        j = lookup[w.q][1]
        c = j.group.candidate
        if c is None or not j.valid:
            raise ValueError("not a timely candidate")
        samples.append(st.Sample(w, c.at, j.receipt.io))
    # Never use the schedule or case labels for the state test.
    placement = st.summary(samples, start, end)
    ids = ct.CASES[len(joins)]
    require(tuple(v["ordinal"] for v in base["localization"]) == ids, "case drift")
    panel = ct.panel(samples, ids, len(joins))
    require(
        panel["five_word"] == base["decimation"]["all"]["tested"], "center population"
    )
    idx = delivery.groups(raw, live)
    operations = [
        delivery.bind(i, r, s, idx, j.valid)
        for i, (r, s, j) in enumerate(zip(req, slots, joins, strict=True), 1)
    ]
    require(sum(x.skipped for x in operations) == base["skips"], "skipped population")
    marks = ct.context(live, cache, extras, late, [o for o in operations if o.skipped])
    for item in panel["panel"]:
        w = rows[item["ordinal"] - 1]
        item["context"] = {
            k: ct.around(
                a,
                w.p.lo,
                w.q,
                spans
                if k not in ("cache", "cache_change")
                else (cache[0][0], cache[-1][0]),
            )
            for k, a in marks.items()
        }
    cases = []
    for ordinal in ids:
        center = ordinal - 1
        w = rows[center]
        epoch = [v for v in rows if v.epoch == w.epoch]
        p = samples[center]
        worlds = cw.solve([r.p for r in epoch], epoch.index(w), p.command, p.io)
        timeline = []
        for i in range(center - 2, center + 3):
            a, j = lookup[rows[i].q]
            prev = samples[i - 1] if i and rows[i - 1].epoch == w.epoch else None
            timeline.append(
                ct.detail(samples[i], prev, operations[a], j, a + 1, w.p.lo)
            )
        cases.append(
            dict(ordinal=ordinal, epoch=w.epoch, timeline=timeline, worlds=worlds)
        )
    shifts = [p["translation_ps"] for p in base["motion"]["paths"]]
    if len(shifts) != base["epochs"] or min(shifts) <= 2 * st.P:
        raise ArithmeticError("absolute placement control")
    require(station._hashes(folder) == pins, "changed recording")
    return dict(
        session=base["session"],
        mode=base["mode"],
        attempts=len(joins),
        accepted=len(rows),
        late=len(late),
        extras=len(extras),
        skips=base["skips"],
        state=state,
        context_counts={k: len(v) for k, v in marks.items()},
        placement=placement,
        stability=stability.study(samples, start, end),
        translation_ps=shifts,
        panel=panel,
        cases=cases,
    )


def historical(repo: Path, folders: list[Path]) -> list[dict]:
    require(
        len(folders) == len({prior.joint.ca.local(f) for f in folders}) == 5,
        "station roster",
    )
    from clock_observer import station

    old = prior.run(repo, folders)
    require(sha(encode(old)) == BASELINE, "B14.13A digest")
    saved = {v["session"]: v for v in old["sessions"]}
    sessions = []
    with prior.joint.previous.build() as worker:
        for folder in folders:
            hashes = station._hashes(folder)
            key = sha(encode(hashes))
            require(key in saved, "unverified or duplicate input")
            sessions.append(session(folder, hashes, saved.pop(key), worker))
    require(not saved, "incomplete replay")
    return sorted(sessions, key=lambda x: x["attempts"])


def run(repo: Path | None = None, folders: list[Path] | None = None) -> dict:
    require((repo is None) == (folders is None), "partial inputs")
    pins = sources()
    generated = controls()
    sessions = (
        historical(repo, folders) if repo is not None and folders is not None else None
    )
    ranks = ct.rank([v["panel"] for v in sessions]) if sessions else None
    folds = st.pooled(sessions) if sessions else None
    require(pins == sources(), "source drift")
    return dict(
        schema="wht/station-forensics-v1",
        sources=pins,
        controls=generated,
        sessions=sessions,
        ranks=ranks,
        folds=folds,
        baseline_sha256=BASELINE if sessions else None,
        acquisition_authorized=False,
        publication_authorized=False,
        change_policy=False,
        qualified=False,
        physical_capture=None,
        utc_error_ns=None,
        application_use=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        prior.joint.ca.output_path(args.output)
        require(bool(args.wht) == bool(args.station), "mode")
        report = run(args.wht, args.station)
        write_once(prior.joint.ca.output_path(args.output), encode(report))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Timeline, state or witness check disagreed.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Offline replay refused (%s). Verify inputs, pins, compiler and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
