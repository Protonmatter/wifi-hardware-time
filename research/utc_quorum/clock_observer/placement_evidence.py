"""Verify B6 raw evidence before splitting the estimation reads and the held-out read."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from pathlib import Path

from verification.placement_trial import READS, SECONDS, VERSION, WARM, design
from verification.transition_trial import Query
from .budget_evidence import Trace, account
from .capture import Record, encode, read, sha
from .cost_evidence import Arm, _counts, _snapshots
from .model import Model, NS, Policy
from .native import _integer, _lifetime, _object, _require
from .transition_evidence import associate

Triple = tuple[int, int, int]


@dataclass(frozen=True)
class Study:
    trace: Trace
    witness: list[Triple]


def _bytes(path: Path, limit: int = 64000) -> bytes:
    with path.open("rb") as f:
        data = f.read(limit + 1)
    _require(len(data) <= limit, "oversized B6 input")
    return data


def split(native: Record) -> tuple[Record, list[Triple]]:
    """The archived eight-read v1 points have no role in B6 estimators or epochs."""
    _require(
        all(len(row.reads) == READS for row in native.rows), "missing held-out reading"
    )
    rows = [replace(row, reads=row.reads[:-1]) for row in native.rows]
    model = Model()
    seven = Record(
        native.plan, native.complete, rows, [model.push(row) for row in rows]
    )
    return seven, [row.reads[-1] for row in native.rows]


def _native(folder: Path, receipt: dict) -> Record:
    for name, limit in (
        ("plan.json", 64000),
        ("complete.json", 64000),
        ("observations.jsonl", 2_000_000),
    ):
        _require((folder / name).stat().st_size <= limit, "oversized native input")
    raw = read(folder)
    plan, done = raw.plan, raw.complete
    _require(
        set(plan)
        == {
            "count",
            "created",
            "hashes",
            "id",
            "label",
            "period_ns",
            "policy",
            "qpc_hz",
            "reads",
            "schema",
            "seconds",
            "watch",
        }
        and plan["seconds"] == SECONDS
        and plan["count"] == 4 * SECONDS + 1
        and plan["reads"] == READS
        and plan["period_ns"] == NS // 4
        and plan["label"] == receipt["label"]
        and plan["watch"] == []
        and encode(plan["policy"]) == encode(asdict(Policy()))
        and isinstance(plan["id"], str)
        and bool(plan["id"])
        and isinstance(plan["created"], str)
        and sha(encode(plan)) == done["plan_sha256"],
        "wrong native plan",
    )
    rows = b"".join(
        encode(dict(observation=asdict(row), local=asdict(point), markers={}))
        for row, point in zip(raw.rows, raw.points, strict=True)
    )
    _require(
        set(done)
        == {
            "schema",
            "id",
            "plan_sha256",
            "observations_sha256",
            "start_ns",
            "end_ns",
            "origins",
            "summary",
        }
        and done["origins"] == {}
        and sha(rows) == done["observations_sha256"]
        and all(r.power == "ac" for r in raw.rows)
        and sha(encode(done)) == receipt["native_sha256"]
        and _bytes(folder / "complete.json") == encode(done),
        "native completion, power or observations",
    )
    return raw


def load_run(path: Path, item: dict, data: bytes) -> Study:
    r = _object(data)
    _require(
        set(r)
        == set(item)
        | {
            "begin_ns",
            "start",
            "stop",
            "saved",
            "worker",
            "native_sha256",
            "timing_sha256",
        }
        and encode({k: r[k] for k in item}) == encode(item)
        and _integer(r["begin_ns"]),
        "unexpected receipt",
    )
    raw = _native(path / "local", r)
    _snapshots(r, raw.complete)
    _require(r["start"][0] >= r["begin_ns"] + WARM * NS, "insufficient preconditioning")
    _lifetime(r["worker"], item["label"], r["begin_ns"], r["saved"][3])
    timing = _bytes(path / "timing.json", 6_000_000)
    _require(sha(timing) == r["timing_sha256"], "changed timing")
    t = _object(timing)
    _require(
        set(t) == {"queries", "waits"}
        and isinstance(t["waits"], list)
        and 0 < len(t["waits"]) <= 14_000
        and all(_counts(w) for w in t["waits"])
        and isinstance(t["queries"], list)
        and 0 < len(t["queries"]) <= 14_000
        and all(
            isinstance(q, dict) and set(q) == set(Query.__annotations__)
            for q in t["queries"]
        ),
        "invalid rate calls or waits",
    )
    groups = associate(
        raw, b"".join(encode(q) for q in t["queries"]), len(t["queries"])
    )
    seven, witness = split(raw)
    sizes = dict(
        timing=len(timing),
        observations=(path / "local" / "observations.jsonl").stat().st_size,
    )
    # Use B5's deterministic reconstruction of the adaptive schedule. Its
    # shadow budget does not select or reject a B6 prediction.
    trace = account(Arm(item["mode"], seven, groups, t["waits"], r, sizes))
    return Study(trace, witness)


def load_trial(folder: Path) -> list[Study]:
    spec = design()
    header = _bytes(folder / "trial.json")
    _require(header == encode(spec), "source or protocol mismatch")
    paths = [folder / f"run-{s['index']:02}" for s in spec["runs"]]
    receipts = [_bytes(p / "receipt.json") for p in paths]
    expected = encode(
        dict(
            schema=VERSION,
            trial_sha256=sha(header),
            receipts=[sha(r) for r in receipts],
        )
    )
    _require(
        _bytes(folder / "complete.json") == expected,
        "incomplete or changed recording series",
    )
    previous = -1
    studies = []
    for path, item, data in zip(paths, spec["runs"], receipts, strict=True):
        study = load_run(path, item, data)
        r = study.trace.arm.receipt
        begin, end = _lifetime(r["worker"], item["label"], r["begin_ns"], r["saved"][3])
        _require(begin > previous, "overlapping or reordered recordings")
        studies.append(study)
        previous = end
    _require(
        len({s.trace.arm.native.plan["id"] for s in studies}) == len(studies),
        "reused identity",
    )
    _require(
        len({s.trace.arm.native.plan["qpc_hz"] for s in studies}) == 1,
        "mixed QPC frequencies",
    )
    return studies
