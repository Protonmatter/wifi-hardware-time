"""B4 matched predictions and measured policy cost. Reads verified private inputs only."""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import logging
import math
from pathlib import Path
import sys

from verification.cost_trial import design
from verification.transition_trial import Query
from .capture import Record, encode, sha, write_once
from .cost_evidence import Arm, load_trial
from .model import NS, SCALE, Observation
from .native import _rank
from .polling import MS, POLICIES, Schedule
from .transition_evidence import post
from .transitions import asof

VERSION = "wht/cost-comparison-v1"


def _compare(start: Observation, end: Observation, streams: dict[str, list[Query]]) -> dict:
    """Use the same two wall read positions in both error calculations."""
    result = {}
    values = []
    rates = []
    for name, events in streams.items():
        elapsed, rate = asof(start, events, end.q2)
        error = (end.best[2] - start.best[2] - elapsed) * SCALE
        width = start.ratio * start.half_fs + rate * end.half_fs
        result[name] = dict(
            residual_fs=round(error), low_fs=math.floor(error - width), high_fs=math.ceil(error + width)
        )
        values.append(error)
        rates.append(rate)
    a, b = values
    x, y = rates
    # A²-B²=(A-B)(A+B). Combine shared coefficients before taking their absolute values.
    diff = (a - b, abs(x - y) * end.half_fs)
    total = (a + b, 2 * start.ratio * start.half_fs + (x + y) * end.half_fs)
    midpoint = "smaller" if abs(b) < abs(a) else "larger" if abs(b) > abs(a) else "equal"
    if any(c == r == 0 for c, r in (diff, total)):
        bracket = "equal"
    elif all(abs(c) > r for c, r in (diff, total)):
        bracket = midpoint
    else:
        bracket = "unresolved"
    return dict(**result, midpoint=midpoint, bracket=bracket)


def _gaps(record: Record, groups: list[list[Query]], policy: str) -> tuple[list[bool], list[bool], list[int]]:
    """Distinguish lateness before a group from a stall between its guard and native query."""
    schedule = Schedule(policy)
    flags = []
    inside = []
    gaps = []
    for row, group in zip(record.rows, groups, strict=True):
        late = False
        for j, q in enumerate([*group, post(row)]):
            delayed = False
            if schedule.last is not None:
                gap = q.available - schedule.last
                gaps.append(gap)
                target = schedule.due if schedule.due is not None else schedule.last + NS // 4
                delayed = q.available > target + 15 * MS
                late |= delayed
            if j == len(group):
                inside.append(bool(group) and delayed)
            schedule.observe(q.available, q.nominal, q.adjusted, not (q.disabled or q.error))
        flags.append(late)
    return flags, inside, gaps


def score(record: Record, groups: list[list[Query]], policy: str) -> tuple[list[dict], list[int]]:
    """Score consecutive native seconds, preserving all refusals and both raw signs."""
    late, inside, gaps = _gaps(record, groups, policy)
    index = {r.slot: i for i, r in enumerate(record.rows)}
    blocks = []
    for second in range(record.plan["seconds"]):
        i = index.get(4 * second)
        entry = dict(second=second, reason="")
        blocks.append(entry)
        if i is None or index.get(4 * second + 4) != i + 4:
            entry["reason"] = "missing_slot"
            continue
        points = record.points[i : i + 5]
        rows = record.rows[i : i + 5]
        batches = groups[i : i + 5]
        if points[0].epoch != points[-1].epoch or any(p.state == "invalid" for p in points):
            entry["reason"] = "discontinuity"
        elif abs(rows[4].q2 - rows[0].q2 - 2 * NS) > NS // 10:
            entry["reason"] = "horizon"
        elif any(
            q.rate is None or q.available - q.begin > 5 * MS
            for k, (row, group) in enumerate(zip(rows, batches, strict=True))
            for q in [*(group if k else group[-1:]), post(row)]
        ):
            entry["reason"] = "invalid_query"
        elif policy != "base" and any(g[-1].rate != r.ratio for g, r in zip(batches, rows, strict=True)):
            entry["reason"] = "guard_disagreement"
        elif inside[i] or any(late[i + 1 : i + 5]):
            entry["reason"] = "query_gap"
        else:
            sparse = [post(r) for r in rows[1:4]]
            selected = [e for j in range(1, 5) for e in [*batches[j], post(rows[j])]][:-1]
            entry.update(_compare(rows[0], rows[-1], dict(sparse=sparse, selected=selected)))
    return blocks, gaps


def changes(record: Record, groups: list[list[Query]], policy: str) -> list[dict]:
    """The fast sightings bracket a reported ratio change, without timing its physical effect."""
    late, inside, _ = _gaps(record, groups, policy)
    observations = []
    for i, b in enumerate(record.rows[1:], 1):
        a = record.rows[i - 1]
        item = dict(slot=b.slot, status="stable")
        observations.append(item)
        if a.slot + 1 != b.slot or record.points[i].state != "tracking" or inside[i - 1] or late[i]:
            item["status"] = "gap"
            continue
        if policy == "base":
            item["status"] = "no_extra_change" if a.ratio != b.ratio else "no_extra_stable"
            continue
        queries = [groups[i - 1][-1], *groups[i]]
        if any(q.rate is None or q.available - q.begin > 5 * MS for q in [*queries, post(a), post(b)]):
            item["status"] = "invalid_query"
        elif queries[0].rate != a.ratio or queries[-1].rate != b.ratio:
            item["status"] = "guard_disagreement"
        else:
            switches = [(x, y) for x, y in zip(queries, queries[1:]) if x.rate != y.rate]
            if a.ratio == b.ratio and switches:
                item["status"] = "hidden_excursion"
            elif len(switches) > 1:
                item["status"] = "multiple"
            elif switches:
                old, new = switches[0]
                item.update(
                    status="simple",
                    width_ns=new.available - old.begin,
                    earlier_return_ns=b.available - new.available,
                )
    return observations


def scores(items: list[dict]) -> dict:
    usable = [v for v in items if not v["reason"]]
    result = dict(
        scheduled=len(items),
        eligible=len(usable),
        excluded=dict(Counter(b["reason"] for b in items if b["reason"])),
        midpoint=dict(Counter(b["midpoint"] for b in usable)),
        bracket=dict(Counter(b["bracket"] for b in usable)),
    )
    for lane in ("sparse", "selected"):
        values = [abs(v[lane]["residual_fs"]) for v in usable]
        low = [max(0, v[lane]["low_fs"], -v[lane]["high_fs"]) for v in usable]
        high = [max(-v[lane]["low_fs"], v[lane]["high_fs"]) for v in usable]
        result[lane] = dict(
            p95_fs=_rank(values),
            peak_fs=max(values, default=None),
            median_fs=_rank(values, 50),
            p95_range_fs=[_rank(low), _rank(high)],
        )
    return result


def _dist(values: list[int]) -> dict:
    return dict(median=_rank(values, 50), p95=_rank(values), peak=max(values, default=None))


def _timing(arm: Arm, gaps: list[int]) -> dict:
    a, b, c = (arm.receipt[k] for k in ("start", "stop", "saved"))
    rows = arm.native.rows
    start = arm.native.complete["start_ns"]
    return dict(
        elapsed_twice_ns=b[0] + b[3] - a[0] - a[3],
        cpu_ns=b[1] - a[1],
        cycles=b[2] - a[2],
        flush_cpu_ns=c[1] - b[1],
        flush_cycles=c[2] - b[2],
        observations=len(rows),
        missed=arm.native.plan["count"] - len(rows),
        extra=sum(map(len, arm.before)),
        waits=len(arm.waits),
        bytes_written=sum(arm.sizes.values()),
        sidecar_bytes=arm.sizes["timing"],
        read_ns=[r.best[1] - r.best[0] for r in rows],
        delay_ns=[r.available - r.best[0] for r in rows],
        late_ns=[r.reads[0][0] - start - r.slot * NS // 4 for r in rows],
        overshoot_ns=[max(0, end - deadline) for _, deadline, end, _ in arm.waits],
        gap_ns=gaps,
    )


def cost(values: list[dict]) -> dict:
    stats: dict = {}
    for field, value in values[0].items():
        if isinstance(value, list):
            stats[field] = _dist([v for x in values for v in x[field]])
        else:
            stats[field] = sum(x[field] for x in values)
    t = stats["elapsed_twice_ns"]
    stats.update(
        cycles_per_s=stats["cycles"] * 2 * NS / t,
        waits_per_s=stats["waits"] * 2 * NS / t,
        cpu_ms_per_min=stats["cpu_ns"] * 120_000 / t,
    )
    return stats


def _rate(cell: dict, key: str) -> F:
    return F(2 * NS * cell["cost"][key], cell["cost"]["elapsed_twice_ns"])


def classify(cells: dict) -> dict:
    """Compare pooled increments and elapsed time by exact cross products."""
    enough = all(x["covered"] for g in cells.values() for x in g.values())
    positive = all(_rate(g["ms5"], k) > 0 for g in cells.values() for k in ("cycles", "waits"))
    for group in cells.values():
        for name, cell in group.items():
            base, ref = group["base"], group["ms5"]
            s = cell["scores"]
            cell["benefit"] = (
                name != "base"
                and cell["covered"]
                and cell["lower_p95_runs"] >= 4
                and s["selected"]["p95_fs"] < s["sparse"]["p95_fs"]
                and s["selected"]["peak_fs"] <= s["sparse"]["peak_fs"]
            )
            cell["cost_ok"] = positive and all(
                2 * _rate(cell, k) <= _rate(ref, k) for k in ("cycles", "waits")
            )
            cell["no_more_misses"] = cell["cost"]["missed"] <= base["cost"]["missed"]
            for k in ("cycles", "waits"):
                cell[k + "_delta_per_s"] = float(_rate(cell, k) - _rate(base, k))
                cell[k + "_ratio_ms5"] = float(_rate(cell, k) / _rate(ref, k)) if _rate(ref, k) > 0 else None
    candidates = []
    if enough and positive:
        for name in POLICIES[1:]:
            if all(
                g[name]["benefit"] and g[name]["cost_ok"] and g[name]["no_more_misses"]
                for g in cells.values()
            ):
                candidates.append(name)

    def worst(name: str) -> F:
        return max(_rate(g[name], "cycles") / _rate(g["ms5"], "cycles") for g in cells.values())

    return dict(
        sufficient=enough and positive,
        coverage_ok=enough,
        reference_cost_available=positive,
        candidates=candidates,
        selected=min(candidates, key=worst) if candidates else None,
        ms5_benefit=enough and all(g["ms5"]["benefit"] for g in cells.values()),
    )


def replay(root: Path) -> dict:
    seal = sha((root / "complete.json").read_bytes())
    blocks = load_trial(root)
    arms: list[dict] = []
    charges = []
    workers = []
    for b in blocks:
        if b.worker:
            workers.append(
                dict(
                    block=b.index,
                    cpu_ns=b.worker["cpu_ns"],
                    elapsed_ns=b.worker["end_ns"] - b.worker["start_ns"],
                )
            )
        for pos, arm in enumerate(b.arms, 1):
            seconds, gaps = score(arm.native, arm.before, arm.name)
            events = changes(arm.native, arm.before, arm.name)
            measured = _timing(arm, gaps)
            charges.append(measured)
            arms.append(
                dict(
                    block=b.index,
                    label=b.label,
                    position=pos,
                    policy=arm.name,
                    seconds=seconds,
                    scores=scores(seconds),
                    changes=events,
                    cost=cost([measured]),
                )
            )
    cells: dict[str, dict] = {}
    for label in ("idle", "loaded"):
        cells[label] = {}
        for name in POLICIES:
            ids = [i for i, a in enumerate(arms) if a["label"] == label and a["policy"] == name]
            group = [arms[i] for i in ids]
            metrics = scores([s for a in group for s in a["seconds"]])
            valid = [a["scores"] for a in group]
            events = [item for a in group for item in a["changes"]]
            cells[label][name] = dict(
                scores=metrics,
                cost=cost([charges[i] for i in ids]),
                lower_p95_runs=sum(
                    v["eligible"] > 0 and v["selected"]["p95_fs"] < v["sparse"]["p95_fs"] for v in valid
                ),
                covered=len(ids) == 6
                and all(v["eligible"] >= 13 for v in valid)
                and metrics["eligible"] >= 86,
                changes=dict(Counter(e["status"] for e in events)),
                transition_ns=_dist([e["width_ns"] for e in events if e["status"] == "simple"]),
            )
    decision = classify(cells)
    if sha((root / "complete.json").read_bytes()) != seal:
        raise ValueError("recording changed")
    return dict(
        schema=VERSION,
        plan_sha256=design()["plan_sha256"],
        trial_sha256=seal,
        analysis_sha256={
            n: sha(Path(__file__).with_name(n).read_bytes())
            for n in ("cost.py", "cost_evidence.py", "transitions.py", "transition_evidence.py", "native.py")
        },
        arms=arms,
        workers=workers,
        cells=cells,
        decision=decision,
        campaign_pass=False,
        default_changed=False,
        utc_accuracy_ns=None,
        external_reference="unavailable",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = replay(args.trial)
        write_once(args.output, encode(result))
        sys.stdout.write(encode(result["decision"]).decode())
        return 0 if result["decision"]["sufficient"] else 3
    except FileExistsError:
        logging.error("Choose a new result file.")
    except (ValueError, TypeError, ArithmeticError, AttributeError, KeyError, IndexError, OSError) as exc:
        logging.error(
            "Cannot validate B4 input (%s). Inspect plan, completion and timing receipts.", type(exc).__name__
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
