"""Strict B3 input binding and chronological association of native and extra queries."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from verification.transition_trial import Query, SECONDS, VERSION, design

from .capture import Record, encode, read, sha
from .model import NS, Observation, Policy
from .native import _integer, _lifetime, _object, _require


@dataclass(frozen=True)
class Series:
    record: Record
    # Extra queries after the previous group and before this group's reads.
    before: list[list[Query]]
    receipt: dict


def post(row: Observation) -> Query:
    return Query(row.begin, row.available, row.adjusted, row.nominal, row.disabled, row.error)


def associate(record: Record, data: bytes, count: int) -> list[list[Query]]:
    _require(type(count) is int and 0 < count <= 14_000 and len(data) <= 4_000_000, "unsupported query count")
    chunks = data.splitlines(keepends=True)
    _require(len(chunks) == count, "query count differs")
    groups: list[list[Query]] = []
    pending: list[Query] = []
    last = record.complete["start_ns"]
    for line in chunks:
        q = Query(**_object(line))
        _require(
            all(_integer(k) and k < 2**64 for k in (q.begin, q.available, q.adjusted, q.nominal, q.error))
            and type(q.disabled) is bool
            and last <= q.begin <= q.available <= record.complete["end_ns"],
            "invalid auxiliary query",
        )
        pending.append(q)
        last = q.available
        if q.guard is not None:
            _require(len(groups) < len(record.rows), "surplus read guard")
            row = record.rows[len(groups)]
            _require(
                type(q.guard) is int and q.guard == row.slot and last <= row.reads[0][0],
                "incorrect read guard",
            )
            groups.append(pending)
            pending = []
            last = row.available
    _require(len(groups) == len(record.rows) and not pending, "incomplete query chronology")
    return groups


def _load(path: Path, spec: dict, receipt: dict) -> Series:
    _require(
        set(receipt) == {"index", "begin_ns", "query_sha256", "queries", "native_sha256", "cpu_ns", "worker"}
        and type(receipt["index"]) is int
        and receipt["index"] == spec["index"]
        and _integer(receipt["begin_ns"])
        and _integer(receipt["cpu_ns"]),
        "wrong receipt",
    )
    folder = path / "local"
    record = read(folder)
    done = record.complete
    p = record.plan
    _require(
        sha(encode(done)) == receipt["native_sha256"]
        and (folder / "complete.json").read_bytes() == encode(done),
        "changed native completion",
    )
    _require(
        p["label"] == spec["label"]
        and p["seconds"] == SECONDS
        and p["period_ns"] == NS // 4
        and p["count"] == 4 * SECONDS + 1
        and p["reads"] == 7
        and p["watch"] == []
        and not done["origins"]
        and isinstance(p["id"], str)
        and bool(p["id"])
        and encode(p["policy"]) == encode(asdict(Policy())),
        "invalid native configuration",
    )
    _require(
        _integer(done["start_ns"])
        and _integer(done["end_ns"])
        and done["start_ns"] >= receipt["begin_ns"] + spec["warm_s"] * NS
        and all(r.power == "ac" for r in record.rows)
        and all(a.q2 < b.q2 for a, b in zip(record.rows, record.rows[1:])),
        "invalid conditioning or continuity",
    )
    data = (path / "queries.jsonl").read_bytes()
    _require(sha(data) == receipt["query_sha256"], "sidecar changed")
    return Series(record, associate(record, data, receipt["queries"]), receipt)


def load_trial(folder: Path) -> list[Series]:
    plan = design()
    header = encode(plan)
    _require((folder / "trial.json").read_bytes() == header, "wrong trial, plan or sources")
    paths = [folder / f"run-{s['index']:02}" for s in plan["runs"]]
    receipts = [(path / "receipt.json").read_bytes() for path in paths]
    expected = encode(dict(schema=VERSION, trial_sha256=sha(header), receipts=[sha(r) for r in receipts]))
    _require((folder / "complete.json").read_bytes() == expected, "incomplete or changed trial")
    previous = -1
    records = []
    for path, spec, raw in zip(paths, plan["runs"], receipts, strict=True):
        receipt = _object(raw)
        series = _load(path, spec, receipt)
        start, end = _lifetime(
            receipt["worker"], spec["label"], receipt["begin_ns"], series.record.complete["end_ns"]
        )
        _require(start > previous, "overlapping sessions")
        previous = end
        records.append(series)
    _require(len({r.record.plan["qpc_hz"] for r in records}) == 1, "counter frequency changed")
    _require(len({r.record.plan["id"] for r in records}) == len(records), "duplicate recording")
    return records
