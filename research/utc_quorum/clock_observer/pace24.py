"""B14.24B. Audit both validation masks on the same paced receipt history."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass, replace
import os

from . import labels22, pace23
from .clock_closure import number
from .labels22 import DELAY, LAG, TTL, Job, check
from .pace23 import HZ, Row, _distribution, _numbers
from .station_handoff import require
from .validation18 import LIMIT, Stream

MARGIN = 200_000
LENGTH = LAG - MARGIN
WAIT, READY = 0, 1
POLICIES = ("wait", "ready")


@dataclass(frozen=True)
class Trial(pace23.Trial):
    margin: int = MARGIN
    policy: int = WAIT
    extra_id: int = 0  # Global, one-based source index, unlike the local stall ID.
    extra_ticks: int = 0

    def __post_init__(self) -> None:
        require(
            isinstance(self.stream, Stream)
            and self.stream.end <= LIMIT - LAG
            and type(self.real) is bool
            and all(
                number(v)
                for v in (
                    self.margin,
                    self.first,
                    self.count,
                    self.stall_id,
                    self.stall_ticks,
                    self.policy,
                    self.extra_id,
                    self.extra_ticks,
                )
            )
            and self.margin == MARGIN
            and self.policy in (WAIT, READY)
            and 1 <= self.count <= 1200
            and self.first >= 1
            and self.first + self.count - 1 <= len(self.grid) <= 100_000
            and (
                (self.stall_id, self.stall_ticks) == (0, 0)
                or 1 <= self.stall_id <= self.count
                and 1 <= self.stall_ticks <= 6_000_000
            )
            and (
                (self.extra_id, self.extra_ticks) == (0, 0)
                or 1 <= self.extra_id <= len(self.stream.events)
                and 1 <= self.extra_ticks <= 6_000_000
            ),
            "invalid paced comparison",
        )
        Job(self.stream, lag=LENGTH)
        if self.extra_id:
            e = self.stream.events[self.extra_id - 1]
            require(
                e.p is not None
                and self.targets[0] <= e.q <= self.targets[-1] + LENGTH
                and e.q < e.p.lo + TTL,
                "ineligible delay injection",
            )

    def request(self) -> str:
        head, body = super().request().split("\n", 1)
        return f"{head} {self.policy} {self.extra_id} {self.extra_ticks}\n{body}"


@dataclass(frozen=True)
class Decision:
    mask: int
    due: int
    state: str
    low: int = 0
    high: int = 0
    injected: bool = False

    @property
    def wire(self) -> tuple[str, int, int]:
        return (
            (self.state, self.low, self.high)
            if self.state == "ok"
            else (self.state, 0, 0)
        )


def _decisions(
    t: Trial, x: int, prefix: int, receipts: list[int], starts: dict[int, int]
) -> tuple[Decision, Decision]:
    if x + LAG >= t.stream.end:
        return (Decision(0, 0, "tail"),) * 2
    c = x + LENGTH
    # Look backwards from Q<=C, ignoring neither unvalidated resets nor TTL.
    active = []
    for i in range(prefix - 1, -1, -1):
        e = t.stream.events[i]
        p = e.p
        if p is None or p.lo + TTL <= c:
            break
        due = receipts[i] + DELAY + (t.extra_ticks if i + 1 == t.extra_id else 0) + 1
        check(due <= LIMIT, "validation overflow")
        active.append((i + 1, e.q, p, due))
    active.reverse()
    check(len(active) <= 16, "active capacity")

    def select(policy: int) -> Decision:
        mask = due = 0
        injected = False
        lows: list[int] = []
        highs: list[int] = []
        for bit, (index, q, p, v) in enumerate(active):
            if (q + DELAY + 1 if policy == WAIT else v) > c:
                continue
            mask |= 1 << bit
            injected |= index == t.extra_id
            due = max(due, v)
            # Signed millionths of a microsecond. Account for the entire TSF bin.
            a, b = x - p.hi, x - p.lo
            lows.append((p.tsf - 25) * 1_000_000 + 100_000 * a - 20 * abs(a))
            highs.append((p.tsf + 26) * 1_000_000 + 100_000 * b + 20 * abs(b))
        if not active or x < starts[active[-1][0]]:
            return Decision(mask, due, "unsupported", injected=injected)
        if not mask:
            return Decision(mask, due, "unverified")
        low, high = max(lows), min(highs)
        state = (
            "contradiction"
            if low > high
            else "wide"
            if high - low >= 999_000_000
            else "ok"
        )
        return Decision(mask, due, state, low, high, injected)

    a, b = select(WAIT), select(READY)
    check(b.mask & ~a.mask == 0 and b.due <= c and b.due <= a.due, "validation subset")
    if b.mask and b.state != "unsupported":
        check(b.low <= a.low and b.high >= a.high, "narrowed subset")
    return a, b


def _dispatch(
    t: Trial, rows: list[Row], times: list[int], receipts: list[int], warm: int
) -> int:
    steps = [
        (times[i], 0, i, receipts[i], receipts[i]) for i in range(warm, len(receipts))
    ]
    for i, r in enumerate(rows):
        c = min(r.x + LENGTH, t.stream.end)
        steps.extend(
            ((r.x, 2, i, r.admission, r.admission), (c, 1, i, r.frontier, r.push))
        )
    last = peak = pending = 0
    for target, kind, _, start, end in sorted(steps):
        check(max(last, target) <= start <= end <= LIMIT, "dispatch order")
        check(t.real or start == max(last, target), "simulated backlog")
        last = end
        pending += (0, -1, 1)[kind]
        check(0 <= pending <= 16, "pending capacity")
        peak = max(peak, pending)
    check(not pending, "undrained input")
    return peak


def audit(t: Trial, wire: str) -> dict:
    check(
        0 < len(wire) <= 2_000_000 and wire.isascii() and wire.endswith("\n"), "frame"
    )
    lines = wire[:-1].split("\n")
    events = t.stream.events
    times = [e.q for e in events]
    warm = bisect_left(times, t.targets[0])
    stop = bisect_right(times, t.targets[-1] + LENGTH)
    hz = 1_000_000_000 if t.real and os.name != "nt" else HZ
    check(
        len(lines) == stop - warm + t.count + 2
        and lines[0] == f"P24 {hz} {t.first} {t.count} {warm} {t.policy}",
        "roster",
    )
    receipts = times[:warm]
    for i, line in enumerate(lines[1 : 1 + stop - warm], warm):
        tokens = line.split(" ")
        check(len(tokens) == 3 and tokens[:2] == ["Q", str(i + 1)], "receipt identity")
        receipts.extend(_numbers(tokens[2:]))
    # Epoch starts concern represented support. Do not move them when dropping
    # individual positive constraints. Compare WAIT to the older slice oracle.
    starts = {i: first for first, _, ids in labels22._epochs(t.stream) for i in ids}
    nominal = pace23._labels(t, MARGIN)
    rows: list[Row] = []
    scored: list[Row] = []
    changed: list[int] = []
    widened: list[int] = []
    lost: list[int] = []
    hidden: list[int] = []
    transitions: Counter[str] = Counter()
    widths: list[int] = []
    prepared: list[int] = []
    due_wait: list[int] = []
    injection = None
    for i, (x, line) in enumerate(
        zip(t.targets, lines[-1 - t.count : -1], strict=True)
    ):
        fields = line.split(" ")
        check(len(fields) == 20, "event frame")
        r = pace23._row(" ".join(fields[:18]))
        mask, mark = _numbers(fields[18:])
        n = bisect_right(times, x + LENGTH)
        check((r.id, r.x, r.prefix) == (t.first + i, x, n), "event identity or prefix")
        a, b = _decisions(t, x, n, receipts, starts)
        # An intervening reset, expiration or the original tail can remove
        # a positive before it is first selected by the nominal WAIT policy.
        if injection is None and a.injected:
            injection = r.id
        d = (a, b)[t.policy]
        check(
            a.wire == nominal[i]
            and (mask, r.ready, r.label) == (d.mask, d.due, d.wire),
            "mask, due or interval",
        )
        check(
            r.frontier <= mark and max(mark, d.due) <= r.begin <= r.computed <= r.push,
            "producer marks",
        )
        if not t.real:
            check(
                mark == r.frontier
                and r.begin == r.computed == r.push == max(mark, d.due),
                "simulated validation",
            )
        prepared.append(mark)
        due_wait.append(max(0, a.due - mark))
        transitions[f"{a.state}->{b.state}"] += 1
        if a.mask != b.mask:
            changed.append(r.id)
        if a.state == "ok" and b.state != "ok":
            lost.append(r.id)
        if a.state == b.state == "ok":
            delta = b.high - b.low - (a.high - a.low)
            widths.append(delta)
            if delta:
                widened.append(r.id)
        masked = a.state == "contradiction" and b.state != "contradiction"
        if masked:
            hidden.append(r.id)
        rows.append(r)
        scored.append(
            replace(r, state="inconsistent") if masked and t.policy == READY else r
        )
    pending = _dispatch(t, rows, times, receipts, warm)
    depth = pace23._sink(t, rows)
    check(lines[-1] == f"S {pending} {depth}", "queue peaks")
    report = pace23._summary(
        t, scored, [receipts[i] - times[i] for i in range(warm, stop)]
    )
    waits = [r.id for r, m in zip(rows, prepared, strict=True) if r.ready > m]
    after = [r for r in rows if injection is not None and r.id > injection]
    report["ticks"].update(
        preparation=_distribution(
            [m - r.frontier for m, r in zip(prepared, rows, strict=True)]
        ),
        required_after_preparation=_distribution(
            [max(0, r.ready - m) for m, r in zip(prepared, rows, strict=True)]
        ),
        prepared_to_begin=_distribution(
            [r.begin - m for m, r in zip(prepared, rows, strict=True)]
        ),
        dispatch_after_due=_distribution(
            [r.begin - max(m, r.ready) for m, r in zip(prepared, rows, strict=True)]
        ),
        post_injection_frontier_lateness=_distribution(
            [r.frontier - min(r.x + LENGTH, t.stream.end) for r in after]
        ),
    )
    return dict(
        **report,
        counter_hz=hz,
        warm=warm,
        policy=POLICIES[t.policy],
        extra_id=t.extra_id,
        extra_ticks=t.extra_ticks,
        injection_first_nominal_id=injection,
        injection_next_credit=next(
            (
                r.id
                for r in scored
                if injection is not None and r.id > injection and r.credited
            ),
            None,
        ),
        required_wait_ids=waits,
        # Original consecutive IDs, including refused or dropped candidates.
        width_millionths_us=[
            r.high - r.low if r.state == "ok" else None for r in scored
        ],
        withdrawals=sum(e.p is None for e in events[warm:stop]),
        peak_pending=pending,
        peak_waiting=depth,
        candidates=dict(Counter(r.state for r in rows)),
        raw_early=sum(r.credited for r in rows),
        credited_ids=[r.id for r in scored if r.credited],
        late_ok=[
            r.id for r in rows if r.state == "ok" and r.pop_seq and r.done > r.deadline
        ],
        tied_ok=[
            r.id for r in rows if r.state == "ok" and r.pop_seq and r.done == r.deadline
        ],
        same_wire=dict(
            transitions=dict(transitions),
            changed_mask=changed,
            lost=lost,
            widened=widened,
            hidden_contradictions=hidden,
            paired_width_increase_millionths_us=_distribution(widths),
            wait_required_after_preparation=_distribution(due_wait),
        ),
    )
