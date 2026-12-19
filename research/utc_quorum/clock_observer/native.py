"""Offline B2.1 replay of counterbalanced native 4 and 10 Hz Windows observations."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
import logging
from pathlib import Path
import sys

from verification.native_trial import SECONDS, VERSION, WORKER_LIMIT, design

from .capture import Record, encode, read, sha, write_once
from .model import Model, NS, Policy

REPORT = "wht/native-comparison-v1"


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _integer(value: object) -> bool:
    return type(value) is int and value >= 0


def _object(data: bytes) -> dict:
    value = json.loads(data)
    if not isinstance(value, dict) or encode(value) != data:
        raise ValueError("expected canonical trial object")
    return value


def _block(record: Record, index: dict[int, int], hz: int, second: int) -> dict:
    first = second * hz
    i = index.get(first)
    if i is None or index.get(first + hz) != i + hz:
        return dict(second=second, reason="missing_slot")
    segment = record.points[i : i + hz + 1]
    if any(p.state == "invalid" for p in segment):
        return dict(second=second, reason="invalid_sample")
    if segment[-1].epoch != segment[0].epoch:
        return dict(second=second, reason="epoch_break")
    span2 = segment[-1].q2 - segment[0].q2
    if abs(span2 - 2 * NS) > NS // 10:
        return dict(second=second, reason="horizon")
    # Native slots already have unit stride. Restart only the integration
    # origin after checking the entire interval on the original timeline.
    rows = record.rows[i : i + hz + 1]
    m = Model()
    for j, row in enumerate(rows):
        point = m.push(row)
        if point.state != ("tracking" if j else "anchor"):
            return dict(second=second, reason="invalid_interval")
    return dict(
        second=second,
        reason=None,
        span_twice_ns=span2,
        residual_fs=point.residual_fs,
        low_fs=point.low_fs,
        high_fs=point.high_fs,
        rate_change=any(r.ratio != rows[0].ratio for r in rows[1:]),
    )


def blocks(record: Record, hz: int) -> list[dict]:
    """Use only verified native records. A missing shared endpoint excludes both adjacent seconds."""
    _require(hz in (4, 10), "unexpected rate")
    index = {sample.slot: i for i, sample in enumerate(record.rows)}
    return [_block(record, index, hz, k) for k in range(record.plan["seconds"])]


def _rank(numbers: list[int], percent: int = 95) -> int | None:
    if not numbers:
        return None
    return sorted(numbers)[(percent * len(numbers) - 1) // 100]


def scores(items: list[dict]) -> dict:
    valid = [item for item in items if not item["reason"]]
    values = [abs(b["residual_fs"]) for b in valid]
    low, high = [], []
    for b in valid:
        lft, rgt = b["low_fs"], b["high_fs"]
        low.append(0 if lft <= 0 <= rgt else min(abs(lft), abs(rgt)))
        high.append(max(abs(lft), abs(rgt)))
    return dict(
        scheduled=len(items),
        matched=len(valid),
        excluded=dict(Counter(b["reason"] for b in items if b["reason"])),
        changed=sum(b["rate_change"] for b in valid),
        median_abs_fs=_rank(values, 50),
        p95_abs_fs=_rank(values),
        peak_abs_fs=max(values, default=None),
        p95_range_fs=[_rank(low), _rank(high)],
    )


def judge(base: dict, candidate: dict, wins: list[bool], minimum: int) -> dict:
    """Four independent recording pairs per condition. Never pair individual seconds."""
    enough = len(wins) == 4 and minimum >= 57
    repeat = (
        enough
        and sum(wins) >= 3
        and candidate["p95_abs_fs"] < base["p95_abs_fs"]
        and candidate["peak_abs_fs"] <= base["peak_abs_fs"]
        and candidate["missed"] <= base["missed"]
    )
    return dict(
        sufficient=enough,
        minimum_seconds=minimum,
        pair_wins=sum(wins),
        repeatable=repeat,
        strict_read_advantage=repeat and candidate["p95_range_fs"][1] < base["p95_range_fs"][0],
    )


@dataclass(frozen=True)
class Arm:
    hz: int
    label: str
    record: Record
    cost_ns: int
    size: int
    seconds: list[dict]


def _arm(folder: Path, receipt: dict, label: str, hz: int) -> Arm:
    _require(
        set(receipt) == {"hz", "begin_ns", "end_ns", "cpu_ns", "completion_sha256"}
        and type(receipt["hz"]) is int
        and receipt["hz"] == hz,
        "wrong native rate or order",
    )
    _require(all(_integer(receipt[k]) for k in ("begin_ns", "end_ns", "cpu_ns")), "invalid acquisition times")
    complete = _object((folder / "complete.json").read_bytes())
    _require(sha(encode(complete)) == receipt["completion_sha256"], "inconsistent recording digest")
    r = read(folder)
    _require(encode(r.complete) == encode(complete), "recording changed during replay")
    p = r.plan
    _require(
        p["label"] == label
        and p["seconds"] == SECONDS
        and p["period_ns"] == NS // hz
        and p["count"] == hz * SECONDS + 1
        and p["reads"] == 7
        and p["watch"] == []
        and not complete["origins"]
        and encode(p["policy"]) == encode(asdict(Policy()))
        and isinstance(p["id"], str)
        and bool(p["id"]),
        "unexpected native recording design",
    )
    _require(
        _integer(complete["start_ns"])
        and _integer(complete["end_ns"])
        and receipt["begin_ns"] <= complete["start_ns"] < complete["end_ns"] <= receipt["end_ns"]
        and all(row.power == "ac" for row in r.rows),
        "invalid recording lifetime or power",
    )
    _require(all(a.q2 < b.q2 for a, b in zip(r.rows, r.rows[1:])), "counter reversal")
    return Arm(hz, label, r, receipt["cpu_ns"], (folder / "observations.jsonl").stat().st_size, blocks(r, hz))


def _lifetime(worker: dict | None, label: str, first: int, last: int) -> tuple[int, int]:
    if label == "idle":
        _require(worker is None, "unexpected load on desktop")
        return first, last
    if not isinstance(worker, dict):
        raise ValueError("missing worker")
    fields = {"start_ns", "end_ns", "cpu_ns", "batches"}
    _require(
        set(worker) == fields | {"reason"}
        and all(_integer(worker[k]) for k in fields)
        and worker["reason"] == "finished"
        and worker["cpu_ns"] > 0
        and worker["batches"] > 0
        and worker["start_ns"] <= first < last <= worker["end_ns"]
        and worker["end_ns"] - worker["start_ns"] <= WORKER_LIMIT * NS,
        "insufficient worker evidence",
    )
    return worker["start_ns"], worker["end_ns"]


def _summary(arms: list[Arm]) -> dict:
    points = [s for a in arms for s in a.record.rows]
    width = [s.best[1] - s.best[0] for s in points]
    delay = [s.available - s.best[0] for s in points]
    cpu = sum(a.cost_ns for a in arms)
    return dict(
        **scores([b for arm in arms for b in arm.seconds]),
        runs=len(arms),
        samples=len(points),
        missed=sum(a.record.plan["count"] - len(a.record.rows) for a in arms),
        epochs=sum(a.record.complete["summary"]["epochs"] for a in arms),
        capture_cpu_ns=cpu,
        cpu_ms_per_min=cpu / (len(arms) * 1_000_000),
        observation_bytes=sum(a.size for a in arms),
        bracket_ns=dict(median=_rank(width, 50), p95=_rank(width), peak=max(width)),
        availability_delay_ns=dict(median=_rank(delay, 50), p95=_rank(delay), peak=max(delay)),
    )


def replay(folder: Path) -> dict:
    """Verify the trial, recompute all raw observations, then compare distinct arms."""
    spec = design()
    plan = (folder / "trial.json").read_bytes()
    _require(plan == encode(spec), "trial plan or source mismatch")
    receipt_data = [(folder / f"pair-{p['index']:02}" / "receipt.json").read_bytes() for p in spec["pairs"]]
    expected = encode(
        dict(schema=VERSION, trial_sha256=sha(plan), receipt_sha256=[sha(s) for s in receipt_data])
    )
    _require((folder / "complete.json").read_bytes() == expected, "missing or inconsistent trial completion")
    all_arms: list[Arm] = []
    pairs: list[dict] = []
    previous = -1
    for p, data in zip(spec["pairs"], receipt_data, strict=True):
        name = f"pair-{p['index']:02}"
        receipt = _object(data)
        label = p["label"]
        _require(
            set(receipt) == {"index", "arms", "worker"}
            and type(receipt["index"]) is int
            and receipt["index"] == p["index"]
            and len(receipt["arms"]) == 2,
            "wrong pair or arm count",
        )
        first, last = receipt["arms"]
        arms = [
            _arm(folder / name / f"{hz}hz", r, label, hz)
            for hz, r in zip(p["rates"], receipt["arms"], strict=True)
        ]
        _require(first["end_ns"] < last["begin_ns"], "overlapping native arms")
        start, stop = _lifetime(receipt["worker"], label, first["begin_ns"], last["end_ns"])
        _require(previous < start, "overlapping or reordered pairs")
        previous = stop
        all_arms.extend(arms)
        summary = {str(a.hz): dict(**_summary([a]), blocks=a.seconds) for a in arms}
        four, ten = (summary[str(hz)]["p95_abs_fs"] for hz in (4, 10))
        worker = receipt["worker"]
        pairs.append(
            dict(
                index=p["index"],
                label=label,
                rates=p["rates"],
                arms=summary,
                p95_delta_fs=None if four is None or ten is None else ten - four,
                worker_cpu_ns=worker["cpu_ns"] if worker else None,
                worker_elapsed_ns=stop - start if worker else None,
            )
        )
    _require(len({a.record.plan["id"] for a in all_arms}) == len(all_arms), "duplicate recording")
    _require(len({a.record.plan["qpc_hz"] for a in all_arms}) == 1, "counter frequency changed")
    groups, decisions = {}, {}
    for label in ("idle", "loaded"):
        group = {
            str(hz): _summary([a for a in all_arms if a.label == label and a.hz == hz]) for hz in (4, 10)
        }
        subset = [pair for pair in pairs if pair["label"] == label]
        wins = [p["p95_delta_fs"] is not None and p["p95_delta_fs"] < 0 for p in subset]
        minimum = min(arm["matched"] for p in subset for arm in p["arms"].values())
        groups[label] = group
        decisions[label] = judge(group["4"], group["10"], wins, minimum)
    decision = {
        k: all(d[k] for d in decisions.values())
        for k in ("sufficient", "repeatable", "strict_read_advantage")
    }
    return dict(
        schema=REPORT,
        campaign_pass=False,
        utc_accuracy_ns=None,
        default_changed=False,
        analysis_sha256=sha(Path(__file__).read_bytes()),
        trial_completion_sha256=sha(expected),
        plan_sha256=spec["plan_sha256"],
        runner_sha256=spec["runner_sha256"],
        qpc_hz=all_arms[0].record.plan["qpc_hz"],
        groups=groups,
        by_workload=decisions,
        pairs=pairs,
        decision=decision,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", required=True, type=Path, help="fresh private result file")
    args = parser.parse_args()
    try:
        result = replay(args.trial)
        write_once(args.output, encode(result))
        sys.stdout.write(encode(result["decision"]).decode())
    except FileExistsError:
        logging.error("Choose a fresh output path.")
        return 2
    except (OSError, KeyError, ValueError, TypeError, AttributeError, ArithmeticError, IndexError) as exc:
        logging.error(
            "Native replay refused (%s). Verify the trial, receipt and source digests.", type(exc).__name__
        )
        return 2
    return 0 if result["decision"]["sufficient"] else 3


if __name__ == "__main__":
    sys.exit(main())
