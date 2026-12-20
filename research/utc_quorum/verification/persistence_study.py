"""B14.4A Windows-only development freeze and reserved historical validation."""

from __future__ import annotations

import argparse
from bisect import bisect_left
import inspect
import logging
from pathlib import Path
from typing import Sequence

from clock_observer import (
    application as app,
    consumer_evidence,
    model,
    persistence as p,
    persistence_series as ps,
    power,
    prelude_evidence,
    residual as r,
    residual_series as rs,
    stability,
)
from clock_observer.application import require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from verification import persistence_fixture as sim, stability_study as old

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.4A.md"
B9 = "49ffa9dfe6622d88fe9c5086a3d7407acc70fe962a11088b2d784af43effeddb"
B9_LABELS = ("idle", "loaded", "loaded", "idle", "idle", "loaded")
PRIOR = {
    "idle": "714a4c8b46aef7e8b0eaba546201fcb9be1024e71f8dc5093495ef4447a711ee",
    "loaded": "66a4b3fd9ce327c8fed1bc7e833122da4ff5883e1b5c88f7f9f3e82719f74345",
    "passive": "666f03113531659f7f309d37d260966ddcafcd1b30b8c0ecce320dc80bf6b955",
}


def metadata() -> dict:
    paths = [
        Path(__file__),
        *(
            Path(inspect.getfile(m))
            for m in (
                app,
                consumer_evidence,
                model,
                p,
                ps,
                power,
                prelude_evidence,
                r,
                rs,
                stability,
                old,
                sim,
            )
        ),
    ]
    return dict(
        schema="wht/windows-persistence-v1",
        plan_sha256=sha(PLAN.read_bytes()),
        sources={v.name: sha(v.read_bytes()) for v in paths},
        hypotheses=list(p.METHODS),
        eligible=list(p.CANDIDATES),
        guard_ns=r.START,
        cap_ns=app.CAP,
        nominal_ppm=app.PPM,
        change_guard=False,
        calibrated_rate_ppm=None,
        utc_error_ns=None,
        physical_reference_count=0,
        campaign_pass=False,
        limits="Windows wall movement against QPC. Incoming adjustment returns enter assisted reconstruction only. Conditional age is an offline stress test.",
    )


def desktop(b1: Path, label: str) -> rs.Series:
    rec = old.b1_record(b1 / label, label)
    labels = [v.epoch if v.state != "invalid" else 0 for v in rec.points]
    return rs.windows(rec.rows, labels, 40, rec.plan["count"], 40)


def passive(trial: Path, watch: Path) -> rs.Series:
    old.seal(trial, old.B8)
    old.seal(watch, old.PASSIVE)
    data = prelude_evidence.load_trial(trial, watch)
    w = data.watch
    require(data.seal == old.B8 and w.seal == old.PASSIVE, "B8 identity")
    jobs = [v.trace.arm.receipt["worker"] for v in data.runs]
    workers = [(v["start_ns"], v["end_ns"]) for v in jobs if v is not None]
    labels = []
    active = []
    for row, pt, status, epoch in zip(
        w.clock.rows, w.clock.points, w.samples, w.labels, strict=True
    ):
        tag = old.phase(row.reads[0][0], status.battery_end, workers)
        valid = (
            tag is not None
            and pt.state != "invalid"
            and epoch
            and row.power == ("ac" if status.line == 1 else "battery")
        )
        labels.append((pt.epoch, epoch, tag) if valid else None)
        active.append(bool(tag and tag % 2))
    return rs.windows(
        w.clock.rows,
        labels,
        4,
        w.clock.plan["count"],
        4,
        arrivals=[z.battery_end for z in w.samples],
        workers=active,
    )


def incident(s: rs.Series) -> dict:
    """A known B14.2 failure, excluded as an independent validation claim."""
    slot = 4220
    cut = ps.prepare(s)[slot]
    require(cut.switched and s.supports(slot, slot + 240), "changed B8 case")
    trajectory: list[dict] = []
    for h in range(5, 61, 5):
        target = s.span(slot, slot + 4 * h).signal
        scores = ps.compare(target, cut, 0)
        trajectory.append(
            dict(seconds=h, errors_ns={k: v.point for k, v in scores.items()})
        )
    if trajectory[-1]["errors_ns"]["adaptive"] != -105631:
        raise ArithmeticError("B14.2 case mismatch")
    return dict(slot=slot, confirmed=cut.confirmed, trajectory=trajectory)


def development(b1: Path, trial: Path, watch: Path) -> dict:
    header = metadata()
    rows = [
        dict(
            id="B1-" + label,
            seal=old.B1[label],
            **ps.run(desktop(b1, label), PRIOR[label]),
        )
        for label in ("idle", "loaded")
    ]
    monitor = passive(trial, watch)
    rows.append(
        dict(
            id="B8-passive",
            seal=old.B8,
            watch=old.PASSIVE,
            **ps.run(monitor, PRIOR["passive"]),
        )
    )
    gates = {lane: ps.screening(rows, lane) for lane in ps.LANES}
    selected = {k: ps.select(v) for k, v in gates.items()}
    result = dict(
        **header,
        kind="development",
        records=rows,
        case=incident(monitor),
        gates=gates,
        selected=selected,
        sufficient=not any(x["unsupported"] for x in gates.values()),
    )
    require(header == metadata(), "changed development sources")
    return result


def prior_power(
    row: model.Observation, states: Sequence[power.Reading], epochs: Sequence[int]
) -> int:
    """Require a prior completed power status. A following sample is unavailable."""
    require(len(states) == len(epochs), "power labels")
    t = row.reads[0][0]
    i = bisect_left(states, t, key=lambda x: x.battery_end) - 1
    if i < 0:
        return 0
    last = states[i]
    if (
        not epochs[i]
        or last.line not in (0, 1)
        or t - last.battery_end > power.MAX_GAP
        or row.power != ("ac" if last.line == 1 else "battery")
    ):
        return 0
    return epochs[i]


def reserved(folder: Path) -> list[dict]:
    old.seal(folder, B9)
    cohort = consumer_evidence.load_trial(folder)
    require(cohort.seal == B9 and len(cohort.runs) == len(B9_LABELS), "wrong B9 cohort")
    status = power.epochs(cohort.power)
    records = []
    for i, (run, label) in enumerate(zip(cohort.runs, B9_LABELS, strict=True), 1):
        native = run.trace.arm.native
        require(
            native.plan["label"] == label
            and native.plan["count"] == 481
            and native.plan["period_ns"] == model.NS // 4
            and all(len(v.reads) == 7 for v in native.rows),
            "B9 period or witness",
        )
        labels = []
        for row, pt in zip(native.rows, native.points, strict=True):
            epoch = prior_power(row, cohort.power, status)
            labels.append(
                (pt.epoch, epoch) if epoch and pt.state != "invalid" else None
            )
        line = rs.windows(native.rows, labels, 4, native.plan["count"], 4)
        records.append(dict(id=f"B9-{i}-{label}", **ps.run(line)))
    return records


def validated(choice: str, screen: dict) -> bool:
    return choice in p.CANDIDATES and bool(screen["methods"][choice]["qualifies"])


def validation(
    b1: Path, trial: Path, watch: Path, artifact: Path, folder: Path
) -> dict:
    raw = _bytes(artifact, 2_000_000)
    expected = development(b1, trial, watch)
    require(encode(expected) == raw, "development record must reproduce exactly")
    require(expected["sufficient"], "development support missing")
    choices = expected["selected"].copy()
    header = metadata()
    require(all(expected[k] == v for k, v in header.items()), "changed source binding")
    rows = reserved(folder)
    gates = {lane: ps.screening(rows, lane) for lane in ps.LANES}
    # Never call select on the held-out results.
    decision = {k: validated(choices[k], v) for k, v in gates.items()}
    require(
        header == metadata() and _bytes(artifact, 2_000_000) == raw,
        "validation inputs changed",
    )
    return dict(
        **header,
        kind="validation",
        development_sha256=sha(raw),
        seal=B9,
        selected=choices,
        records=rows,
        gates=gates,
        advance_local=decision,
        sufficient=not any(x["unsupported"] for x in gates.values()),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for mode in ("simulate", "develop", "validate"):
        group.add_argument("--" + mode, action="store_true")
    for key in ("b1", "trial", "watch", "development", "b9"):
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    base = (a.b1, a.trial, a.watch)
    hold = (a.development, a.b9)
    if (
        (a.simulate and any((*base, *hold)))
        or (not a.simulate and not all(base))
        or (a.validate and not all(hold))
        or (not a.validate and any(hold))
    ):
        parser.error(
            "use simulation alone, complete development inputs, or validation with development artifact and B9"
        )
    try:
        if a.simulate:
            result = dict(
                **metadata(), kind="synthetic", sufficient=True, controls=sim.controls()
            )
        elif a.validate:
            result = validation(*base, *hold)
        else:
            result = development(*base)
        write_once(a.output, encode(result))
        if not result["sufficient"]:
            logging.warning(
                "Coverage shortfall. Inspect gates and retain this diagnostic."
            )
            return 3
        return 0
    except ArithmeticError:
        logging.error("Persistence arithmetic or pinned reproduction failed.")
        return 1
    except (*ERRORS, RuntimeError) as exc:
        logging.error(
            "Study refused (%s). Check source identities, sealed inputs, development bytes and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
