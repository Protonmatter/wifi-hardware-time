"""Generated B14.20B delayed station labels, with strict causal deadlines."""

from __future__ import annotations
import argparse
import logging
from pathlib import Path
from clock_observer.capture import encode, sha, write_once
from clock_observer.clock_closure import number
from clock_observer.station_handoff import require
from verification.clock_archive import output_path

PIN = "e33b51ea1b0a8ded4837a8e598d8d8867035b728a2748d139c89719c815aa69b"
MS = 10000
PERIOD = 500 * MS
DELIVERY = 23 * MS


def fits(delta: int, placement: int) -> bool:
    """Signed offset in ticks, placement in us. Products in 10^-6 ticks."""
    require(type(delta) is int and number(placement) and placement <= 25, "placement")
    endpoints = [
        d * r
        for d in (delta - 10 * placement, delta + 10 * placement)
        for r in (999800, 1000200)
    ]
    # Full width includes two 25 us phase allowances, one bin and rounding.
    return (
        max(endpoints) - min(endpoints) + (50 + 1 + 1) * 10_000_000 < 200 * 10_000_000
    )


def score(
    lag: int,
    *,
    gap: int = PERIOD,
    placement: int = 10,
    left: int = DELIVERY,
    right: int | None = DELIVERY,
) -> dict:
    """Only qualified anchors. A missing later observation grants no coverage."""
    require(
        all(number(v) for v in (lag, gap, placement, left))
        and gap >= PERIOD
        and left >= placement * 10
        and (right is None or (number(right) and right >= placement * 10)),
        "schedule",
    )
    # fits() is symmetric and nonincreasing with |delta|. Find the first
    # unusable distance, then intersect each open radius with its deadline.
    lo, hi = 0, gap
    while lo < hi:
        m = (lo + hi) // 2
        if fits(m, placement):
            lo = m + 1
        else:
            hi = m
    require(0 < lo <= gap and not fits(lo, placement), "distance limit")
    reach = lo - 1
    spans = []
    for anchor, delay in ((0, left), (gap, right)):
        if delay is None:
            continue
        start = max(0, anchor - reach, anchor + delay + 1 - lag)
        stop = min(gap, anchor + reach + 1)
        if start < stop:
            spans.append((start, stop))
    # A later observation can finish verification before its predecessor.
    total = last = longest = 0
    for start, stop in sorted(spans):
        longest = max(longest, start - last)
        total += max(0, stop - max(start, last))
        last = max(last, stop)
    return dict(
        lag=lag,
        gap=gap,
        placement_us=placement,
        left_delay=left,
        right_delay=right,
        first_failure_distance=lo,
        credited=total,
        longest_loss=max(longest, gap - last),
        target=200 * total >= 199 * gap,
        continuous=total == gap,
    )


def study() -> dict:
    all_ticks = 203 * MS + 1
    near = 200 * MS + 5001
    return dict(
        target_minus=score(near - 1),
        target=score(near),
        full_minus=score(all_ticks - 1),
        full=score(all_ticks),
        late=score(all_ticks, right=30 * MS),
        unavailable=score(all_ticks, right=None),
        confirmation=score(all_ticks, left=DELIVERY + PERIOD, right=DELIVERY + PERIOD),
        gap501=score(all_ticks, gap=501 * MS),
        tie=score(700 * MS, gap=640 * MS),
        skip=score(all_ticks, gap=1000 * MS),
        skip_best=score(1100 * MS, gap=1000 * MS),
        wider=score(600 * MS, placement=25),
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        plan = Path(__file__).parents[1] / "docs/DELAYED-B14.20B.md"
        require(sha(plan.read_bytes()) == PIN, "plan changed")
        result = dict(
            schema="wht/delayed20-v1",
            plan=PIN,
            source=sha(Path(__file__).read_bytes()),
            generated=True,
            qualified=False,
            publication_authorized=False,
            hz=10**7,
            cases=study(),
        )
        write_once(output_path(args.output), encode(result))
        return 0
    except (OSError, ValueError) as exc:
        logging.error("Delayed-label study refused (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
