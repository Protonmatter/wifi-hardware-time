"""B8 admission. Verify both producers and the original v1 points before projection."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
import re

from verification import burst, passive_clock, prelude_trial as trial
from verification.transition_trial import Query
from .budget_evidence import Trace, account
from .capture import encode, sha
from .cost_evidence import Arm, _counts, _snapshots
from .model import Model, Observation, NS
from .native import _integer, _lifetime, _object, _require
from .placement_evidence import _bytes, _native
from .transition_evidence import associate


@dataclass(frozen=True)
class Run:
    trace: Trace
    raw: list[Observation]
    batches: dict[int, dict]
    targets: list[list[str]]


@dataclass(frozen=True)
class Series:
    runs: list[Run]
    watch: passive_clock.Watch
    seal: str


def check_batch(
    row: Observation, guard: Query, data: dict, assigned: list[str]
) -> None:
    path, key = assigned
    n, _, counter = burst.resolve(key)
    _require(
        isinstance(data, dict)
        and set(data) == {"slot", "path", "variant", "begin", "end", "preliminary"}
        and _integer(data["slot"])
        and data["slot"] == row.slot
        and [data["path"], data["variant"]] == [path, key]
        and _integer(data["begin"])
        and _integer(data["end"])
        and isinstance(data["preliminary"], list)
        and len(data["preliminary"]) == n,
        "wrong preliminary assignment",
    )
    _require(
        guard.guard == row.slot
        and guard.available <= data["begin"] <= row.reads[0][0]
        and row.reads[6][1] <= data["end"] <= row.reads[7][0],
        "burst outside caller",
    )
    last = data["begin"]
    for triple in data["preliminary"]:
        _require(
            isinstance(triple, list)
            and len(triple) == 3
            and all(_integer(v) and v < 2**64 for v in triple),
            "preliminary fields",
        )
        x, y, w = triple
        _require(
            last <= x <= y <= row.reads[0][0]
            and (x <= w <= y if counter else (w > 0 and w % 100 == 0)),
            "preliminary type or chronology",
        )
        last = y


def load_run(path: Path, item: dict, data: bytes) -> Run:
    r = _object(data)
    expected = {k: item[k] for k in ("index", "label", "mode")}
    _require(
        set(r)
        == set(expected)
        | {
            "begin_ns",
            "start",
            "stop",
            "saved",
            "worker",
            "timing_sha256",
            "native_sha256",
        }
        and encode({k: r[k] for k in expected}) == encode(expected)
        and _integer(r["begin_ns"]),
        "run identity",
    )
    native = _native(path / "local", r)
    _snapshots(r, native.complete)
    _require(r["start"][0] >= r["begin_ns"] + trial.WARM * NS, "short warm-up")
    _lifetime(r["worker"], r["label"], r["begin_ns"], r["saved"][3])
    timing = _bytes(path / "timing.json", 6_000_000)
    _require(sha(timing) == r["timing_sha256"], "changed sidecar")
    info = _object(timing)
    _require(
        set(info) == {"waits", "queries", "bursts"}
        and all(isinstance(v, list) for v in info.values())
        and 0 < len(info["waits"]) <= 14000
        and all(_counts(w) for w in info["waits"])
        and 0 < len(info["queries"]) <= 14000
        and all(
            isinstance(q, dict) and set(q) == set(Query.__annotations__)
            for q in info["queries"]
        ),
        "invalid timing layout",
    )
    groups = associate(
        native, b"".join(encode(q) for q in info["queries"]), len(info["queries"])
    )
    sizes = dict(
        timing=len(timing),
        observations=(path / "local/observations.jsonl").stat().st_size,
    )
    t = account(Arm("adaptive", native, groups, info["waits"], r, sizes))
    scored = [
        (s, g[-1]) for s, g in zip(native.rows, groups, strict=True) if s.slot % 5 == 4
    ]
    batches = {}
    for (s, guard), b in zip(scored, info["bursts"], strict=True):
        check_batch(s, guard, b, item["targets"][s.slot // 5])
        batches[s.slot] = b
    # Exclude first target, otherwise exclude archival read eight.
    rows = [
        replace(s, reads=s.reads[1:] if s.slot % 5 == 4 else s.reads[:7])
        for s in native.rows
    ]
    model = Model()
    analysis = replace(native, rows=rows, points=[model.push(s) for s in rows])
    return Run(
        replace(t, arm=replace(t.arm, native=analysis)),
        native.rows,
        batches,
        item["targets"],
    )


def load_trial(folder: Path, monitor: Path) -> Series:
    watch = passive_clock.load(monitor)
    link = watch.done["link"]
    header = _bytes(folder / "trial.json")
    meta = _object(header)
    _require(
        link is not None
        and watch.header["seconds"] == passive_clock.DURATION
        and link["trial_sha256"] == sha(header),
        "unwitnessed or mismatched trial",
    )
    build = meta["build"]
    # Evidence binaries are hashed as opaque data. No replay path loads them.
    _require(
        isinstance(build, dict)
        and set(build)
        == {
            "architecture",
            "compiler_version",
            "binary_sha256",
            "source_sha256",
            "compiler_sha256",
        }
        and build["architecture"] in ("win-arm64", "win-amd64", "win32")
        and _integer(build["compiler_version"])
        and build["compiler_version"] > 0
        and isinstance(build["compiler_sha256"], str)
        and bool(re.fullmatch("[0-9a-f]{64}", build["compiler_sha256"]))
        and build["source_sha256"] == sha(burst.source())
        and build["binary_sha256"]
        == sha(_bytes(folder / "native" / "burst.dll", 2_000_000)),
        "build binding",
    )
    expected = trial.design(meta["id"], sha(encode(watch.header)), build)
    _require(encode(expected) == header, "wrong schedule or source")
    paths = [folder / f"run-{r['index']:02}" for r in expected["runs"]]
    receipts = [_bytes(p / "receipt.json") for p in paths]
    done = encode(
        dict(
            schema=trial.VERSION,
            trial_sha256=sha(header),
            ack_sha256=sha(encode(link)),
            receipts=[sha(v) for v in receipts],
        )
    )
    _require(done == _bytes(folder / "complete.json"), "unsealed trial")
    previous = link["end"]
    runs = []
    for p, item, data in zip(paths, expected["runs"], receipts, strict=True):
        run = load_run(p, item, data)
        r = run.trace.arm.receipt
        begin, end = _lifetime(r["worker"], item["label"], r["begin_ns"], r["saved"][3])
        _require(
            previous < begin < end <= watch.samples[-1].begin
            and run.trace.arm.native.plan["qpc_hz"] == watch.header["qpc_hz"],
            "run overlap or clock mismatch",
        )
        previous = end
        runs.append(run)
    _require(
        len({v.trace.arm.native.plan["id"] for v in runs}) == len(runs),
        "duplicate recording",
    )
    return Series(runs, watch, sha(done))
