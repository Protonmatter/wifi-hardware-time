"""B14.18A retrospective grid. No clock access and no live fallback."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Sequence

from .clock_closure import number
from .current_projection import HZ, RATE, TICK
from .joint_fit import Point
from .joint_replay import Event, Window, windows
from .progression import A, B, Law, PPM, UNIT
from .recent_anchors import CAPS, TTL
from .station_handoff import require

STEP = HZ // 40
LAGS_MS = (0, 250, 500, 1000, 1500)


def _interval(a: Point, b: Point, t: int, jump: int) -> tuple[int, int] | None:
    """Outer TSF range in ps times PPM. The prefix checks joint feasibility separately."""
    if not a.hi <= t <= b.lo:
        return None
    ds = b.soc - a.soc
    low, high = (ds - 1) * A, (ds + 1) * B
    # Intersect each closed host window with the translation of the OTHER
    # raw window by the allowed simultaneous SoC increment.
    al = max(a.lo * TICK, b.lo * TICK - high)
    ah = min(a.hi * TICK, b.hi * TICK - low)
    bl = max(b.lo * TICK, a.lo * TICK + low)
    bh = min(b.hi * TICK, a.hi * TICK + high)
    if al > ah or bl > bh:
        return None
    x = t * TICK
    slow, fast = PPM - RATE, PPM + RATE
    # A differential phase allowance on each projection. Neither side
    # contributes an independent correction to the other's estimate.
    lo = max(a.tsf * UNIT + (x - ah) * slow, b.tsf * UNIT - (bh - x) * fast)
    hi = min(a.tsf * UNIT + (x - al) * fast, b.tsf * UNIT - (bl - x) * slow)
    lo -= jump * UNIT
    hi += (1 + jump) * UNIT
    return (lo, hi) if lo <= hi else None


class _Replay:
    """Index the status at each Q, including a slot for each revoked receipt."""

    def __init__(
        self,
        events: Sequence[Event],
        ready: Sequence[int],
        rows: list[Window],
        jump: int,
    ) -> None:
        self.jump = jump
        self.rows = rows
        self.ready = ready
        self.receipts = [e.q for e in events]
        self.starts = [w.p.lo for w in rows]
        self.index = {v.q: i for i, v in enumerate(rows)}
        self.admitted = [False] * len(rows)
        self.conflict = [False] * len(rows)
        self.absent = ["revoked" if e.p is None else "expired" for e in events]
        epoch = 0
        for event, done in zip(events, ready, strict=True):
            i = self.index.get(event.q)
            if i is None:
                continue
            w = rows[i]
            # Epoch transitions are receipt-based even when work is superseded.
            if w.epoch != epoch:
                epoch = w.epoch
                fit = Law(RATE, jump, "simultaneous")
                failed = False
            if done >= w.stop:
                continue
            self.admitted[i] = True
            p = w.p
            prev = fit.last
            if not failed:
                failed = (
                    prev is not None and (p.tsf <= prev.tsf or p.soc <= prev.soc)
                ) or not fit.advance(p)
            self.conflict[i] = failed

    def query(self, t: int, issue: int) -> int | str:
        """Scaled width or exclusive refusal reason for one in-session issue."""
        k = bisect_right(self.receipts, issue) - 1
        if k < 0:
            return "startup"
        i = self.index.get(self.receipts[k])
        if i is None:
            return self.absent[k]
        latest = self.rows[i]
        # Receipt immediately blocks the old answer. Before completion even
        # the precomputed failure status of the new prefix is unavailable.
        if issue >= latest.p.lo + TTL:
            return "expired"
        if issue < self.ready[k]:
            return "pending"
        if not self.admitted[i]:
            raise ArithmeticError("completion beyond active receipt")
        if self.conflict[i]:
            return "contradiction"
        # Search only through the admitted issue-time prefix. A later valid
        # row can expose a contradiction but cannot narrow the pair's interval.
        j = bisect_left(self.starts, t, 1, i + 1)
        if j > i:
            return "no_pair"
        left, right = self.rows[j - 1], self.rows[j]
        if left.epoch != latest.epoch:
            return "epoch"
        if not self.admitted[j - 1] or not self.admitted[j]:
            return "discarded"
        if issue >= left.p.lo + TTL:  # The later submission expires later.
            return "expired"
        if t < left.p.hi:
            return "unbracketed"
        result = _interval(left.p, right.p, t, self.jump)
        if result is None:
            return "contradiction"
        return result[1] - result[0]


def _score(model: _Replay, start: int, end: int, shift: int, lag_ms: int) -> dict:
    grid = range(start + shift, end, STEP)
    lag = lag_ms * (HZ // 1000)
    reasons: Counter[str] = Counter()
    midpoint = dict.fromkeys(CAPS, 0)
    guard = dict.fromkeys(CAPS, 0)
    longest = dict.fromkeys(CAPS, 0)
    cursor = dict.fromkeys(CAPS, 0)
    for n, t in enumerate(grid):
        issue = t + lag
        width = model.query(t, issue) if issue < end else "tail"
        if isinstance(width, str):
            reasons[width] += 1
            continue
        for limit in CAPS:
            if width < 2 * limit * UNIT:
                midpoint[limit] += 1
            if width < (2 * limit - 1) * UNIT:
                guard[limit] += 1
                longest[limit] = max(longest[limit], n - cursor[limit])
                cursor[limit] = n + 1
    total = len(grid)
    unavailable = sum(reasons.values())
    return dict(
        shift_ticks=shift,
        jump_us=model.jump,
        lag_ms=lag_ms,
        total=total,
        exposed=total - unavailable,
        unavailable=unavailable,
        reasons=dict(reasons),
        thresholds={
            str(m): dict(
                midpoint=midpoint[m],
                guard=guard[m],
                longest_guard_miss=max(longest[m], total - cursor[m]),
            )
            for m in CAPS
        },
    )


def run(
    start: int, end: int, events: Sequence[Event], ready: Sequence[int]
) -> list[dict]:
    """Absolute serial completion marks including revocations. Counts in grid points."""
    require(len(events) == len(ready), "missing completion marks")
    previous = -1
    for event, done in zip(events, ready, strict=True):
        require(
            isinstance(event, Event)
            and number(done)
            and done >= max(event.q, previous),
            "invalid serial completion",
        )
        previous = done
    rows = windows(start, end, events)
    result = []
    for jump in (25, 0):
        model = _Replay(events, ready, rows, jump)
        for shift in (0, STEP // 2):
            for lag in LAGS_MS:
                result.append(_score(model, start, end, shift, lag))
    return result
