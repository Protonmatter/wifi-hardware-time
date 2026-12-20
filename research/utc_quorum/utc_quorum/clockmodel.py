"""The QPC counter's rate against UTC, estimated so server path biases cancel.

Each point is (x, o): a QPC instant in ns and server UTC minus QPC there, in
ns. A server's fixed path bias shifts all its points by one constant, so each
server's points are centred on that server's own means before pooling: the
slope then comes only from how o changes with x within each server.

The rate a window uses is the median of one slope per operator, so no single
operator (and no host that may not vote) can set it; the operators' spread
about that median is its stated error.
"""
from __future__ import annotations

import statistics

from .quorum import MIN_OPERATORS

RATE_ERR_FLOOR = 1e-6   # the stated rate error is never below 1 ppm
RATE_UNKNOWN = 100e-6   # declared limit on how far the QPC rate can be from true; the bound's allowance
RATE_UNKNOWN_PPM = 100  # the same limit as an integer, for exact arithmetic
MIN_RATE_POINTS = 3     # an operator's slope needs at least this many points ...
MIN_RATE_SPAN_S = 120.0  # ... whose instants span at least this long


def growth_ns(dx_ns: int) -> int:
    """How far UTC minus QPC can have moved over `dx_ns` of counter time under the declared
    limit, in whole ns, rounded up: ceil(|dx| * RATE_UNKNOWN). Exact integer arithmetic."""
    return (abs(dx_ns) * RATE_UNKNOWN_PPM + 999_999) // 1_000_000


def pooled_rate(points: dict[str, list[tuple[int, int]]]) -> float | None:
    """Pooled within-server least-squares slope of o against x, or None.

    Servers with fewer than two points add nothing. Values are about 1e18, so
    deviations are formed as exact integers (n*v - sum) before any float.
    """
    num = den = 0.0
    for pts in points.values():
        n = len(pts)
        if n < 2:
            continue
        sx = sum(x for x, _ in pts)
        so = sum(o for _, o in pts)
        for x, o in pts:
            dx, do = (n * x - sx) / n, (n * o - so) / n
            num += dx * do
            den += dx * dx
    return num / den if den else None


def _operator_slope(servers: dict[str, list[tuple[int, int]]]) -> float | None:
    """One operator's `pooled_rate` over the servers whose own points span MIN_RATE_SPAN_S or
    more, or None when those servers hold fewer than MIN_RATE_POINTS points between them.

    The slope is pooled within servers, so the only baseline it has is each server's own: a
    short one turns any common shift into a large rate. The span used to be taken over all the
    operator's servers together, so two hosts with 5 s baselines 120 s apart passed as a 125 s
    baseline (second review, P2). A server with a short baseline now adds nothing."""
    long = {name: pts for name, pts in servers.items()
            if len(pts) >= 2 and max(x for x, _ in pts) - min(x for x, _ in pts) >= MIN_RATE_SPAN_S * 1e9}
    if sum(map(len, long.values())) < MIN_RATE_POINTS:
        return None
    return pooled_rate(long)


def operator_rate(points: dict[str, dict[str, list[tuple[int, int]]]]) -> tuple[float, float] | None:
    """(median of operator slopes, its error) or None.

    `points` maps operator -> server -> points. Each operator gets one
    `pooled_rate` over those of its servers whose own points span
    MIN_RATE_SPAN_S, if they hold MIN_RATE_POINTS points; operators without a
    slope are left out. Fewer than
    MIN_OPERATORS slopes gives None. The error is the largest distance of an
    operator slope from the median, floored at RATE_ERR_FLOOR.

    The rate moves the point estimate only; the bound never uses it (see
    `windows`), because no spread of slopes can see an error common to all.
    """
    slopes = [s for s in (_operator_slope(servers) for servers in points.values()) if s is not None]
    if len(slopes) < MIN_OPERATORS:
        return None
    rate = statistics.median(slopes)
    return rate, max(RATE_ERR_FLOOR, max(abs(s - rate) for s in slopes))
