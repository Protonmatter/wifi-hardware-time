"""Q-only observables. No publication. Calibration tests are necessary only."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import groupby

from .clock_closure import number
from .correction_motion import A, B, TICK, HZ
from .joint_replay import Window
from .station_handoff import require

MARKS = ("L", "C", "I", "U", "mid")
P = 25_000_000
INF = 1 << 180


@dataclass(frozen=True)
class Sample:
    w: Window
    command: int
    io: int

    def __post_init__(self) -> None:
        p = self.w.p
        require(
            all(
                number(k)
                for k in (self.command, self.io, self.w.q, self.w.stop, self.w.epoch)
            )
            and self.w.epoch > 0
            and p.lo <= self.command < p.hi <= self.w.q < self.w.stop
            and self.command <= self.io <= self.w.q,
            "time before use",
        )

    def state(self) -> int:
        p = self.w.p
        return 2 * bisect_left((2250, 2750, 4000), p.hi - p.lo) + int(self.io < p.hi)

    def features(self) -> tuple[int, ...]:
        low, u = self.w.p.lo, self.w.p.hi - 1
        return (
            self.command - low,
            u - self.command,
            self.io - low,
            u - low,
            self.w.q - low,
            self.io - u,
        )

    def mark(self, key: str) -> int:
        p = self.w.p
        require(key in MARKS, "unknown host mark")
        if key == "mid":
            return (p.lo + p.hi) * (TICK // 2)
        return {"L": p.lo, "C": self.command, "I": self.io, "U": p.hi - 1}[key] * TICK


def consistent(dist: list[list[int]]) -> bool:
    """Check the complete graph of inter-state bounds, including origin."""
    d = [r.copy() for r in dist]
    require(bool(d) and all(len(row) == len(d) for row in d), "graph")
    for k, row in enumerate(d):
        for r in d:
            cost = r[k]
            for j, v in enumerate(row):
                r[j] = min(r[j], cost + v)
        if any(r[i] < 0 for i, r in enumerate(d)):
            return False
    return True


def graph(rows: Sequence[Sample], key: str, skew: int, one: bool = False) -> bool:
    """Unknown fixed per-state offsets in one epoch, with all cross-state pairs."""
    require(bool(rows) and number(skew) and type(one) is bool, "offset schema")
    n = 2 if one else 9
    d = [[0 if i == j else INF for j in range(n)] for i in range(n)]
    hull: dict[int, tuple[int, int]] = {}
    limit = 2 * (P + skew * 10**6)
    for i, v in enumerate(rows):
        p = v.w.p
        require(
            v.w.epoch == rows[0].w.epoch
            and (not i or rows[i - 1].w.q < v.w.q and rows[i - 1].w.p.soc < p.soc),
            "epoch order",
        )
        z = v.mark(key)
        g = 1 if one else 1 + v.state()
        d[0][g] = min(d[0][g], p.hi * TICK - z + P)
        d[g][0] = min(d[g][0], z - p.lo * TICK + P)
        a, b = A * p.soc - z, B * p.soc - z
        for h, (low, high) in hull.items():
            d[h][g] = min(d[h][g], b - high + B + limit)
            d[g][h] = min(d[g][h], low - a + A + limit)
        low, high = hull.get(g, (a, b))
        hull[g] = min(low, a), max(high, b)
    return consistent(d)


def maximum(rows: Sequence[Sample], key: str, horizon: int | None) -> int:
    """Largest necessary timing discrepancy in ps, before 2(p+s) allowance."""
    require(horizon is None or number(horizon), "horizon")
    low: deque[tuple[int, int]] = deque()
    high: deque[tuple[int, int]] = deque()
    peak = 0
    for i, v in enumerate(rows):
        w = v.w
        require(
            not i or rows[i - 1].w.epoch == w.epoch and rows[i - 1].w.q < w.q,
            "unordered subset",
        )
        z = v.mark(key)
        a, b = A * w.p.soc - z, B * w.p.soc - z
        if horizon is not None:
            while low and low[0][0] < w.q - horizon:
                low.popleft()
            while high and high[0][0] < w.q - horizon:
                high.popleft()
        if low:
            peak = max(peak, a - low[0][1] - A, high[0][1] - b - B)
        while low and low[-1][1] >= a:
            low.pop()
        while high and high[-1][1] <= b:
            high.pop()
        low.append((w.q, a))
        high.append((w.q, b))
    return peak


def exposure(
    rows: Sequence[Sample], start: int, end: int, keep: Sequence[bool]
) -> dict:
    """Opportunity to use a selected pair. No backfill across a refusal."""
    require(number(start) and number(end) and start < end, "duration")
    cursor = last = start
    longest = count = ticks = 0
    for v, selected in zip(rows, keep, strict=True):
        w = v.w
        require(
            cursor <= w.q < w.stop <= end and type(selected) is bool, "support order"
        )
        cursor = w.stop
        if selected:
            longest = max(longest, w.q - last)
            last = w.stop
            ticks += w.stop - w.q
            count += 1
    return dict(
        selected=count,
        selected_ticks=ticks,
        refused_ticks=end - start - ticks,
        longest=max(longest, end - last),
    )


def _rate(rows: Sequence[Sample], qs: list[int], i: int) -> F | None:
    if i < 1:
        return None
    prev = rows[i - 1].w
    j = bisect_right(qs, prev.q - 60 * HZ, 0, i) - 1
    if j < 0 or rows[j].w.epoch != prev.epoch or rows[i].w.epoch != prev.epoch:
        return None
    a, b = rows[j].w.p, prev.p
    require(b.soc > a.soc and b.tsf > a.tsf, "rate denominator")
    return F(b.tsf - a.tsf, b.soc - a.soc)


def _increment(rows: Sequence[Sample], i: int, rate: F) -> F:
    a, b = rows[i - 1].w.p, rows[i].w.p
    return b.tsf - a.tsf - rate * (b.soc - a.soc)


def signals(rows: Sequence[Sample]) -> list[F | None]:
    qs = [x.w.q for x in rows]
    return [
        None if (m := _rate(rows, qs, i)) is None else _increment(rows, i, m)
        for i in range(len(rows))
    ]


def reversal(rows: Sequence[Sample], i: int) -> F | None:
    """Return the outgoing residual if a later observation confirms reversal."""
    if i < 1 or i + 1 >= len(rows) or rows[i + 1].w.epoch != rows[i].w.epoch:
        return None
    rate = _rate(rows, [x.w.q for x in rows[: i + 1]], i)
    if rate is None:
        return None
    a, b = _increment(rows, i, rate), _increment(rows, i + 1, rate)
    return b if abs(a) > 30 and abs(b) > 30 and a * b < 0 and abs(a + b) <= 10 else None


def conflicts(rows: Sequence[Sample], key: str, horizon: int | None) -> list[int]:
    """Pairs and strict violations at zero or ±10 µs read skew."""
    from bisect import insort

    low: list[int] = []
    high: list[int] = []
    queue: deque[tuple[int, int, int]] = deque()
    counts = [0, 0, 0]
    for v in rows:
        t = v.w.q
        if horizon is not None:
            while queue and queue[0][0] < t - horizon:
                _, x, y = queue.popleft()
                low.pop(bisect_left(low, x))
                high.pop(bisect_left(high, y))
        z = v.mark(key)
        a, b = A * v.w.p.soc - z, B * v.w.p.soc - z
        counts[0] += len(low)
        # The two disjoint signs are violations of opposite elapsed bounds.
        for i, cap in enumerate((50_000_000, 70_000_000), 1):
            counts[i] += (
                bisect_left(low, a - A - cap)
                + len(high)
                - bisect_right(high, b + B + cap)
            )
        insort(low, a)
        insort(high, b)
        queue.append((t, a, b))
    return counts


def delayed(rows: Sequence[Sample], start: int, end: int, keep: Sequence[bool]) -> dict:
    """Previous anchor after an unflagged successor, still subject to its own TTL."""
    require(len(rows) == len(keep) and start < end, "delayed policy")
    ticks = count = longest = 0
    last = start
    for i in range(1, len(rows)):
        prev, v = rows[i - 1].w, rows[i].w
        if not (keep[i - 1] and keep[i] and v.epoch == prev.epoch):
            continue
        stop = min(prev.p.lo + 3 * HZ, v.stop)
        if v.q >= stop:
            continue
        require(last <= v.q < stop <= end, "overlapping review")
        longest = max(longest, v.q - last)
        ticks += stop - v.q
        count += 1
        last = stop
    return dict(
        selected=count,
        selected_ticks=ticks,
        refused_ticks=end - start - ticks,
        longest=max(longest, end - last),
    )


def summary(rows: Sequence[Sample], start: int, end: int) -> dict:
    sig = signals(rows)
    fired = [i for i, v in enumerate(sig) if v is not None and abs(v) > 30]
    confirmed = [i for i in fired if reversal(rows, i) is not None]
    flags = dict(
        known=sum(v is not None for v in sig),
        fired=[i + 1 for i in fired],
        reversals=[i + 1 for i in confirmed],
        wait_ticks=[rows[i + 1].w.q - rows[i].w.q for i in confirmed],
        censored=sum(
            i + 1 == len(rows) or rows[i].w.epoch != rows[i + 1].w.epoch for i in fired
        ),
        retained=exposure(
            rows, start, end, [v is not None and abs(v) <= 30 for v in sig]
        ),
    )
    flags["delayed"] = delayed(
        rows, start, end, [v is not None and abs(v) <= 30 for v in sig]
    )
    epochs = []
    for epoch, items in groupby(rows, key=lambda s: s.w.epoch):
        part = list(items)
        sub = []
        for state in range(8):
            chosen = [x for x in part if x.state() == state]
            sub.append(
                dict(
                    n=len(chosen),
                    conflicts={
                        key: [conflicts(chosen, key, h) for h in (30 * HZ, None)]
                        for key in MARKS
                    },
                    marks={
                        key: [maximum(chosen, key, h) for h in (30 * HZ, None)]
                        for key in MARKS
                    },
                )
            )
        compatible = {
            key: [graph(part, key, s, one) for s in (0, 10) for one in (True, False)]
            for key in MARKS
        }
        epochs.append(
            dict(epoch=epoch, n=len(part), classes=sub, compatible=compatible)
        )
    return dict(
        total=end - start,
        trigger=flags,
        epochs=epochs,
        states=[
            exposure(rows, start, end, [s.state() == state for s in rows])
            for state in range(8)
        ],
    )


def pooled(sessions: list[dict]) -> dict:
    """Alternating split after sorting sessions by attempt count."""
    epochs = [g for s in sessions for g in s["placement"]["epochs"]]
    require(len(epochs) == 18, "fold count")
    result = []
    for part in (epochs[::2], epochs[1::2]):
        n = sum(g["n"] for g in part)
        cells = []
        for state in range(8):
            subset = [g["classes"][state] for g in part if g["classes"][state]["n"]]
            count = sum(s["n"] for s in subset)
            cells.append(
                dict(
                    state=state,
                    n=count,
                    epochs=len(subset),
                    eligible=count >= 200 and count * 5 >= n and len(subset) >= 5,
                    marks={
                        z: [
                            max((s["marks"][z][k] for s in subset), default=None)
                            for k in (0, 1)
                        ]
                        for z in MARKS
                    },
                )
            )
        result.append(dict(n=n, states=cells))
    return dict(
        odd=result[0],
        even=result[1],
        rejected_epochs={
            k: [sum(not g["compatible"][k][i] for g in epochs) for i in range(4)]
            for k in MARKS
        },
    )
