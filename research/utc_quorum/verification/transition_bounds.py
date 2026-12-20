"""Retrospective one-switch compatibility for the exact B10 matched population."""

from __future__ import annotations

import argparse
from fractions import Fraction as F
import logging
import math
from pathlib import Path
import sys

from clock_observer.capture import encode, write_once
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.model import Observation, SCALE
from clock_observer.provider import restore
from clock_observer.provider_report import load


def movement(u: int, v: int, t: int, f: F, g: F) -> F:
    return f * (v - u) + (g - f) * max(0, v - max(u, t))


def envelope(a: Observation, b: Observation) -> tuple[F, F]:
    start0, u, w = a.best
    x, y, z = b.best
    if not (
        u <= a.begin <= a.available <= x
        and y <= b.begin <= b.available
        and u + 100 <= x - 100
    ):
        raise ValueError("nonsequential switch inputs")
    f, g = a.ratio, b.ratio
    ends = (a.begin - 100, b.available + 100)
    shortest = min(movement(u + 100, x - 100, t, f, g) for t in ends)
    longest = max(movement(start0 - 100, y + 100, t, f, g) for t in ends)
    return (z - w - 200 - longest) * SCALE, (z - w + 200 - shortest) * SCALE


def enumerate_knots(a: Observation, b: Observation) -> tuple[F, F]:
    """Integrate old and new lengths separately at all clipped corner knots."""
    start0, u, w = a.best
    x, y, z = b.best
    start = a.begin - 100
    end = b.available + 100
    residuals = []
    for i in (start0 - 100, u + 100):
        for j in (x - 100, y + 100):
            for t in {start, end, min(end, max(start, i)), min(end, max(start, j))}:
                old = max(0, min(t, j) - i)
                elapsed = F(a.nominal * old, a.adjusted) + F(
                    b.nominal * (j - i - old), b.adjusted
                )
                residuals.append((z - w - elapsed) * SCALE)
    return min(residuals) - 200 * SCALE, max(residuals) + 200 * SCALE


class Mismatch(ValueError):
    """An independent corner check disagrees with the compact calculation."""


def check(a: Observation, b: Observation, prior: dict) -> dict:
    lo, hi = envelope(a, b)
    if (lo, hi) != enumerate_knots(a, b):
        raise Mismatch("switch envelope")
    low, high = math.floor(lo), math.ceil(hi)
    left, right = prior["padded_low_fs"], prior["padded_high_fs"]
    if low > left or high < right:
        raise Mismatch("old-only scenario omitted")
    old = not left <= 0 <= right
    missed = not low <= 0 <= high
    flat = (b.best[2] - a.best[2]) * SCALE - (b.q2 - a.q2) * (SCALE // 2)
    return dict(
        changed=a.ratio != b.ratio,
        old=old,
        miss=missed,
        rounded=(missed != (not lo <= 0 <= hi)),
        extra_fs=high - low - (right - left),
        width_fs=high - low,
        baseline_fs=right - left,
        abs_fs=abs(prior["center_fs"]),
        unit_rate_fs=abs(flat),
    )


def summarize(rows: list[dict]) -> dict:
    return dict(
        n=len(rows),
        old_misses=sum(r["old"] for r in rows),
        remaining=sum(r["miss"] for r in rows),
        explained=sum(r["old"] and not r["miss"] for r in rows),
        new_misses=sum(r["miss"] and not r["old"] for r in rows),
        rounding_only=sum(r["rounded"] for r in rows),
        **{
            k: stats([r[k] for r in rows])
            for k in ("extra_fs", "width_fs", "baseline_fs", "abs_fs", "unit_rate_fs")
        },
    )


def study(folder: Path) -> dict:
    data = load(folder)
    rows = []
    for period in data.periods:
        index = {(f["path"], f["slot"]): restore(f) for f in period.frames}
        for (p, i), v in period.values.items():
            if not all((path, i) in period.values for path in ("compact", "reference")):
                continue
            rows.append(
                dict(
                    path=p,
                    label=period.item["label"],
                    **check(index[p, i - 1], index[p, i], v),
                )
            )
    groups = []
    for p in ("reference", "compact"):
        for label in ("idle", "loaded"):
            for changed in (False, True):
                groups.append(
                    dict(
                        path=p,
                        label=label,
                        changed=changed,
                        **summarize(
                            [
                                r
                                for r in rows
                                if r["path"] == p
                                and r["label"] == label
                                and r["changed"] == changed
                            ]
                        ),
                    )
                )
    return dict(
        schema="wht/transition-bound-v1",
        source_seal=data.seal,
        overall=summarize(rows),
        changed=summarize([r for r in rows if r["changed"]]),
        unchanged=summarize([r for r in rows if not r["changed"]]),
        original_misses=summarize([r for r in rows if r["old"]]),
        groups=groups,
        scope="One-switch compatibility only. Unit rate is a predictor comparison. Writer and effective time unknown. median2 is twice the median.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_once(args.output, encode(study(args.trial)))
        return 0
    except Mismatch as exc:
        logging.error("Independent B11 transition calculation disagrees (%s)", exc)
        return 1
    except ERRORS as exc:
        logging.error(
            "Transition replay refused (%s). Check B10 inputs and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
