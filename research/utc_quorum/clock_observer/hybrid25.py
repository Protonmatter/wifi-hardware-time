"""B14.25B. Independent reconstruction of observation sets, waits and delivery."""

from __future__ import annotations
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass, replace
import os

from . import labels22 as labels, pace23 as queue, pace24 as prior
from .clock_closure import number
from .labels22 import DELAY, LAG, TTL, check
from .pace23 import HZ, Row, _distribution
from .pace24 import LENGTH
from .station_handoff import require
from .validation18 import LIMIT, Stream

WAIT, READY, HYBRID = range(3)
MODES = ("wait", "ready", "hybrid")
RESERVE = 100_000


@dataclass(frozen=True)
class Trial:
    stream: Stream
    mode: int = HYBRID
    first: int = 1
    count: int = 120
    radius: int = 500
    stride: int = 0
    extra: int = 0
    stall_id: int = 0
    stall_ticks: int = 0
    real: bool = False

    def __post_init__(self) -> None:
        require(
            number(self.mode)
            and self.mode <= HYBRID
            and number(self.radius)
            and 1 <= self.radius <= 500
            and number(self.extra)
            and self.extra <= 3000000
            and number(self.stride)
            and self.stride in (0, 1, 2, 5)
            and bool(self.extra) == bool(self.stride)
            and isinstance(self.stream, Stream)
            and self.stream.end <= LIMIT - LAG - 3000000,
            "comparison bounds",
        )
        self.base()

    def base(self) -> prior.Trial:
        return prior.Trial(
            self.stream,
            first=self.first,
            count=self.count,
            stall_id=self.stall_id,
            stall_ticks=self.stall_ticks,
            real=self.real,
        )

    def request(self) -> str:
        b = self.base()
        head = (
            int(self.real),
            self.first,
            self.count,
            self.stall_id,
            self.stall_ticks,
            self.mode,
            self.stride,
            self.extra,
        )
        return (
            " ".join(map(str, head))
            + "\n"
            + labels.Job(
                self.stream, tuple(b.grid), lag=LENGTH, radius=self.radius
            ).request()
        )


def _interval(
    t: Trial, x: int, ids: list[int], active: list[int], state: str
) -> tuple[str, int, int]:
    if state != "active":
        return state, 0, 0
    if not ids:
        return "unverified", 0, 0
    anchors = []
    for i in ids:
        p = t.stream.events[i].p
        if p is None or i not in active:
            raise ArithmeticError("inactive member")
        anchors.append(labels.exact.Anchor(2 * p.lo, 2 * p.hi, p.tsf))
    v = labels.exact.interval(tuple(anchors), x, "intersection")
    if v is None:
        return "contradiction", 0, 0
    lo, hi = (int(k * labels.exact.US) for k in v)
    return (
        ("ok", lo, hi)
        if hi - lo < (2 * t.radius - 1) * labels.exact.US
        else ("wide", 0, 0)
    )


def _one(
    t: Trial, r: Row, starts: dict[int, int], dues: list[int], tokens: list[str]
) -> dict:
    c = r.x + LENGTH
    horizon = c + RESERVE
    active = []
    if r.deadline >= t.stream.end:
        state = "tail"
    else:
        for i in range(r.prefix - 1, -1, -1):
            p = t.stream.events[i].p
            if p is None or p.lo + TTL <= c:
                break
            active.append(i)
        active.reverse()
        state = (
            "unsupported" if not active or r.x < starts[active[-1] + 1] else "active"
        )
    full = [i for i in active if t.stream.events[i].q + DELAY < c]
    ready = [i for i in full if dues[i] <= c]
    nominal = _interval(t, r.x, full, active, state)
    frozen = _interval(t, r.x, ready, active, state)
    wake = max((dues[i] for i in full), default=0) if t.mode == WAIT else 0
    last = r.frontier
    complete = False
    check(4 <= len(tokens) <= 68 and len(tokens) % 4 == 0, "iteration count")
    for j in range(0, len(tokens), 4):
        mark, mask, target = queue._numbers(tokens[j : j + 3])
        check(
            not complete and wake == target and max(wake, last) <= mark <= r.computed,
            "wake chronology",
        )
        if not t.real:
            check(mark == max(wake, last), "virtual wake")
        if j == 0:
            check(r.begin == mark, "initial work time")
        bound = (mark, c, min(mark, horizon))[t.mode]
        chosen = [i for i in full if dues[i] <= bound]
        check(set(ready) <= set(chosen) <= set(full), "selection envelope")
        result = _interval(t, r.x, chosen, active, state)
        check(
            tokens[j + 3] == result[0]
            and mask == sum(1 << k for k, i in enumerate(active) if i in chosen),
            "membership",
        )
        pending = [dues[i] for i in full if i not in chosen]
        complete = (
            t.mode != HYBRID
            or result[0] not in ("wide", "unverified")
            or not pending
            or bound == horizon
        )
        if not complete:
            wake = min(horizon, min(pending))
        last = mark
    check(
        complete
        and r.label == result
        and last <= r.computed <= r.push
        and r.ready == max((dues[i] for i in chosen), default=0),
        "outcome or unaccounted refinement",
    )
    if not t.real:
        check(last == r.computed == r.push, "virtual processing")
    if nominal[0] == result[0] == "ok":
        check(
            result[1] <= nominal[1] <= nominal[2] <= result[2], "excluded nominal set"
        )
    if frozen[0] == result[0] == "ok":
        check(frozen[1] <= result[1] <= result[2] <= frozen[2], "wider refinement")
    return dict(
        nominal=nominal[0],
        frozen=frozen[0],
        chosen=len(chosen),
        remaining=len(full) - len(chosen),
        evaluations=len(tokens) // 4,
        last_scan=last,
        hidden=nominal[0] == "contradiction" and result[0] != "contradiction",
        width_ps=result[2] - result[1] if result[0] == "ok" else None,
        baseline_ps=nominal[2] - nominal[1] if nominal[0] == "ok" else None,
    )


def audit(t: Trial, wire: str, *, request: str | None = None) -> dict:
    # P25 does not echo the mode. Timed evidence requires the request
    # supplied to the executable or verified by the reservation and roster.
    if t.real or request is not None:
        check(request == t.request(), "missing or mismatched trial request")
    check(wire.isascii() and wire.endswith("\n") and len(wire) <= 4000000, "wire")
    base = t.base()
    times = [e.q for e in t.stream.events]
    start = bisect_left(times, base.targets[0])
    stop = bisect_right(times, base.targets[-1] + LENGTH)
    lines = wire[:-1].split("\n")
    hz = 10**9 if t.real and os.name != "nt" else HZ
    check(
        len(lines) == 2 + stop - start + t.count
        and lines[0]
        == f"P25 {hz} {t.first} {t.count} {start} {t.mode} {t.radius} {t.stride} {t.extra}",
        "roster",
    )
    receipts = times[:start]
    dues = [q + DELAY + 1 for q in receipts]
    positives = 0
    for i in range(start, stop):
        line = lines[1 + i - start].split(" ")
        check(len(line) == 4 and line[:2] == ["Q", str(i + 1)], "arrival index")
        stamp, due = queue._numbers(line[2:])
        p = t.stream.events[i].p
        expected = 0
        if p is not None and p.lo + TTL > times[i]:
            extra = t.extra if t.stride and positives % t.stride == 0 else 0
            expected = stamp + DELAY + extra + 1
            positives += 1
        check(due == expected and due <= LIMIT, "validation time")
        receipts.append(stamp)
        dues.append(due)
    starts = {i: a for a, _, ids in labels._epochs(t.stream) for i in ids}
    rows = []
    meta = []
    for j, x in enumerate(base.targets):
        v = lines[1 + stop - start + j].split(" ")
        check(len(v) >= 22, "short event")
        row = queue._row(" ".join(v[:18]))
        check(
            (row.id, row.x, row.prefix)
            == (t.first + j, x, bisect_right(times, x + LENGTH)),
            "event identity",
        )
        meta.append(_one(t, row, starts, dues, v[18:]))
        rows.append(row)
    peak = prior._dispatch(base, rows, times, receipts, start)
    depth = queue._sink(base, rows)
    check(lines[-1] == f"S {peak} {depth}", "capacity")
    scored = [
        replace(row, state="inconsistent") if m["hidden"] else row
        for row, m in zip(rows, meta, strict=True)
    ]
    enabled = [r for r in scored if r.credited]
    drops = [r.id for r in scored if not r.pop_seq]
    waits = [
        r.id
        for r, m in zip(rows, meta, strict=True)
        if m["evaluations"] > 1 or (t.mode == WAIT and r.ready > r.frontier)
    ]
    credited = [r.id for r in enabled]
    changes = Counter(r.disposition for r in scored)
    assert_count = sum(changes.values())
    check(assert_count == t.count and changes["early"] == len(enabled), "accounting")
    ids = [r.id for r in scored if r.credited]
    gaps = [b - a - 1 for a, b in zip([t.first - 1] + ids, ids + [t.first + t.count])]
    delays = [r.done - r.deadline for r in rows if r.pop_seq]
    waited = [m["last_scan"] - r.frontier for r, m in zip(rows, meta, strict=True)]
    check(all(0 <= v for v in waited), "work intervals")
    return dict(
        policy=MODES[t.mode],
        first=t.first,
        offered=t.count,
        radius_us=t.radius,
        extra_ticks=t.extra,
        stride=t.stride,
        stall_position=t.stall_id,
        scheduled_end=t.first + t.count - 1,
        credited=len(enabled),
        credited_ids=credited,
        eligible=sum(r.state == "ok" for r in rows),
        passes=200 * len(enabled) >= 199 * t.count
        and not any(m["nominal"] == "contradiction" for m in meta),
        dispositions=dict(changes),
        dropped=drops,
        hidden=[r.id for r, m in zip(rows, meta, strict=True) if m["hidden"]],
        raw_early=sum(r.credited for r in rows),
        nominal_conflicts=sum(m["nominal"] == "contradiction" for m in meta),
        wait_ids=waits,
        refined=sum(m["evaluations"] > 1 for m in meta),
        improved=sum(
            m["frozen"] != "ok" and r.state == "ok"
            for r, m in zip(scored, meta, strict=True)
        ),
        unavailable=sum(
            m["nominal"] == "ok" and r.state != "ok"
            for r, m in zip(scored, meta, strict=True)
        ),
        peak_pending=peak,
        peak_waiting=depth,
        max_consecutive_unserved=max(gaps),
        next_after_stall=(
            next((r.id for r in enabled if r.id >= t.first + t.stall_id), None)
            if t.stall_id and rows[t.stall_id - 1].pop_seq
            else None
        ),
        widths=[m["width_ps"] for m in meta],
        delay_ticks=_distribution(delays),
        frontier_ticks=_distribution(
            [r.frontier - min(r.x + LENGTH, t.stream.end) for r in rows]
        ),
        to_final_scan_ticks=_distribution(waited),
        release_ticks=[r.done - r.deadline if r.pop_seq else None for r in rows],
    )
