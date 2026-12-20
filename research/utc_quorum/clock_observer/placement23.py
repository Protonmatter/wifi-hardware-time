"""B14.23B. Sensitivity of label coverage to the application schedule."""

from __future__ import annotations
from collections import Counter
from fractions import Fraction
from itertools import pairwise
from .clock_closure import number
from .cutoff23 import STEP, Span
from .labels22 import check
from .station_handoff import require


def fold(runs: list[Span], length: int, period: int, jitter: int = 0) -> dict:
    """Runs must be maximal, disjoint, half-open and relative to session start."""
    require(
        all(number(v) for v in (length, period, jitter))
        and 2 * jitter < period <= length,
        "phase constraints",
    )
    # [0,k) contributes k//period events to each phase plus one for
    # phases below k%period. Subtract two such counts per covered run.
    base, extra = divmod(length, period)
    changes: Counter[int] = Counter({0: 0, period: 0, extra: 0})
    previous, total = -1, 0
    for a, b in runs:
        require(number(a) and number(b) and previous < a < b <= length, "phase runs")
        previous = b
        lo = a + jitter if a else 0
        hi = b - jitter if b < length else length
        if lo >= hi:
            continue
        total += hi - lo
        for pos, sign in ((hi, 1), (lo, -1)):
            q, r = divmod(pos, period)
            changes[0] += sign * (q + 1)
            changes[r] -= sign
    ok = passed = credited = offered = 0
    rows = []
    for left, right in pairwise(sorted(changes)):
        ok += changes[left]
        n = base + int(left < extra)
        check(0 <= ok <= n, "phase count")
        rows.append(dict(phase=left, credited=ok, offered=n))
        count = right - left
        passed += count * (200 * ok >= 199 * n)
        offered += n * count
        credited += ok * count
    check(offered == length and credited == total, "phase conservation")

    def ratio(v: dict) -> Fraction:
        return Fraction(v["credited"], v["offered"])

    return dict(
        passing=passed,
        minimum=min(rows, key=ratio),
        maximum=max(rows, key=ratio),
        origin=rows[0],
    )


def holes(runs: list[Span], length: int, step: int) -> dict:
    """Exact maximum misses subject to minimum spacing. No fixed arrival count."""
    require(number(step) and step > 0 and number(length) and length > 0, "spacing")
    last = next_allowed = missed = longest = outages = 0
    require(all(a != b for a, b in runs), "empty service interval")
    for start, stop in [*runs, (length, length)]:
        require(
            number(start) and number(stop) and last <= start <= stop <= length,
            "interval",
        )
        if last < start:
            outages += 1
            longest = max(longest, start - last)
            first = max(last, next_allowed)
            if first < start:
                n = 1 + (start - 1 - first) // step
                missed += n
                next_allowed = first + n * step
        last = stop
    return dict(outages=outages, max_missed=missed, longest=longest)


def analyze(runs: list[Span], length: int, selected: dict) -> dict:
    gaps = holes(runs, length, STEP)
    check(gaps["longest"] == selected["longest"], "outage")
    grid = {
        str(j): fold(runs, length, STEP, j) for j in (0, 10000, 50000, 100000, 200000)
    }
    check(grid["0"]["origin"]["credited"] == selected["events"], "event phase")
    return dict(gaps=gaps, grid=grid, one_hz=fold(runs, length, 10000000))
