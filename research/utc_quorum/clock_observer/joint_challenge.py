"""B14.12A. Independent transfer, prefix forecast and perturbation checks."""

from __future__ import annotations

from bisect import bisect_right
from collections import deque
from collections.abc import Sequence
from copy import copy
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from math import ceil

from .current_projection import HZ, TICK, US
from .joint_fit import Fit, Point, Policy
from .joint_replay import Window, first_true
from .station_handoff import require

A, B = 1_000_037, 1_000_039


def summary(values: list[int]) -> dict:
    ordered = sorted(values)
    n = len(ordered)
    return dict(
        count=n,
        minimum=min(ordered, default=None),
        p50=ordered[(n - 1) // 2] if n else None,
        p95=ordered[(95 * n - 1) // 100] if n else None,
        maximum=max(ordered, default=None),
    )


def transfer(rows: Sequence[Window], seconds: int, kind: str) -> tuple[dict, int]:
    """Intersect earlier transfer windows using two monotone queues.

    Only include the current host window once. A comparison to the same
    observation has neither a quantization difference nor a jump cost.
    """
    require(
        kind in ("soc", "tsf", "substitute") and type(seconds) is int and seconds > 0,
        "transfer settings",
    )
    a, b, d, jump = A, B, 1, 1
    if kind == "tsf":
        d = 999800 * 1000200
        a, b, jump = 10**12 * 999800, 10**12 * 1000200, 26
    lower: deque[tuple[int, int]] = deque()
    upper: deque[tuple[int, int]] = deque()
    epoch = empty = 0
    widths = []
    for w in rows:
        if w.epoch != epoch:
            lower.clear()
            upper.clear()
            epoch = w.epoch
        while lower and lower[0][0] < w.q - seconds * HZ:
            lower.popleft()
        while upper and upper[0][0] < w.q - seconds * HZ:
            upper.popleft()
        c = w.p.soc if kind == "soc" else w.p.tsf
        lo, hi = w.p.lo * TICK * d, w.p.hi * TICK * d
        left, right = lo - a * c, hi - b * c
        if lower:
            lo = max(lo, lower[0][1] + a * (c - jump))
            hi = min(hi, upper[0][1] + b * (c + jump))
        if hi < lo:
            empty += 1
        else:
            widths.append(hi - lo)
        while lower and lower[-1][1] <= left:
            lower.pop()
        while upper and upper[-1][1] >= right:
            upper.pop()
        lower.append((w.q, left))
        upper.append((w.q, right))
    return summary([(w + d - 1) // d for w in widths]) | dict(
        under50=sum(v < 50 * US * d for v in widths),
        under150=sum(v < 150 * US * d for v in widths),
    ), empty


def predict(rows: Sequence[Window], seconds: int) -> dict:
    """Predict a relative secant before seeing the next words, then test it."""
    qs = [w.q for w in rows]
    scores = []
    digest = sha256()
    for i in range(1, len(rows)):
        old = rows[i - 1]
        k = bisect_right(qs, old.q - seconds * HZ, 0, i) - 1
        if k < 0 or rows[k].epoch != old.epoch or rows[i].epoch != old.epoch:
            continue
        start, p = rows[k].p, old.p
        rate = Fraction((p.tsf - start.tsf) * US, (p.soc - start.soc) * 1_000_038)
        digest.update(f"{i}/{k}/{rate}\n".encode("ascii"))
        current = rows[i].p
        ds, dt = current.soc - p.soc, current.tsf - p.tsf
        require(ds > 1 and dt > 26, "unsupported short interval")
        low = Fraction((dt - 26) * US, (ds + 1) * B)
        high = Fraction((dt + 26) * US, (ds - 1) * A)
        scores.append(ceil(max(Fraction(0), low - rate, rate - high) * 10**9))
    return dict(
        count=len(scores),
        max_ppb=max(scores, default=None),
        p95_ppb=summary(scores)["p95"],
        centers_digest=digest.hexdigest(),
        over_ppm={str(k): sum(v > k * 1000 for v in scores) for k in (16, 48, 100)},
    )


def injections(rows: Sequence[Window]) -> dict:
    """Keep the unmodified prefix. Copy the immutable previous state for each try."""
    epoch = pos = tested = 0
    result: dict[int, list[int]] = {-1: [], 1: []}
    for w in rows:
        if epoch != w.epoch:
            model = Fit(Policy())
            epoch = w.epoch
            pos = 0
        p = w.p
        if pos % 32 == 1:
            require(
                model.last is not None
                and p.soc - model.last.soc > 256
                and p.soc + 256 < 2**64,
                "injection domain",
            )
            tested += 1
            for sign in (-1, 1):

                def refused(amount: int) -> bool:
                    return not copy(model).advance(
                        replace(p, soc=p.soc + sign * amount)
                    )

                boundary = first_true(256, refused)
                if boundary is not None:
                    if boundary == 0 or not refused(boundary) or refused(boundary - 1):
                        raise ArithmeticError("nonmonotone perturbation")
                    result[sign].append(boundary)
                if refused(100) != (boundary is not None and boundary <= 100):
                    raise ArithmeticError("injection census")
        require(model.advance(p), "infeasible injection baseline")
        pos += 1

    def stats(a: list[int]) -> dict:
        return summary(a) | dict(
            censored=tested - len(a), detected100=sum(x <= 100 for x in a)
        )

    return dict(tested=tested, negative=stats(result[-1]), positive=stats(result[1]))


def crosscheck(rows: Sequence[Window]) -> int:
    """When SoC increments alone permit every TSF center, verify both endpoints
    by independently transferring each host bound, with and without SoC bins.
    """
    checks = 0
    for center in (False, True):
        epoch = 0
        for idx, w in enumerate(rows):
            x = w.p
            lo, hi = x.lo * TICK, x.hi * TICK
            if w.epoch != epoch:
                fit = Fit(Policy(), centers=center)
                epoch = w.epoch
                left, right = lo - A * x.soc, hi - B * x.soc
            else:
                prev = rows[idx - 1].p
                ds, dt = x.soc - prev.soc, x.tsf - prev.tsf
                require(
                    (ds - 1) * A * 1000200 >= dt * 10**12
                    and (ds + 1) * B * 999800 <= dt * 10**12,
                    "transfer prerequisite",
                )
                j = 0 if center else 1
                low = max(lo, left + A * (x.soc - j))
                high = min(hi, right + B * (x.soc + j))
                left = max(left, lo - A * x.soc)
                right = min(right, hi - B * x.soc)
                lo, hi = low, high
            if not fit.advance(x) or lo > hi:
                raise ArithmeticError("transfer feasibility")
            for q in (w.q, w.stop - 1):
                v = fit.bound(q)
                base_low = x.tsf * US + (US // 2 if center else -25 * US)
                h = x.tsf * US + (US // 2 if center else 26 * US)
                if v.lo != (base_low * US + (q * TICK - hi) * 999800) * (
                    v.scale // US
                ) or v.hi != (h * US + (q * TICK - lo) * 1000200) * (v.scale // US):
                    raise ArithmeticError("transfer extremes")
                checks += 1
    return checks


def profile(rows: Sequence[Window]) -> dict:
    horizons = {}
    for seconds in (3, 10, 30, 60, 300):
        soc, e1 = transfer(rows, seconds, "soc")
        tsf, e2 = transfer(rows, seconds, "tsf")
        _, bad = transfer(rows, seconds, "substitute")
        if e1 or e2:
            raise ArithmeticError("empty transfer window")
        horizons[str(seconds)] = dict(soc=soc, tsf=tsf, substituted_empty=bad)
    return dict(
        horizons=horizons,
        injections=injections(rows),
        prediction={str(x): predict(rows, x) for x in (3, 10, 30, 60)},
    )


# This backward pass is deliberately isolated from all current-time lanes.
# The two signs are separate counterfactual words at a single position.
_SCALE = 999800 * 1000200
Interval = tuple[int, int]


def _edge(a: Point, b: Point) -> Interval:
    dt, ds = b.tsf - a.tsf, b.soc - a.soc
    require(dt > 0 and ds > 0, "unordered edge")
    return max(dt * 10**12 * 999800, ds * A * _SCALE), min(
        dt * 10**12 * 1000200, ds * B * _SCALE
    )


def _move(prior: Interval, edge: Interval, reverse: bool = False) -> Interval:
    lo, hi = edge
    if lo > hi or prior[0] > prior[1]:
        return 1, 0
    return (prior[0] - hi, prior[1] - lo) if reverse else (prior[0] + lo, prior[1] + hi)


def _meet(a: Interval, b: Interval) -> Interval:
    return max(a[0], b[0]), min(a[1], b[1])


def retrospective(rows: Sequence[Window]) -> dict:
    """Whole-epoch center witnesses. Never called by the estimator."""
    raw = [(w.p.lo * TICK * _SCALE, w.p.hi * TICK * _SCALE) for w in rows]
    left, right = list(raw), list(raw)
    for j in range(1, len(rows)):
        if rows[j].epoch == rows[j - 1].epoch:
            edge = _edge(rows[j - 1].p, rows[j].p)
            left[j] = _meet(raw[j], _move(left[j - 1], edge))
    for j in reversed(range(len(rows) - 1)):
        if rows[j].epoch == rows[j + 1].epoch:
            edge = _edge(rows[j].p, rows[j + 1].p)
            right[j] = _meet(raw[j], _move(right[j + 1], edge, True))
    widths = []
    for a, b in zip(left, right, strict=True):
        lo, hi = _meet(a, b)
        if hi < lo:
            raise ArithmeticError("missing original witness")
        widths.append((hi - lo) // _SCALE)
    results = {}
    for sign in (-1, 1):
        prefix = full = 0
        for j, w in enumerate(rows):
            changed = replace(w.p, soc=w.p.soc + sign * 100)
            band = raw[j]
            if j and rows[j - 1].epoch == w.epoch:
                band = _meet(band, _move(left[j - 1], _edge(rows[j - 1].p, changed)))
            prefix += int(band[0] <= band[1])
            if j + 1 < len(rows) and rows[j + 1].epoch == w.epoch:
                band = _meet(
                    band, _move(right[j + 1], _edge(changed, rows[j + 1].p), True)
                )
            full += int(band[0] <= band[1])
        results["positive" if sign == 1 else "negative"] = dict(
            at_receipt=prefix, full=full, unresolved=len(rows) - full
        )
    return dict(
        original_width_ps=summary(widths),
        at_least_200=sum(width >= 200 * US for width in widths),
        **results,
    )
