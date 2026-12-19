"""B14.19B, generated 2 Hz design limits after both rate ramps have saturated."""

from __future__ import annotations

import argparse
from fractions import Fraction as F
import logging
from pathlib import Path

from clock_observer.capture import encode, write_once, sha
from clock_observer.clock_closure import number
from clock_observer.station_handoff import require
from verification.clock_archive import output_path

HZ = 10_000_000
PERIOD = HZ // 2
DELIVERY = 230_000
TARGET = DELIVERY + 199 * PERIOD // 200 - 1
LAST = DELIVERY + PERIOD - 1


def radius(p: int, j: int, e: int, t: int) -> F:
    """Max over all rate centers. p,j in ns, e in ppm and t in ticks. Return µs."""
    require(
        all(number(x) for x in (p, j, e, t))
        and e <= 200
        and t * 100 >= 500_000_000 + p,
        "unsaturated or invalid",
    )
    # At these ages the worst full-width initial rate interval is [-e,e].
    return F(p + j + 1000, 1000) + F(200 * t, HZ) - F((200 - e) ** 2, 1600)


def summarize(p: int, j: int, e: int) -> dict:
    v = radius(p, j, e, TARGET)
    last = radius(p, j, e, LAST)
    # Largest integer combined allowance p+j at the 99.5% deadline.
    available = (100 - radius(0, 0, e, TARGET)) * 1000
    limit = (available.numerator - 1) // available.denominator
    first = F(99) - F(p + j, 1000) + F((200 - e) ** 2, 1600)
    ticks = first * HZ / 200
    fail = -(-ticks.numerator // ticks.denominator)
    # The linear branch cannot date a crossing before saturation.
    crossing = fail if fail > 0 and (fail - 1) * 100 >= 500_000_000 + p else None
    if crossing is not None and not radius(p, j, e, crossing - 1) < 100 <= radius(
        p, j, e, crossing
    ):
        raise ArithmeticError("strict crossing")
    return dict(
        placement_ns=p,
        phase_ns=j,
        rate_ppm=e,
        target_radius_us=str(v),
        last_radius_us=str(last),
        target_pass=v < 100,
        full_period_pass=last < 100,
        max_combined_ns=limit if limit >= 0 else None,
        first_failure_tick=crossing,
    )


def run() -> dict:
    grid = [
        summarize(p, j, e)
        for p in (0, 5000, 10000, 15000, 25000)
        for j in (0, 5000, 10000, 25000)
        for e in (0, 5, 10, 15, 20, 25, 50, 200)
    ]
    return dict(
        schema="wht/uniform-budget19-v1",
        source=sha(Path(__file__).read_bytes()),
        grid=grid,
        ticks_per_second=HZ,
        delivery_ticks=DELIVERY,
        period_ticks=PERIOD,
        required_last_tick=TARGET,
        example=summarize(10000, 5000, 10),
        qualified=False,
        synthetic=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        write_once(output_path(args.output), encode(run()))
        return 0
    except ArithmeticError:
        logging.error("Design arithmetic mismatch.")
        return 1
    except (OSError, ValueError):
        logging.error("Provide a fresh output path.")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
