"""Offline exploratory check of B2 residuals outside zero.

Run only after successful primary replay and verification. No Windows APIs,
data acquisition, configuration changes or network operations. This program
reads the private evidence and prints relative times and counts only.
"""

from __future__ import annotations

import argparse
from fractions import Fraction as F
import hashlib
import json
import logging
import math
from pathlib import Path
import sys


def require(test: bool) -> None:
    if not test:
        raise ValueError("inconsistent input or infeasible model")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def relative_window(rows: list[dict], allowance_ns: int) -> dict:
    """Fit two constant slopes, each with an unknown intercept, in relative ns."""
    require(type(allowance_ns) is int and allowance_ns >= 0 and len(rows) >= 2)
    rates = [F(r["nominal"], r["adjusted"]) for r in rows]
    require(all(f > 0 for f in rates))
    changes = [i for i in range(1, len(rows)) if rates[i] != rates[i - 1]]
    if len(changes) != 1:
        return dict(status="not_one_sampled_change")
    k = changes[0]
    x, _, y = rows[0]["reads"][0]
    old, new = rates[0], rates[-1]
    e = allowance_ns

    def band(segment: list[dict], rate: F) -> tuple[F, F]:
        triples = [v for r in segment for v in r["reads"]]
        low = max(w - y - e - rate * (b - x) for a, b, w in triples)
        high = min(w - y + e - rate * (a - x) for a, b, w in triples)
        return low, high

    left = band(rows[:k], old)
    right = band(rows[k:], new)
    if left[0] > left[1] or right[0] > right[1]:
        return dict(status="empty_intercept")
    edges = ((left[1], right[0]), (left[0], right[1]))
    cuts = sorted((b - a) / (old - new) for a, b in edges)
    # Require the entire feasible interval to be after the last old
    # query and before the first wall read in the new group.
    if not (rows[k - 1]["available"] - x < cuts[0] <= cuts[1] < rows[k]["reads"][0][0] - x):
        return dict(status="group_assignment_unresolved")

    for a, b in edges:
        t = (b - a) / (old - new)
        require(old * t + a == new * t + b)
        # Directly construct feasible read placements at both extrema.
        for i, row in enumerate(rows):
            slope, intercept = (old, a) if i < k else (new, b)
            for q1, q2, w in row["reads"]:
                lo = max(F(q1 - x), (w - y - e - intercept) / slope)
                hi = min(F(q2 - x), (w - y + e - intercept) / slope)
                require(lo <= hi and (hi < t if i < k else lo > t))

    available = rows[k]["available"] - x
    return dict(
        status="feasible_single_switch",
        old_ppm=float((old - 1) * 1_000_000),
        new_ppm=float((new - 1) * 1_000_000),
        triples=sum(len(r["reads"]) for r in rows),
        wall_allowance_ns=e,
        lead_before_first_new_availability_ns=[
            math.floor(available - cuts[1]),
            math.ceil(available - cuts[0]),
        ],
        sample_availability_gap_ns=rows[k]["available"] - rows[k - 1]["available"],
    )


def audit(folder: Path, report: dict) -> dict:
    require(report["schema"] == "wht/native-comparison-v1")
    end = (folder / "complete.json").read_bytes()
    require(digest(end) == report["trial_completion_sha256"])
    seals = json.loads(end)["receipt_sha256"]
    require(len(seals) == len(report["pairs"]) == 8)
    checked = 0
    exceptions = []
    for i, pair in enumerate(report["pairs"], 1):
        require(pair["index"] == i)
        root = folder / f"pair-{i:02}"
        receipt = (root / "receipt.json").read_bytes()
        require(digest(receipt) == seals[i - 1])
        for arm in json.loads(receipt)["arms"]:
            hz = arm["hz"]
            source = root / f"{hz}hz"
            done = (source / "complete.json").read_bytes()
            require(digest(done) == arm["completion_sha256"])
            raw = (source / "observations.jsonl").read_bytes()
            require(digest(raw) == json.loads(done)["observations_sha256"])
            facts = [json.loads(s)["observation"] for s in raw.splitlines()]
            indexed = {r["slot"]: r for r in facts}
            require(len(indexed) == len(facts))
            for block in pair["arms"][str(hz)]["blocks"]:
                if block["reason"] is not None:
                    continue
                checked += 1
                if block["low_fs"] <= 0 <= block["high_fs"]:
                    continue
                second = block["second"]
                start = second * hz
                segment = [indexed[j] for j in range(start, start + hz + 1)]
                exceptions.append(
                    dict(
                        pair=i,
                        hz=hz,
                        second=second,
                        signed_residual_fs=block["residual_fs"],
                        signed_range_fs=[block["low_fs"], block["high_fs"]],
                        fits=[relative_window(segment, e) for e in (0, 100)],
                    )
                )
    return dict(
        mode="post hoc feasibility only",
        checked_seconds=checked,
        exclude_zero=len(exceptions),
        exceptions=exceptions,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("verified_report", type=Path)
    args = parser.parse_args()
    try:
        results = audit(args.recording, json.loads(args.verified_report.read_bytes()))
        sys.stdout.write(json.dumps(results, indent=2, allow_nan=False) + "\n")
    except (KeyError, ValueError, TypeError, OSError, IndexError, ArithmeticError) as exc:
        logging.error("Transition audit refused (%s)", type(exc).__name__)
        return 2
    return 0 if results["checked_seconds"] else 3


if __name__ == "__main__":
    sys.exit(main())
