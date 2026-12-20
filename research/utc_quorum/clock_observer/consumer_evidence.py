"""Admission for B9. The existing B6 reader owns the v1 and adaptive checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from verification import compact as c, consumer_trial as trial, power_watch
from .budget_evidence import Trace
from .capture import encode, sha
from .model import Model, NS, Observation
from .native import _integer, _lifetime, _object, _require
from .placement_evidence import _bytes, load_run as read_v1
from .power import Reading, coverage, epochs


@dataclass(frozen=True)
class Run:
    trace: Trace
    calls: dict
    reasons: dict[int, str]


@dataclass(frozen=True)
class Series:
    runs: list[Run]
    power: list[Reading]
    seal: str
    build: dict


def time_ns(v: object) -> bool:
    return type(v) is int and 0 <= v < 2**64 and v % 100 == 0


def check_call(
    data: dict,
    assigned: list[str],
    start: int,
    end: int,
    row: Observation | None = None,
) -> None:
    fields = {
        "path",
        "variant",
        "begin",
        "dispatched",
        "ready",
        "audit",
        "raw",
        "result",
    }
    if row is not None:
        fields.add("slot")
        _require(_integer(data["slot"]) and data["slot"] == row.slot, "target identity")
    _require(
        set(data) == fields and [data["path"], data["variant"]] == assigned,
        "wrong call assignment",
    )
    n = c.VARIANTS.index(assigned[1])
    values = c.expand(data["raw"], n)
    rows = values[n:]
    _require(
        all(time_ns(data[k]) for k in ("begin", "dispatched", "ready", "audit"))
        and start <= data["begin"] <= values[0][0]
        and rows[-1][1] <= data["dispatched"] <= data["ready"] <= data["audit"] <= end,
        "invalid consumer chronology",
    )
    _require(
        encode(data["result"]) == encode(c.consume(data["begin"], c.choose(rows))),
        "consumer mismatch",
    )
    if row is not None:
        _require(tuple(rows) == row.reads, "archival mismatch")


def check_loop(data: dict, variant: str, start: int, end: int) -> None:
    _require(
        set(data) == {"begin", "end", "variant", "raw", "selected"}
        and data["variant"] == variant
        and time_ns(data["begin"])
        and time_ns(data["end"])
        and start <= data["begin"] <= data["end"] <= end
        and len(data["raw"]) == len(data["selected"]) == c.COUNT,
        "bad batch envelope",
    )
    n = c.VARIANTS.index(variant)
    last = data["begin"]
    for raw, selected in zip(data["raw"], data["selected"], strict=True):
        rows = c.expand(raw, n)
        _require(
            last <= rows[0][0]
            and rows[-1][1] <= data["end"]
            and encode(selected) == encode(c.choose(rows[n:])),
            "invalid batch item",
        )
        last = rows[-1][1]


@dataclass(frozen=True)
class Selected(Observation):
    """The stored envelope starts at first dispatch and encloses the chosen read."""

    selected_start: int

    @property
    def best(self) -> tuple[int, int, int]:
        _, end, wall = self.reads[0]
        return self.selected_start, end, wall


def reduced(row: Observation, choice: c.Choice) -> Observation:
    """Replace all archived triples with just the data emitted to the consumer."""
    _, first, start, end, wall = choice
    _require(first <= start <= end, "bad selected coordinates")
    return Selected(
        **(vars(row) | dict(reads=((first, end, wall),), selected_start=start))
    )


def load_run(
    path: Path, item: dict, data: bytes, samples: list[Reading], labels: list[int]
) -> Run:
    receipt = _object(data)
    calls = _bytes(path / "calls.json", 1_000_000)
    _require(sha(calls) == receipt.pop("calls_sha256"), "altered call sidecar")
    study = read_v1(
        path, {k: item[k] for k in ("index", "mode", "label")}, encode(receipt)
    )
    t = study.trace
    r = t.arm.receipt
    raw = _object(calls)
    _require(
        set(raw) == {"targets", "warmups", "loops"}
        and all(type(v) is list for v in raw.values()),
        "wrong consumer layout",
    )
    last = r["begin_ns"]
    for w, pair in zip(raw["warmups"], item["warmups"], strict=True):
        check_call(w, pair, last, r["start"][0])
        last = w["audit"]
    last = r["stop"][3]
    for loop, variant in zip(raw["loops"], item["loops"], strict=True):
        check_loop(loop, variant, last, r["saved"][0])
        last = loop["end"]
    reduced_model = Model()
    reasons = {i: "missing_slot" for i in range(4, 480, 5)}
    targets = iter(raw["targets"])
    native = t.arm.native
    for row, point, guards, witness in zip(
        native.rows, native.points, t.arm.before, study.witness, strict=True
    ):
        _require(
            all(time_ns(v) for triple in (*row.reads, witness) for v in triple),
            "off-grid v1 reading",
        )
        if row.slot % 5 != 4:
            choice = c.choose(list(row.reads))
            _require(
                point == reduced_model.push(reduced(row, choice)), "model parity error"
            )
            continue
        guard = guards[-1]
        target = next(targets, None)
        if not isinstance(target, dict) or guard.guard != row.slot:
            raise ValueError("missing assigned call or guard")
        check_call(
            target, item["targets"][row.slot // 5], guard.available, witness[0], row
        )
        compact = reduced(row, target["result"][:5])
        _require(point == reduced_model.push(compact), "consumer model parity error")
        if point.state != "tracking":
            reason = point.reason or point.state
        elif guard.rate is None or row.available - guard.available >= NS:
            reason = "bad_guard"
        elif not coverage(samples, labels, guard.begin, row.available):
            reason = "power_uncovered"
        else:
            reason = "eligible"
        reasons[row.slot] = reason
    _require(not list(targets), "extra call")
    return Run(t, raw, reasons)


def check_build(folder: Path, build: dict) -> None:
    _require(
        isinstance(build, dict)
        and set(build)
        == {
            "architecture",
            "compiler_version",
            "source_sha256",
            "compiler_sha256",
            "binary_sha256",
        }
        and build["architecture"] in ("win-arm64", "win-amd64", "win32")
        and _integer(build["compiler_version"])
        and build["compiler_version"] > 0
        and isinstance(build["compiler_sha256"], str)
        and bool(re.fullmatch("[0-9a-f]{64}", build["compiler_sha256"]))
        and build["source_sha256"] == sha(c.source())
        and build["binary_sha256"]
        == sha(_bytes(folder / "native/compact.dll", 2_000_000)),
        "B9 build mismatch",
    )


def load_trial(folder: Path) -> Series:
    header = _bytes(folder / "trial.json")
    meta = _object(header)
    build = meta["build"]
    check_build(folder, build)
    spec = trial.design(meta["trial_id"], build)
    _require(header == encode(spec), "changed consumer design, source or plan")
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
        and type(meta["qpc_hz"]) is int
        and meta["qpc_hz"] == c.HZ
        and meta["seconds"] == trial.MAX_WATCH
        and done["reason"] == "stop"
        and sha(_bytes(watch / "complete.json")) == power_seal,
        "wrong passive evidence",
    )
    previous = samples[0].battery_end
    labels = epochs(samples)
    runs = []
    for path, item, receipt in zip(paths, spec["runs"], receipts, strict=True):
        run = load_run(path, item, receipt, samples, labels)
        r = run.trace.arm.receipt
        begin, end = _lifetime(r["worker"], item["label"], r["begin_ns"], r["saved"][3])
        _require(
            begin > previous and end <= samples[-1].begin,
            "overlap or power observer lifetime",
        )
        _require(
            encode(run.trace.arm.native.plan["qpc_hz"]) == encode(meta["qpc_hz"]),
            "different counter frequency",
        )
        previous = end
        runs.append(run)
    _require(
        len({r.trace.arm.native.plan["id"] for r in runs}) == len(runs),
        "duplicate recording",
    )
    return Series(runs, samples, sha(expected), build)
