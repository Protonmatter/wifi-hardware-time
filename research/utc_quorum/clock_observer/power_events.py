"""B8.2 ordered power changes and local timing on each side of a boundary."""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
import logging
from pathlib import Path
import sys

from verification.passive_clock import Watch, load
from .capture import encode, write_once
from .model import SCALE
from .native import _rank
from .power import PERIOD, summary


def _valid(w: Watch, i: int) -> bool:
    c = w.clock
    return bool(
        w.labels[i]
        and c.points[i].state != "invalid"
        and c.rows[i].power == ("ac" if w.samples[i].line == 1 else "battery")
    )


def _same(w: Watch, a: int, b: int) -> bool:
    return (
        w.labels[a] == w.labels[b]
        and w.clock.points[a].epoch == w.clock.points[b].epoch
        and _valid(w, a)
        and _valid(w, b)
    )


def _side(w: Watch, start: int, stop: int) -> dict:
    rows = w.clock.rows
    vals: dict[str, list[int]] = {
        name: []
        for name in (
            "first_ns",
            "best_ns",
            "post_delay_ns",
            "late_ns",
            "cpu_permille",
            "abs_rate_change_ppb",
            "abs_residual_fs",
        )
    }
    steps = 0
    for i in range(start, stop):
        r = rows[i]
        vals["first_ns"].append(r.reads[0][1] - r.reads[0][0])
        vals["best_ns"].append(r.best[1] - r.best[0])
        vals["post_delay_ns"].append(r.available - r.best[0])
        vals["late_ns"].append(
            r.reads[0][0] - w.clock.complete["start_ns"] - r.slot * PERIOD
        )
        if r.cpu_permille is not None:
            vals["cpu_permille"].append(r.cpu_permille)
        if i == start or not _same(w, i - 1, i):
            continue
        a = rows[i - 1]
        predicted = a.ratio * F(r.q2 - a.q2, 2)
        vals["abs_residual_fs"].append(
            round(abs(r.best[2] - a.best[2] - predicted) * SCALE)
        )
        vals["abs_rate_change_ppb"].append(round(abs(r.ratio - a.ratio) * 10**9))
        steps += 1
    return dict(
        groups=stop - start,
        steps=steps,
        metrics={
            k: dict(
                count=len(v),
                median=_rank(v, 50),
                p95=_rank(v),
                peak=max(v, default=None),
            )
            for k, v in vals.items()
        },
    )


def analyze(watch: Watch) -> dict:
    stats = summary(watch.samples)
    locations = {r.slot: i for i, r in enumerate(watch.samples)}
    positions = [locations[v["to_slot"]] for v in stats["transitions"]]
    events = []
    n = len(watch.samples)
    for j, i in enumerate(positions):
        item = dict(slot=watch.samples[i].slot, reason="")
        events.append(item)
        if i < 4 or i + 4 > n:
            item["reason"] = "truncated"
        elif (j and i - positions[j - 1] < 8) or (
            j + 1 < len(positions) and positions[j + 1] - i < 8
        ):
            item["reason"] = "overlap"
        elif not all(_same(watch, h, k) for h in (i - 4, i) for k in range(h, h + 4)):
            item["reason"] = "boundary"
        else:
            item["before"] = _side(watch, i - 4, i)
            item["after"] = _side(watch, i, i + 4)
    return dict(
        schema="wht/power-events-v1",
        watch_sha256=watch.seal,
        status=stats,
        clock_epochs=watch.clock.points[-1].epoch,
        all=_side(watch, 0, n),
        events=events,
        paired=sum(not a["reason"] for a in events),
        declined=dict(Counter(a["reason"] for a in events if a["reason"])),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("watch", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = analyze(load(args.watch))
        write_once(args.output, encode(result))
        return 0 if result["all"]["steps"] else 3
    except (
        ValueError,
        TypeError,
        AttributeError,
        ArithmeticError,
        KeyError,
        IndexError,
        OSError,
        RecursionError,
    ) as exc:
        logging.error(
            "B8 passive replay refused (%s). Check seals and use a fresh file.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
