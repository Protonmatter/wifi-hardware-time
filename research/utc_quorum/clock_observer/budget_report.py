"""B5.1 offline scoring. Never supplies an NTP vote, production bound or actuator."""

from __future__ import annotations

from fractions import Fraction as F
import argparse
import logging
import math
from pathlib import Path
import sys

from verification.budget_trial import POLICIES, design
from .budget import ALLOW_NS, BUDGET_NS, RATE_PPM, placement, usable
from .budget_evidence import Trace, account, load_trial
from .capture import encode, sha, write_once
from .cost import _compare, _timing, cost, scores
from .model import NS, SCALE, Observation
from .native import _rank
from .polling import MS
from .transitions import asof

VERSION = "wht/budget-report-v1"
SCENARIOS = tuple((b, r) for b in (1000, 5000, 10000) for r in (50, 100))


def _key(limit: int, rate: int) -> str:
    return f"{limit}ns-{rate}ppm"


def _placement_error(a: Observation, b: Observation, error: F, eps: int) -> dict | None:
    """Target minus predicted wall ns, with the same rate history and different anchors."""
    result = {}
    for single, lane in ((False, "intersection"), (True, "single")):
        x = placement(a, eps, single=single)
        y = placement(b, eps, single=single)
        if x is None or y is None:
            return None
        lo = (error + y[0] - x[1]) * SCALE
        hi = (error + y[1] - x[0]) * SCALE
        result[lane] = dict(low_fs=math.floor(lo), high_fs=math.ceil(hi), mid_fs=round((lo + hi) / 2))
    return result


def score(trace: Trace) -> list[dict]:
    r = trace.arm.native
    positions = {row.slot: i for i, row in enumerate(r.rows)}
    seconds: list[dict] = []
    for k in range(r.plan["seconds"]):
        out: dict = dict(second=k, reason="")
        seconds.append(out)
        i = positions.get(4 * k)
        if i is None or positions.get(4 * k + 4) != i + 4:
            out["reason"] = "missing_slot"
            continue
        rows = r.rows[i : i + 5]
        a, b = rows[0], rows[-1]
        points = r.points[i : i + 5]
        # First guard through final post, including every intervening call.
        start = trace.posts[i] - 1
        stop = trace.posts[i + 4]
        calls = trace.events
        if points[0].epoch != points[-1].epoch or any(p.state == "invalid" for p in points):
            out["reason"] = "discontinuity"
        elif abs(b.q2 - a.q2 - 2 * NS) > NS // 10:
            out["reason"] = "horizon"
        elif not all(usable(q) for q in calls[start : stop + 1]):
            out["reason"] = "invalid_query"
        elif any(calls[j - 1].rate != calls[j].rate for j in trace.posts[i : i + 5]):
            out["reason"] = "guard_disagreement"
        elif any(calls[j + 1].available > trace.deadlines[j] + 15 * MS for j in range(start, stop)):
            out["reason"] = "late_return"
        else:
            sparse = [calls[j] for j in trace.posts[i + 1 : i + 4]]
            selected = calls[trace.posts[i] + 1 : stop]
            out.update(_compare(a, b, dict(sparse=sparse, selected=selected)))
            # The target return can classify a transition but never enters prediction.
            out["changed"] = any(row.ratio != a.ratio for row in rows[1:])
            error = b.best[2] - a.best[2] - asof(a, selected, b.q2)[0]
            out["placement"] = {str(e): _placement_error(a, b, error, e) for e in (0, ALLOW_NS)}
    return seconds


def _scores(data: list[dict]) -> dict:
    valid = [s for s in data if not s["reason"]]
    by_state = {
        key: scores([s for s in valid if s["changed"] == changed])
        for key, changed in (("transition", True), ("stable", False))
    }
    return dict(overall=scores(data), **by_state)


def _read_summary(data: list[dict], eps: int) -> dict:
    items = [s["placement"][str(eps)] for s in data if not s["reason"]]
    pairs = [p for p in items if p is not None]
    result: dict = dict(eligible=len(items), matched=len(pairs), unavailable=len(items) - len(pairs))
    for lane in ("single", "intersection"):
        widths = [p[lane]["high_fs"] - p[lane]["low_fs"] for p in pairs]
        errors = [abs(p[lane]["mid_fs"]) for p in pairs]
        result[lane] = dict(
            median_width_fs=_rank(widths, 50),
            p95_width_fs=_rank(widths),
            p95_abs_fs=_rank(errors),
            peak_abs_fs=max(errors, default=None),
            excludes_zero=sum(p[lane]["low_fs"] > 0 or p[lane]["high_fs"] < 0 for p in pairs),
        )
    return result


def _pool(parts: list[dict]) -> dict:
    values = {
        k: sum(s[k] for s in parts)
        for k in (
            "elapsed_ns",
            "supported_ns",
            "past_deadline_ns",
            "unavailable_ns",
            "unsupported_ns",
            "breaches",
            "invalid_anchors",
            "limited",
            "clipped",
        )
    }
    values["worst_excess_ns"] = max(s["worst_excess_ns"] for s in parts)
    return values


def _rate(info: dict, k: str) -> F:
    return F(info["cost"][k], info["cost"]["elapsed_twice_ns"])


def _fraction(info: dict) -> F:
    s = info["exposure"]
    return F(s["unsupported_ns"], s["elapsed_ns"])


def decide(cells: dict) -> dict:
    """Apply the declared gates to unrounded time fractions and integer scores."""
    covered = all(x["covered"] for row in cells.values() for x in row.values())
    enough_cost = all(_rate(row["ms5"], k) > 0 for row in cells.values() for k in ("cycles", "waits"))
    details = {}
    for workload, row in cells.items():
        test, old, control = row["budget"], row["adaptive"], row["ms5"]
        overall = test["scores"]["overall"]
        changes = test["scores"]["transition"]
        frac = _fraction(test)
        details[workload] = dict(
            exposure_ok=frac <= F(1, 100)
            and 2 * frac <= _fraction(old)
            and test["exposure"]["breaches"] == 0,
            accuracy_ok=test["covered"]
            and test["lower_p95_runs"] >= 2
            and changes["selected"]["p95_fs"] < changes["sparse"]["p95_fs"]
            and overall["selected"]["p95_fs"] <= overall["sparse"]["p95_fs"],
            cost_ok=enough_cost
            and all(5 * _rate(test, k) <= 3 * _rate(control, k) for k in ("cycles", "waits"))
            and test["cost"]["missed"] <= old["cost"]["missed"],
        )
    sufficient = covered and enough_cost
    return dict(
        sufficient=sufficient,
        coverage_ok=covered,
        reference_cost_available=enough_cost,
        by_workload=details,
        follow_up=sufficient and all(all(d.values()) for d in details.values()),
    )


def _summarize(runs: list[dict], measurements: list[dict]) -> dict:
    contents = [s for r in runs for s in r["seconds"]]
    stats = _scores(contents)
    curves = {_key(b, r): _pool([v["shadow"][_key(b, r)] for v in runs]) for b, r in SCENARIOS}
    min_seconds = min(r["scores"]["overall"]["eligible"] for r in runs)
    return dict(
        scores=stats,
        covered=len(runs) == 3 and min_seconds >= 57 and stats["transition"]["eligible"] >= 20,
        minimum_eligible=min_seconds,
        lower_p95_runs=sum(
            s["eligible"] > 0 and s["selected"]["p95_fs"] < s["sparse"]["p95_fs"]
            for s in (r["scores"]["overall"] for r in runs)
        ),
        exposure=curves[_key(BUDGET_NS, RATE_PPM)],
        shadow=curves,
        placement={str(e): _read_summary(contents, e) for e in (0, ALLOW_NS)},
        cost=cost(measurements),
    )


def replay(folder: Path) -> dict:
    seal = sha((folder / "complete.json").read_bytes())
    traces = load_trial(folder)
    plan = design()
    runs: list[dict] = []
    charges: list[dict] = []
    for trace, spec in zip(traces, plan["runs"], strict=True):
        seconds = score(trace)
        gaps = [y.available - x.available for x, y in zip(trace.events, trace.events[1:])]
        measured = _timing(trace.arm, gaps)
        charges.append(measured)
        shadow = {}
        for limit, rate in SCENARIOS:
            model = (
                trace
                if (limit, rate) == (BUDGET_NS, RATE_PPM)
                else account(trace.arm, limit, rate, verify=False)
            )
            shadow[_key(limit, rate)] = model.exposure
        worker = trace.arm.receipt["worker"]
        runs.append(
            dict(
                **spec,
                scores=_scores(seconds),
                seconds=seconds,
                shadow=shadow,
                cost=cost([measured]),
                exposure=trace.exposure,
                epochs=trace.arm.native.complete["summary"]["epochs"],
                worker_cpu_ns=worker["cpu_ns"] if worker else None,
                worker_elapsed_ns=worker["end_ns"] - worker["start_ns"] if worker else None,
            )
        )
    groups: dict[str, dict] = {}
    for label in ("idle", "loaded"):
        groups[label] = {}
        for mode in POLICIES:
            indices = [i for i, v in enumerate(runs) if v["mode"] == mode and v["label"] == label]
            groups[label][mode] = _summarize([runs[i] for i in indices], [charges[i] for i in indices])
    if sha((folder / "complete.json").read_bytes()) != seal:
        raise ValueError("trial changed")
    sources = {
        k: sha(Path(__file__).with_name(k).read_bytes())
        for k in (
            "budget_report.py",
            "budget_evidence.py",
            "cost.py",
            "cost_evidence.py",
            "native.py",
            "transition_evidence.py",
            "transitions.py",
        )
    }
    return dict(
        schema=VERSION,
        trial_sha256=seal,
        plan_sha256=plan["plan_sha256"],
        analysis_sha256=sources,
        campaign_pass=False,
        utc_accuracy_ns=None,
        external_reference="unavailable",
        default_changed=False,
        runs=runs,
        groups=groups,
        decision=decide(groups),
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
        logging.error("Choose a fresh output file.")
    except (
        ValueError,
        OSError,
        AttributeError,
        ArithmeticError,
        KeyError,
        TypeError,
        IndexError,
        RecursionError,
    ) as exc:
        logging.error("B5 replay refused (%s). Check plan, source and ordered receipts.", type(exc).__name__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
