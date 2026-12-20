"""Can the recorded exchanges distinguish a correct Windows wall from a shifted one?

A constructive, retrospective sensitivity check. Fits a scenario from the wall
readings, never a clock calibration or a modification of the production vote.
"""

from __future__ import annotations

import argparse
from fractions import Fraction as F
import logging
import math
from pathlib import Path
import sys

from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint import load_ntp
from utc_quorum.exchange import SCHEMA, Sample, load_run


def scenarios(rows: list[Sample]) -> dict:
    """Hypothetical UTC lines differ only in intercept. All output is relative."""
    if len(rows) < 2 or any(
        r.schema != SCHEMA
        or not r.ok
        or any(
            type(v) is not int or v < 0
            for v in (
                r.q1_ns,
                r.q4_ns,
                r.wq1_ns,
                r.wq4_ns,
                r.t1_ns,
                r.t4_ns,
                r.t2_ns,
                r.t3_ns,
            )
        )
        or r.q1_ns <= r.wq1_ns
        or r.q4_ns <= r.q1_ns
        or r.t3_ns < r.t2_ns
        or r.t4_ns < r.t1_ns
        for r in rows
    ):
        raise ValueError("complete QPC exchanges with measured wall brackets required")
    ordered = sorted(rows, key=lambda r: r.q1_ns)
    first, last = ordered[0], ordered[-1]

    def anchor(r: Sample) -> F:
        return r.q1_ns - F(r.wq1_ns, 2)

    x = anchor(first)
    span = anchor(last) - x
    if span <= 0 or len({r.q1_ns for r in ordered}) != len(rows):
        raise ValueError("ambiguous counter anchors")
    ppm = round(((last.t1_ns - first.t1_ns) / span - 1) * 1_000_000)
    if abs(ppm) > 100:
        raise ValueError("illustrative slope outside declared prior")
    slope = F(1_000_000 + ppm, 1_000_000)

    def line(q: int) -> F:
        return first.t1_ns + (q - x) * slope

    # Assuming perfect server stamps, send cannot be later than receive.
    # UTC(q1) <= t2 and UTC(q4) >= t3 constrain the common intercept.
    left = max(r.t3_ns - line(r.q4_ns) for r in rows)
    right = min(r.t2_ns - line(r.q1_ns) for r in rows)
    reads = [(r.q1_ns - r.wq1_ns, r.q1_ns, r.t1_ns) for r in rows]
    reads.extend((r.q4_ns, r.q4_ns + r.wq4_ns, r.t4_ns) for r in rows)
    points = []
    for delta in (-2_000_000, 0, 2_000_000):
        delays = [
            (r.t2_ns - line(r.q1_ns) - delta, line(r.q4_ns) + delta - r.t3_ns)
            for r in rows
        ]
        possible = sum(a >= 0 and b >= 0 for a, b in delays)
        if (possible == len(rows)) != (left <= delta <= right):
            raise ArithmeticError("causal endpoint disagreement")
        # One QPC tick and one wall unit per individual reading. Raw
        # timestamps stay fixed, including the two server stamps.
        lo = min(line(a - 100) + delta - w - 100 for a, b, w in reads)
        hi = max(line(b + 100) + delta - w + 100 for a, b, w in reads)
        points.append(
            dict(
                shift_ns=delta,
                feasible=possible == len(rows),
                causal_exchanges=possible,
                minimum_leg_ns=math.floor(min(min(pair) for pair in delays)),
                minimum_utc_minus_wall_ns=math.floor(lo),
                maximum_utc_minus_wall_ns=math.ceil(hi),
            )
        )
    return dict(
        exchanges=len(rows),
        readings=len(reads),
        scenario_ppm=ppm,
        scenarios=points,
        feasible_integer_shift_ns=[math.ceil(left), math.floor(right)]
        if math.ceil(left) <= math.floor(right)
        else None,
        status="conditional examples only",
        controller_identified=False,
        utc_error_ns=None,
    )


def study(path: Path) -> dict:
    verified = load_ntp(path, 60)
    raw = path.read_bytes()
    rows, warnings = load_run(path, raw)
    if warnings or sha(raw) != verified.hashes["raw"] or verified.hz != 10_000_000:
        raise ValueError("inconsistent or unsupported pilot")
    return dict(
        schema="wht/wall-ambiguity-v1",
        evidence=sha(encode(verified.hashes)),
        **scenarios(rows),
        scope="Exploratory. Ideal remote timestamps, unknown directional delays. No change to voting or wall discipline.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_once(args.output, encode(study(args.network)))
        return 0
    except ERRORS as exc:
        logging.error(
            "Wall sensitivity rejected (%s). Check pilot integrity and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
