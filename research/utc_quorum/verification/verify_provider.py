"""Independent B10 arithmetic after common bundle and v1 point admission."""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from fractions import Fraction
import logging
import math
from pathlib import Path
import sys

from clock_observer.capture import encode
from clock_observer.consumer_report import ERRORS
from clock_observer.model import NS, SCALE
from clock_observer.placement_evidence import _bytes
from clock_observer.power import Reading
from clock_observer.provider_report import Trial, load, report
from verification.verify_consumer import metric, oracle

PATHS = ("reference", "compact")


def require(value: bool) -> None:
    if not value:
        raise ValueError("B10 arithmetic differs")


def witnessed(samples: list[Reading], a: int, b: int) -> bool:
    left = bisect_right(samples, a, key=lambda s: s.battery_end) - 1
    right = bisect_left(samples, b, key=lambda s: s.begin)
    if left < 0 or right >= len(samples):
        return False
    span = samples[left : right + 1]
    return (
        span[0].state() is not None
        and span[0].line == 1
        and a - span[0].battery_end <= NS // 2
        and span[-1].begin - b <= NS // 2
        and all(
            x.state() == y.state()
            and y.slot == x.slot + 1
            and y.battery_end - x.battery_end <= NS // 2
            for x, y in zip(span, span[1:])
        )
    )


def previous(old: dict | None, f: dict) -> bool:
    return bool(
        old
        and old["point"]["state"] != "invalid"
        and old["slot"] + 1 == f["slot"]
        and old["ready"] <= f["entry"] < old["choice"][2] + NS
        and old["available"] - old["begin"] <= 5000000
    )


def bounds(a: dict, b: dict) -> dict:
    """Directly subtract intervals in wall coordinates. No midpoint in the endpoints."""
    _, _, l0, u0, w0 = a["choice"]
    _, _, l1, u1, w1 = b["choice"]
    f = Fraction(a["nominal"], a["adjusted"])
    low = (w1 - w0 - f * (u1 - l0)) * SCALE
    high = (w1 - w0 - f * (l1 - u0)) * SCALE
    mid = round((low + high) / 2)
    return dict(
        center_fs=mid,
        abs_fs=abs(mid),
        low_fs=math.floor(low),
        high_fs=math.ceil(high),
        padded_low_fs=math.floor((w1 - w0 - 200 - f * (u1 - l0 + 200)) * SCALE),
        padded_high_fs=math.ceil((w1 - w0 + 200 - f * (l1 - u0 - 200)) * SCALE),
        rate_change=int(f != Fraction(b["nominal"], b["adjusted"])),
        cumulative_abs_fs=abs(b["point"]["residual_fs"]),
        return_ns=b["ready"] - b["entry"],
        age_ns=b["ready"] - u1,
        forecast_ns=b["forecast_ready"] - b["entry"],
        audit_ns=b["audit"] - b["ready"],
        adjustment_ns=b["available"] - b["begin"],
        model_after_adjust_ns=b["ready"] - b["available"],
    )


def verify_group(pairs: list[tuple[dict, dict]], n: int, group: dict) -> None:
    count = len(pairs)
    require(group["matched"] == count and group["planned"] == n)
    for i, path in enumerate(PATHS):
        observed = group[path]
        rows = [pair[i] for pair in pairs]
        for k in (
            "abs_fs",
            "center_fs",
            "return_ns",
            "age_ns",
            "forecast_ns",
            "audit_ns",
            "adjustment_ns",
            "model_after_adjust_ns",
            "cumulative_abs_fs",
        ):
            require(observed[k] == metric([v[k] for v in rows]))
        require(observed["rate_changes"] == sum(v["rate_change"] for v in rows))
        for k, name in (("", "bracket_misses"), ("padded_", "padded_misses")):
            require(
                observed[name]
                == sum(v[k + "low_fs"] > 0 or v[k + "high_fs"] < 0 for v in rows)
            )
    diffs = [a["return_ns"] - b["return_ns"] for a, b in pairs]
    wins = sum(d > 0 for d in diffs)
    require(wins == group["wins"] and group["ties"] == diffs.count(0))
    ref = group["reference"]
    fast = group["compact"]
    median = ref["return_ns"]["median2"]
    checks = dict(
        coverage=Fraction(count, n) >= Fraction(19, 20),
        wins=bool(count) and Fraction(wins, count) >= Fraction(3, 5),
        median=bool(median)
        and Fraction(fast["return_ns"]["median2"], median) <= Fraction(9, 10),
        p95=bool(count) and fast["return_ns"]["p95"] <= ref["return_ns"]["p95"],
        residual=bool(count)
        and fast["abs_fs"]["p95"] - ref["abs_fs"]["p95"] <= 200_000_000,
    )
    require(group["checks"] == checks and group["passed"] == all(checks.values()))


def audit(data: Trial, summary: dict) -> dict:
    issued = frames = 0
    outcomes = {
        path: dict(computed=0, expired_at_return=0, epoch_invalidated=0)
        for path in PATHS
    }
    totals: dict[str, list[tuple[dict, dict]]] = {"idle": [], "loaded": []}
    reasons: dict[tuple[str, str], Counter] = {
        (w, p): Counter() for w in totals for p in PATHS
    }
    for run, item in zip(data.periods, summary["periods"], strict=True):
        label = run.item["label"]
        valid = {}
        flags = {(p, i): "missing" for p in PATHS for i in range(800)}
        prior: dict[str, dict] = {}
        for f in run.frames:
            frames += 1
            path = f["path"]
            key = path, f["slot"]
            old = prior.get(path)
            require(f["choice"] == oracle(f["raw"], None))
            expected = None
            if old and previous(old, f):
                _, _, a, b, w = old["choice"]
                factor = Fraction(old["nominal"], old["adjusted"])
                expected = round(
                    (w + factor * (f["entry"] - Fraction(a + b, 2))) * SCALE
                )
                issued += 1
                outcomes[path]["computed"] += 1
                outcomes[path]["expired_at_return"] += f["ready"] - a >= NS
                outcomes[path]["epoch_invalidated"] += f["point"]["state"] != "tracking"
            require(expected == f["forecast_fs"])
            point = f["point"]
            if point["state"] != "tracking":
                status = point["reason"] or point["state"]
            elif old is None or expected is None:
                status = "no_prior_forecast"
            elif f["available"] - f["begin"] > 5000000:
                status = "adjustment_stall"
            elif (
                f["ready"] - f["choice"][2] >= NS or f["ready"] - old["choice"][2] >= NS
            ):
                status = "expired"
            elif not witnessed(data.samples, old["entry"], f["ready"]):
                status = "uncovered_power"
            else:
                status = "eligible"
                valid[key] = bounds(old, f)
            flags[key] = status
            prior[path] = f
        require(valid == run.values and flags == run.reasons)
        for p in PATHS:
            extra = summary["exploratory"]["periods"][run.item["index"] - 1][p]
            group = [
                f
                for f in run.frames
                if f["path"] == p and all((k, f["slot"]) in valid for k in PATHS)
            ]
            reads = [[(a * 100, b * 100) for a, b, _ in f["raw"]] for f in group]
            require(
                extra["seven_reads_ns"] == metric([r[6][1] - r[0][0] for r in reads])
            )
            require(
                extra["before_first_ns"]
                == metric([r[0][0] - f["forecast_ready"] for f, r in zip(group, reads)])
            )
            require(
                extra["to_adjust_ns"]
                == metric([f["begin"] - r[6][1] for f, r in zip(group, reads)])
            )
            failures = [
                valid[p, f["slot"]]
                for f in group
                if valid[p, f["slot"]]["padded_low_fs"] > 0
                or valid[p, f["slot"]]["padded_high_fs"] < 0
            ]
            require(
                extra["padded_misses"] == len(failures)
                and extra["misses_with_rate_change"]
                == sum(v["rate_change"] for v in failures)
            )
            counts = Counter(flags[p, i] for i in range(800))
            require(item["eligibility"][p] == counts)
            reasons[label, p].update(counts)
        pairs = [
            (valid["reference", i], valid["compact", i])
            for i in range(800)
            if all((p, i) in valid for p in PATHS)
        ]
        verify_group(pairs, 800, item)
        totals[label].extend(pairs)
    for label, pairs in totals.items():
        result = summary["workloads"][label]
        verify_group(pairs, 1600, result)
        require(all(result["eligibility"][p] == reasons[label, p] for p in PATHS))
    passed = all(v["passed"] for v in summary["workloads"].values())
    sufficient = all(len(group) >= 1520 for group in totals.values())
    require(
        summary["computed"] == issued
        and summary["forecasts"] == outcomes
        and summary["frames"] == frames
        and summary["candidate"] == passed
        and summary["sufficient"] == sufficient
    )
    return dict(
        frames=frames,
        computed=issued,
        pairs=sum(map(len, totals.values())),
        verified=True,
        candidate=passed,
        sufficient=sufficient,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = load(args.trial)
        summary = report(data)
        if _bytes(args.report, 1_000_000) != encode(summary):
            logging.error("B10 report differs")
            return 1
        try:
            result = audit(data, summary)
        except ValueError:
            logging.error("Independent B10 verification disagrees")
            return 1
        sys.stdout.write(encode(result).decode())
        return 0 if result["sufficient"] else 3
    except ERRORS as exc:
        logging.error("B10 verification input refused (%s)", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
