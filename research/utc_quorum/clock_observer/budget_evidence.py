"""B5 source binding, causal wait validation and whole-run exposure accounting."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from verification.budget_trial import VERSION, SECONDS, WARM, design
from verification.transition_trial import Query
from .budget import Budget, BUDGET_NS, RATE_PPM
from .capture import encode, read, sha
from .cost_evidence import Arm, _counts, _snapshots
from .model import NS, Policy
from .native import _integer, _lifetime, _object, _require
from .polling import MARGIN, Schedule
from .transition_evidence import associate, post


@dataclass(frozen=True)
class Trace:
    arm: Arm
    events: list[Query]
    posts: list[int]
    deadlines: list[int]
    exposure: dict


def account(
    arm: Arm, limit: int = BUDGET_NS, ppm: int = RATE_PPM, *, verify: bool = True
) -> Trace:
    """Shadow the same budget on every actual observation sequence.

    Alternate limits never replace the deadlines used to collect the trial.
    Only the first pass verifies the original wait trace.
    """
    actual = Schedule(arm.name) if arm.name != "budget" else None
    model = Budget(limit, ppm)
    if verify and (limit, ppm) != (BUDGET_NS, RATE_PPM):
        raise ValueError("alternate budget cannot verify original waits")
    events: list[Query] = []
    posts: list[int] = []
    due: list[int] = []
    elapsed = supported = unavailable = breaches = clipped = limited = invalid = (
        worst
    ) = 0
    total = arm.native.complete
    rows = arm.native.rows
    last = total["start_ns"]
    next_slot = wait = 0
    for i, (group, row) in enumerate(zip(arm.before, rows, strict=True)):
        for j, q in enumerate([*group, post(row)]):
            native = j == len(group)
            first = row.reads[0][0] if native else q.begin
            if verify:
                while wait < len(arm.waits) and arm.waits[wait][0] < first:
                    begin, target, end, wall = arm.waits[wait]
                    _require(
                        last <= begin < target <= wall <= begin + NS // 4
                        and begin <= end <= first,
                        "wait overlaps observations",
                    )
                    expected = due[-1] if due and due[-1] < wall - MARGIN else wall
                    _require(
                        wall >= total["start_ns"] + next_slot * NS // 4
                        and expected == target,
                        "deadline inconsistent with observed history",
                    )
                    last = end
                    wait += 1
                _require(last <= first <= q.available, "invalid event chronology")
                if q.guard is None and not native:
                    _require(bool(due) and q.begin >= due[-1], "early rate query")
            step = model.observe(q, row if native else None)
            if posts:
                elapsed += step.elapsed
                supported += step.supported
                unavailable += step.unavailable
                breaches += int(step.breached)
                worst = max(worst, step.excess_ns or 0)
            if native:
                posts.append(len(events))
                invalid += int(model.used is None)
            if q.guard is None and not (native and i == len(rows) - 1):
                clipped += int(model.clipped)
                limited += int(model.limited)
            if actual is not None:
                actual.observe(
                    q.available, q.nominal, q.adjusted, not (q.error or q.disabled)
                )
                deadline = actual.due
            else:
                deadline = model.due
            if deadline is None:
                raise ValueError("missing rate deadline")
            due.append(deadline)
            events.append(q)
            last = q.available
        next_slot = row.slot + 1
    if verify:
        _require(wait == len(arm.waits), "unmatched waits")
    _require(
        0 < elapsed == rows[-1].available - rows[0].available
        and supported + unavailable <= elapsed,
        "incomplete exposure accounting",
    )
    stats = dict(
        budget_ns=limit,
        rate_ppm=ppm,
        elapsed_ns=elapsed,
        supported_ns=supported,
        unavailable_ns=unavailable,
        past_deadline_ns=elapsed - supported - unavailable,
        unsupported_ns=elapsed - supported,
        breaches=breaches,
        invalid_anchors=invalid,
        worst_excess_ns=worst,
        clipped=clipped,
        limited=limited,
    )
    return Trace(arm, events, posts, due, stats)


def load_run(path: Path, spec: dict, raw: bytes) -> Trace:
    receipt = _object(raw)
    _require(
        set(receipt)
        == {
            "index",
            "mode",
            "begin_ns",
            "start",
            "stop",
            "saved",
            "worker",
            "timing_sha256",
            "native_sha256",
        }
        and type(receipt["index"]) is int
        and receipt["index"] == spec["index"]
        and receipt["mode"] == spec["mode"]
        and _integer(receipt["begin_ns"]),
        "wrong receipt",
    )
    folder = path / "local"
    r = read(folder)
    done = r.complete
    p = r.plan
    # Bind the exact canonical bytes as well as the decoded fields. A
    # duplicate key can otherwise disappear during standard JSON parsing.
    rows = b"".join(
        encode(dict(observation=asdict(row), local=asdict(point), markers={}))
        for row, point in zip(r.rows, r.points, strict=True)
    )
    _require(
        sha(encode(done)) == receipt["native_sha256"]
        and (folder / "complete.json").read_bytes() == encode(done)
        and set(done)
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
        and set(p)
        == {
            "schema",
            "id",
            "created",
            "hashes",
            "label",
            "seconds",
            "period_ns",
            "count",
            "qpc_hz",
            "reads",
            "watch",
            "policy",
        }
        and sha(encode(p)) == done["plan_sha256"]
        and sha(rows) == done["observations_sha256"],
        "changed native receipt",
    )
    _require(
        p["label"] == spec["label"]
        and p["seconds"] == SECONDS
        and p["period_ns"] == NS // 4
        and p["reads"] == 7
        and p["count"] == 4 * SECONDS + 1
        and p["watch"] == []
        and not done["origins"]
        and encode(p["policy"]) == encode(asdict(Policy()))
        and isinstance(p["id"], str)
        and bool(p["id"]),
        "unsupported native plan",
    )
    _snapshots(receipt, done)
    _require(
        receipt["start"][0] >= receipt["begin_ns"] + WARM * NS
        and all(s.power == "ac" for s in r.rows),
        "power or warm-up mismatch",
    )
    _lifetime(
        receipt["worker"], spec["label"], receipt["begin_ns"], receipt["saved"][3]
    )
    with (path / "timing.json").open("rb") as stream:
        data = stream.read(6_000_001)
    _require(
        len(data) <= 6_000_000 and sha(data) == receipt["timing_sha256"],
        "timing digest",
    )
    obj = _object(data)
    _require(
        set(obj) == {"waits", "queries"}
        and isinstance(obj["waits"], list)
        and 0 < len(obj["waits"]) <= 14_000
        and all(_counts(w) for w in obj["waits"])
        and isinstance(obj["queries"], list)
        and 0 < len(obj["queries"]) <= 14_000
        and all(
            isinstance(q, dict) and set(q) == set(Query.__annotations__)
            for q in obj["queries"]
        ),
        "invalid timing layout",
    )
    groups = associate(
        r, b"".join(encode(q) for q in obj["queries"]), len(obj["queries"])
    )
    sizes = dict(
        timing=len(data), observations=(folder / "observations.jsonl").stat().st_size
    )
    return account(Arm(spec["mode"], r, groups, obj["waits"], receipt, sizes))


def load_trial(path: Path) -> list[Trace]:
    spec = design()
    plan = encode(spec)
    _require((path / "trial.json").read_bytes() == plan, "source or plan mismatch")
    folders = [path / f"run-{s['index']:02}" for s in spec["runs"]]
    receipts = [(p / "receipt.json").read_bytes() for p in folders]
    expected = encode(
        dict(
            schema=VERSION, trial_sha256=sha(plan), receipts=[sha(r) for r in receipts]
        )
    )
    _require(
        (path / "complete.json").read_bytes() == expected,
        "unfinished or changed series",
    )
    runs = []
    previous = -1
    for folder, item, raw in zip(folders, spec["runs"], receipts, strict=True):
        trace = load_run(folder, item, raw)
        receipt = trace.arm.receipt
        start, stop = _lifetime(
            receipt["worker"], item["label"], receipt["begin_ns"], receipt["saved"][3]
        )
        _require(start > previous, "order or overlap")
        previous = stop
        runs.append(trace)
    _require(
        len({t.arm.native.plan["id"] for t in runs}) == len(runs), "duplicate recording"
    )
    _require(
        len({t.arm.native.plan["qpc_hz"] for t in runs}) == 1, "different frequency"
    )
    return runs
