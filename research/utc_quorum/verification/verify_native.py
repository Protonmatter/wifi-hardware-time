"""Independent B2 arithmetic and decision check after successful native replay.

Reads the private trial and report. The production replay validates source,
continuity, eligibility and worker lifetimes. This check starts with raw reads
for admitted seconds and does not import the capture model or the analyzer.
"""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
import hashlib
import json
import logging
from pathlib import Path
import sys
import argparse

from verification.verify_cadence import extrema, require, FS


def nearest(values: list[int], percent: int = 95) -> int | None:
    if not values:
        return None
    return sorted(values)[-1 - len(values) * (100 - percent) // 100]


def _residual(rows: list[dict]) -> int:
    """Use integer half-ticks, independently rounded at each interval."""
    best = [min(s["reads"], key=lambda x: x[1] - x[0]) for s in rows]
    q = [low + high for low, high, _ in best]
    elapsed = (q[-1] - q[0]) * FS // 2
    expected = elapsed
    for i, obs in enumerate(rows[:-1]):
        expected += round(
            Fraction((obs["nominal"] - obs["adjusted"]) * (q[i + 1] - q[i]) * FS, 2 * obs["adjusted"])
        )
    return (best[-1][2] - best[0][2]) * FS - expected


def check(root: Path, report: dict) -> dict:
    require(
        report["schema"] == "wht/native-comparison-v1"
        and report["campaign_pass"] is False
        and report["default_changed"] is False
        and report["utc_accuracy_ns"] is None,
        "report identity",
    )
    done = (root / "complete.json").read_bytes()
    require(hashlib.sha256(done).hexdigest() == report["trial_completion_sha256"], "trial differs")
    require(len(report["pairs"]) == 8, "wrong pair count")
    n = 0
    decisions = []
    for workload, numbers in (("idle", (1, 3, 5, 7)), ("loaded", (2, 4, 6, 8))):
        totals = defaultdict(list)
        wins = 0
        minimum = 60
        missing = {4: 0, 10: 0}
        for number in numbers:
            pair = report["pairs"][number - 1]
            require(pair["label"] == workload and pair["index"] == number, "pair identity differs")
            ranks = {}
            for hz in (4, 10):
                folder = root / f"pair-{number:02}" / f"{hz}hz"
                raw = (folder / "observations.jsonl").read_bytes()
                saved = json.loads((folder / "complete.json").read_bytes())
                require(
                    hashlib.sha256(raw).hexdigest() == saved["observations_sha256"], "native input differs"
                )
                observations = [json.loads(line)["observation"] for line in raw.splitlines()]
                by_slot = {r["slot"]: r for r in observations}
                require(len(by_slot) == len(observations), "duplicate slot")
                missing[hz] += 60 * hz + 1 - len(observations)
                arm = pair["arms"][str(hz)]
                require(len(arm["blocks"]) == 60, "block count")
                scores = []
                for k, block in enumerate(arm["blocks"]):
                    require(block["second"] == k, "block order")
                    if block["reason"] is not None:
                        require("residual_fs" not in block, "excluded block scored")
                        continue
                    segment = [by_slot[i] for i in range(k * hz, (k + 1) * hz + 1)]
                    value = _residual(segment)
                    require(value == block["residual_fs"], "native residual differs")
                    low, high = extrema(segment)
                    require(abs(low + high - 2 * value) <= hz, "midpoint rounding error")
                    require(0 <= low - block["low_fs"] <= 2 * hz + 1, "lower error interval")
                    require(0 <= block["high_fs"] - high <= 2 * hz + 1, "upper error interval")
                    scores.append(abs(value))
                    totals[hz].append((abs(value), block["low_fs"], block["high_fs"]))
                    n += 1
                ranks[hz] = nearest(scores)
                require(len(scores) == arm["matched"] and ranks[hz] == arm["p95_abs_fs"], "arm statistics")
                minimum = min(minimum, len(scores))
            a, b = ranks[4], ranks[10]
            delta = None if a is None or b is None else b - a
            require(delta == pair["p95_delta_fs"], "pair delta")
            wins += int(delta is not None and delta < 0)
        groups = report["groups"][workload]
        for hz in (4, 10):
            g = groups[str(hz)]
            all_values = [v for v, _, _ in totals[hz]]
            floor = [max(0, lo, -hi) for _, lo, hi in totals[hz]]
            ceiling = [max(-lo, hi) for _, lo, hi in totals[hz]]
            require(g["matched"] == len(all_values) and g["missed"] == missing[hz], "group denominator")
            require(
                nearest(all_values) == g["p95_abs_fs"]
                and nearest(all_values, 50) == g["median_abs_fs"]
                and max(all_values, default=None) == g["peak_abs_fs"],
                "group statistics",
            )
            require([nearest(floor), nearest(ceiling)] == g["p95_range_fs"], "placement range")
        four, ten = groups["4"], groups["10"]
        enough = minimum >= 57
        repeat = (
            enough
            and wins >= 3
            and missing[10] <= missing[4]
            and ten["p95_abs_fs"] < four["p95_abs_fs"]
            and ten["peak_abs_fs"] <= four["peak_abs_fs"]
        )
        strict = repeat and ten["p95_range_fs"][1] < four["p95_range_fs"][0]
        result = dict(sufficient=enough, repeatable=repeat, strict_read_advantage=strict)
        require(
            report["by_workload"][workload] == dict(result, pair_wins=wins, minimum_seconds=minimum),
            "workload decision differs",
        )
        decisions.append(result)
    require(
        report["decision"] == {k: all(d[k] for d in decisions) for k in decisions[0]}, "decision mismatch"
    )
    return dict(verified_seconds=n, total_seconds=960, decision=report["decision"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        verified = check(args.recording, json.loads(args.report.read_bytes()))
        sys.stdout.write(json.dumps(verified, sort_keys=True) + "\n")
    except AssertionError as exc:
        logging.error("Verification failed (%s)", exc)
        return 1
    except (ValueError, TypeError, IndexError, KeyError, ArithmeticError, OSError, AttributeError) as exc:
        logging.error("Invalid comparison inputs (%s)", type(exc).__name__)
        return 2
    return 0 if verified["decision"]["sufficient"] else 3


if __name__ == "__main__":
    sys.exit(main())
