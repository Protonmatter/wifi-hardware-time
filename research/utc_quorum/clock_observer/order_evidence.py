"""Load a sealed B7 trial and separate the declared witness before analysis."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from verification import order_trial as trial, power_watch
from .budget_evidence import Trace
from .capture import encode, sha
from .model import Model, Observation
from .native import _lifetime, _object, _require
from .placement_evidence import _bytes, load_run as read_native
from .polling import MS
from .power import Reading, epochs


@dataclass(frozen=True)
class Run:
    trace: Trace
    raw: list[Observation]
    targets: list[list[int]]


@dataclass(frozen=True)
class Series:
    runs: list[Run]
    power: list[Reading]
    epochs: list[int]
    seal: str
    power_seal: str


def project(rows: list[Observation], targets: list[list[int]]) -> list[Observation]:
    result = []
    for row in rows:
        _require(len(row.reads) == 8, "need eight reads")
        index = 7
        if row.slot % 5 == 4:
            gap, position = targets[row.slot // 5]
            index = position - 1
            if gap:
                _require(
                    all(b[0] - a[1] >= MS for a, b in zip(row.reads, row.reads[1:])),
                    "short spaced gap",
                )
        reads = row.reads[:index] + row.reads[index + 1 :]
        result.append(replace(row, reads=reads))
    return result


def load_run(path: Path, item: dict, data: bytes) -> Run:
    # B6 checks every archived eight-read point, the raw guard and wait order,
    # all hashes, AC and the worker. Its first-seven estimates are discarded.
    initial = read_native(path, {k: item[k] for k in ("index", "mode", "label")}, data)
    t = initial.trace
    base = t.arm.native
    raw = [
        replace(r, reads=(*r.reads, z))
        for r, z in zip(base.rows, initial.witness, strict=True)
    ]
    seven = project(raw, item["targets"])
    model = Model()
    native = replace(base, rows=seven, points=[model.push(s) for s in seven])
    return Run(replace(t, arm=replace(t.arm, native=native)), raw, item["targets"])


def load_trial(folder: Path) -> Series:
    header = _bytes(folder / "trial.json")
    spec = trial.design(_object(header)["trial_id"])
    _require(header == encode(spec), "changed order, source or plan")
    paths = [folder / f"run-{item['index']:02}" for item in spec["runs"]]
    receipts = [_bytes(p / "receipt.json") for p in paths]
    watch = folder / "power"
    power_seal = sha(_bytes(watch / "complete.json"))
    expected = encode(
        dict(
            schema=trial.VERSION,
            trial_sha256=sha(header),
            receipts=[sha(r) for r in receipts],
            power_sha256=power_seal,
        )
    )
    _require(
        _bytes(folder / "complete.json") == expected, "unfinished or changed series"
    )
    meta, done, samples = power_watch.read(watch)
    _require(
        meta["trial_sha256"] == sha(header)
        and meta["seconds"] == trial.MAX_WATCH
        and done["reason"] == "stop"
        and sha(_bytes(watch / "complete.json")) == power_seal,
        "wrong passive evidence",
    )
    previous = samples[0].battery_end
    runs = []
    for path, item, receipt in zip(paths, spec["runs"], receipts, strict=True):
        run = load_run(path, item, receipt)
        r = run.trace.arm.receipt
        begin, end = _lifetime(r["worker"], item["label"], r["begin_ns"], r["saved"][3])
        _require(
            begin > previous and end <= samples[-1].begin,
            "overlap or power observer lifetime",
        )
        _require(
            run.trace.arm.native.plan["qpc_hz"] == meta["qpc_hz"],
            "different counter frequency",
        )
        previous = end
        runs.append(run)
    _require(
        len({r.trace.arm.native.plan["id"] for r in runs}) == len(runs),
        "duplicate recording",
    )
    return Series(runs, samples, epochs(samples), sha(expected), power_seal)
