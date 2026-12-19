"""Strict binding and chronological validation for B4 observation costs."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from verification.cost_trial import MAX_EVENTS, SECONDS, VERSION, WARM, design
from verification.transition_trial import Query
from .capture import Record, encode, read, sha
from .model import NS, Policy
from .native import _integer, _lifetime, _object, _require
from .polling import Schedule
from .transition_evidence import associate, post


@dataclass(frozen=True)
class Arm:
    name: str
    native: Record
    before: list[list[Query]]
    waits: list[list[int]]
    receipt: dict
    sizes: dict[str, int]


@dataclass(frozen=True)
class Block:
    index: int
    label: str
    arms: list[Arm]
    worker: dict | None


def _counts(row: object) -> bool:
    return isinstance(row, list) and len(row) == 4 and all(_integer(x) and x < 2**64 for x in row)


def _snapshots(receipt: dict, done: dict) -> None:
    start, stop, saved = (receipt[k] for k in ("start", "stop", "saved"))
    _require(all(_counts(row) and row[0] <= row[3] for row in (start, stop, saved)), "invalid cost snapshot")
    _require(
        all(a[j] <= b[j] for a, b in ((start, stop), (stop, saved)) for j in (1, 2)),
        "CPU or cycle count reversed",
    )
    _require(
        _integer(done["start_ns"])
        and _integer(done["end_ns"])
        and start[3] <= done["start_ns"] < done["end_ns"] <= stop[0]
        and stop[3] <= saved[0],
        "counter snapshots do not enclose the capture",
    )


def validate_waits(arm: Arm) -> None:
    """Walk observed calls in order, computing deadlines from returns already available."""
    done = arm.native.complete
    last = done["start_ns"]
    next_slot = 0
    wait = 0
    schedule = Schedule(arm.name)
    _require(0 < len(arm.waits) <= MAX_EVENTS and all(_counts(w) for w in arm.waits), "invalid waits")
    for group, obs in zip(arm.before, arm.native.rows, strict=True):
        for j, q in enumerate([*group, post(obs)]):
            # Post belongs to the same atomic native group as its seven wall reads.
            native = j == len(group)
            first = obs.reads[0][0] if native else q.begin
            while wait < len(arm.waits) and arm.waits[wait][0] < first:
                begin, due, end, wall = arm.waits[wait]
                _require(
                    last <= begin < due <= wall <= begin + NS // 4 and begin <= end <= first,
                    "overlapping or invalid wait",
                )
                _require(
                    wall >= done["start_ns"] + next_slot * (NS // 4) and schedule.target(wall) == due,
                    "wait deadline differs from policy",
                )
                last = end
                wait += 1
            _require(last <= first <= q.available, "overlapping reads")
            if not native and q.guard is None:
                _require(schedule.due is not None and schedule.due <= q.begin, "early periodic query")
            schedule.observe(q.available, q.nominal, q.adjusted, not (q.disabled or q.error))
            last = q.available
        next_slot = obs.slot + 1
    _require(wait == len(arm.waits), "unmatched wait")


def load_arm(path: Path, name: str, label: str, receipt: dict) -> Arm:
    _require(
        set(receipt) == {"policy", "start", "stop", "saved", "timing_sha256", "native_sha256"}
        and receipt["policy"] == name,
        "wrong policy or receipt",
    )
    folder = path / "local"
    native = read(folder)
    done = native.complete
    _require(
        sha(encode(done)) == receipt["native_sha256"]
        and (folder / "complete.json").read_bytes() == encode(done),
        "native digest mismatch",
    )
    p = native.plan
    _require(
        p["label"] == label
        and p["seconds"] == SECONDS
        and p["period_ns"] == NS // 4
        and p["count"] == 4 * SECONDS + 1
        and p["reads"] == 7
        and p["watch"] == []
        and not done["origins"]
        and encode(p["policy"]) == encode(asdict(Policy()))
        and isinstance(p["id"], str)
        and bool(p["id"]),
        "unsupported native design",
    )
    _require(
        all(s.power == "ac" for s in native.rows)
        and all(a.available <= b.reads[0][0] and a.q2 < b.q2 for a, b in zip(native.rows, native.rows[1:])),
        "power or native continuity",
    )
    _snapshots(receipt, done)
    trace = path / "timing.json"
    _require(trace.stat().st_size <= 4_000_000, "oversized timing record")
    raw = trace.read_bytes()
    _require(sha(raw) == receipt["timing_sha256"], "timing digest mismatch")
    obj = _object(raw)
    _require(
        set(obj) == {"queries", "waits"}
        and isinstance(obj["queries"], list)
        and isinstance(obj["waits"], list)
        and len(obj["queries"]) <= MAX_EVENTS,
        "wrong timing layout",
    )
    queries = obj["queries"]
    if name == "base":
        _require(not queries, "baseline has extra queries")
        groups: list[list[Query]] = [[] for _ in native.rows]
    else:
        _require(
            all(isinstance(e, dict) and set(e) == set(Query.__annotations__) for e in queries),
            "auxiliary query columns",
        )
        groups = associate(native, b"".join(encode(e) for e in queries), len(queries))
    sizes = dict(observations=(folder / "observations.jsonl").stat().st_size, timing=len(raw))
    arm = Arm(name, native, groups, obj["waits"], receipt, sizes)
    validate_waits(arm)
    return arm


def load_block(path: Path, spec: dict, data: bytes) -> Block:
    detail = _object(data)
    _require(
        set(detail) == {"index", "begin_ns", "end_ns", "worker", "arms"}
        and type(detail["index"]) is int
        and detail["index"] == spec["index"]
        and _integer(detail["begin_ns"])
        and _integer(detail["end_ns"])
        and isinstance(detail["arms"], list)
        and len(detail["arms"]) == len(spec["order"]),
        "invalid block",
    )
    _lifetime(detail["worker"], spec["label"], detail["begin_ns"], detail["end_ns"])
    boundary = detail["begin_ns"] + WARM * NS
    arms = []
    for name, r in zip(spec["order"], detail["arms"], strict=True):
        arm = load_arm(path / name, name, spec["label"], r)
        _require(boundary <= r["start"][0], "arm order or preconditioning")
        boundary = r["saved"][3]
        arms.append(arm)
    _require(boundary <= detail["end_ns"], "block end precedes last saved sidecar")
    return Block(spec["index"], spec["label"], arms, detail["worker"])


def load_trial(folder: Path) -> list[Block]:
    spec = design()
    plan = encode(spec)
    _require((folder / "trial.json").read_bytes() == plan, "design or source changed")
    paths = [folder / f"block-{s['index']:02}" for s in spec["blocks"]]
    data = [(p / "receipt.json").read_bytes() for p in paths]
    expected = encode(dict(schema=VERSION, trial_sha256=sha(plan), receipts=[sha(s) for s in data]))
    _require((folder / "complete.json").read_bytes() == expected, "incomplete or altered trial")
    previous = -1
    blocks = []
    for path, b, raw in zip(paths, spec["blocks"], data, strict=True):
        block = load_block(path, b, raw)
        d = _object(raw)
        start, stop = _lifetime(block.worker, block.label, d["begin_ns"], d["end_ns"])
        _require(start > previous, "overlapping blocks")
        previous = stop
        blocks.append(block)
    plans = [arm.native.plan for block in blocks for arm in block.arms]
    _require(len({p["id"] for p in plans}) == len(plans), "duplicate native recording")
    _require(len({p["qpc_hz"] for p in plans}) == 1, "counter frequency mismatch")
    return blocks
