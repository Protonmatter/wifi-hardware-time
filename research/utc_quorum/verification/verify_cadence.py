"""Cross-check B1 matched residuals using exact linear extrema and raw reads only.

This independent numerical check intentionally does not import the production
model. Run the normal replay first for epoch, schedule and source validation.
"""

from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
import logging
from pathlib import Path
import sys

FS = 1_000_000  # femtoseconds per nanosecond


def require(valid: bool, message: str) -> None:
    if not valid:
        raise AssertionError(message)


def extrema(block: list[dict]) -> tuple[Fraction, Fraction]:
    reads = [min(s["reads"], key=lambda r: r[1] - r[0]) for s in block]
    rates = [Fraction(s["nominal"], s["adjusted"]) for s in block[:-1]]
    coeff = [rates[0], *(b - a for a, b in zip(rates, rates[1:])), -rates[-1]]
    wall = reads[-1][2] - reads[0][2]
    lo = hi = Fraction(wall)
    for (a, b, _), c in zip(reads, coeff, strict=True):
        lo += min(c * a, c * b)
        hi += max(c * a, c * b)
    return lo * FS, hi * FS


def check(directory: Path, report: dict) -> int:
    require(report["schema"] == "wht/adjustment-cadence-v1", "unexpected schema")
    raw = (directory / "observations.jsonl").read_bytes()
    plan = (directory / "plan.json").read_bytes()
    for key, data in (("observations_sha256", raw), ("plan_sha256", plan)):
        require(hashlib.sha256(data).hexdigest() == report["input_sha256"][key], "different inputs")
    design = json.loads(plan)
    require(design["period_ns"] == 25_000_000 and design["reads"] == 7, "unexpected sample design")
    samples = [json.loads(line)["observation"] for line in raw.splitlines()]
    by_slot = {s["slot"]: s for s in samples}
    require(len(samples) == len(by_slot), "duplicate slot")
    require(len(report["blocks"]) == design["seconds"] == report["scheduled"], "incomplete report")
    verified = 0
    values: dict[str, list[int]] = {str(rate): [] for rate in (4, 10, 20, 40)}
    for k, item in enumerate(report["blocks"]):
        require(item["second"] == k, "wrong block order")
        if item["reason"] is not None:
            require("rates" not in item, "excluded block scored")
            continue
        group = [by_slot[i] for i in range(k * 40, k * 40 + 41)]
        midpoints = {}
        for key in values:
            hz = int(key)
            low, high = extrema(group[:: 40 // hz])
            midpoints[key] = abs(low + high)  # Twice the exact midpoint magnitude.
            observed = item["rates"][key]
            r = observed["residual_fs"]
            # Independent nearest rounding per term costs at most half a
            # femtosecond. Each outward width and endpoint costs under one.
            require(abs(2 * r - low - high) <= hz, "midpoint rounding exceeded")
            require(0 <= low - observed["low_fs"] <= 2 * hz + 1, "lower endpoint mismatch")
            require(0 <= observed["high_fs"] - high <= 2 * hz + 1, "upper endpoint mismatch")
            values[key].append(abs(r))
            verified += 1
        for key, magnitude in midpoints.items():
            ref = midpoints["4"]
            direction = "smaller" if magnitude < ref else "larger" if magnitude > ref else "equal"
            require(item["pairs"][key]["midpoint"] == direction, "exact midpoint comparison differs")
    require(verified == 4 * report["matched"], "matched count differs")
    for key, series in values.items():
        scores = report["groups"]["all"][key]
        n = len(series)
        require(scores["n"] == n, "wrong denominator")
        if n:
            series.sort()
            require(scores["p95_abs_fs"] == series[n - 1 - n // 20], "p95 differs")
            require(scores["median_abs_fs"] == series[(n - 1) // 2], "median differs")
            require(scores["peak_abs_fs"] == series[-1], "peak differs")
    return verified


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--arm", choices=("desktop", "loaded"), help="select an arm in a paired report")
    args = parser.parse_args()
    try:
        data = json.loads(args.report.read_bytes())
        total = check(args.recording, data[args.arm] if args.arm else data)
        sys.stdout.buffer.write(json.dumps({"verified_block_rates": total}).encode() + b"\n")
        return 0 if total else 3
    except AssertionError as exc:
        logging.error("Independent check failed (%s)", exc)
        return 1
    except (ArithmeticError, IndexError, KeyError, TypeError, ValueError, OSError) as exc:
        logging.error("Cannot read or check input (%s)", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
