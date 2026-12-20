"""Pure reference and differential audit for the B14.18A serial worker."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from .capture import encode, sha
from .clock_closure import number
from .current_projection import US
from .joint_replay import Event, windows
from .ordered_transfer import Exposure
from .progression import Law, MODES
from .recent_anchors import CAPS, TTL
from .station_handoff import require

LIMIT = 2**63 - 1
SCENARIOS = (
    ("host", 25),
    ("simultaneous", 25),
    ("simultaneous", 0),
    ("either3", 25),
    ("skew10", 25),
)
PRIMARY = SCENARIOS[1]


@dataclass(frozen=True)
class Stream:
    start: int
    end: int
    events: tuple[Event, ...]

    def __post_init__(self) -> None:
        require(
            number(self.start)
            and number(self.end)
            and self.start < self.end <= LIMIT
            and type(self.events) is tuple
            and 0 < len(self.events) <= 10000,
            "session limits",
        )
        windows(self.start, self.end, self.events)
        for v in self.events:
            require(
                v.q >= self.start
                and (
                    v.p is None
                    or self.start <= v.p.lo <= LIMIT - TTL
                    and any((v.p.lo, v.p.hi, v.p.tsf, v.p.soc))
                ),
                "ambiguous record",
            )


def charge(stream: Stream, ns: Sequence[int]) -> list[int]:
    require(len(ns) == len(stream.events), "costs")
    finish = stream.start
    ready = []
    for event, cost in zip(stream.events, ns, strict=True):
        require(number(cost) and cost <= LIMIT, "elapsed ns")
        finish = max(finish, event.q) + (cost + 99) // 100 + 1
        require(finish <= LIMIT, "completion overflow")
        ready.append(finish)
    return ready


def request(
    stream: Stream, scenario: tuple[str, int], ready: Sequence[int] | None
) -> str:
    require(
        scenario in SCENARIOS and (ready is None or len(ready) == len(stream.events)),
        "schedule",
    )
    mode, jump = scenario
    lines = [
        f"{len(stream.events)} {stream.start} {stream.end} {MODES.index(mode)} {jump}"
    ]
    for i, event in enumerate(stream.events):
        if ready is not None:
            require(number(ready[i]) and event.q <= ready[i] <= LIMIT, "ready tick")
        lag = -1 if ready is None else ready[i] - event.q
        x = event.p
        columns = (0, 0, 0, 0) if x is None else (x.lo, x.hi, x.tsf, x.soc)
        lines.append(" ".join(map(str, (event.q, *columns, lag))))
    return "\n".join(lines) + "\n"


def parse(stream: Stream, wire: str) -> tuple[list[int], list[int], list[list[str]]]:
    """Do not trust native timestamps, lengths, grouping or trailing records."""
    require(wire.isascii() and wire.endswith("\n") and len(wire) <= 80_000_000, "frame")
    lines = iter(wire[:-1].split("\n"))
    durations = []
    ready = []
    groups = []
    for idx, event in enumerate(stream.events, 1):
        line = next(lines, "")
        cols = line.split(" ")
        require(
            len(cols) == 5
            and cols[:2] == ["R", str(idx)]
            and all(
                0 < len(x) <= 19 and x.isdecimal() and str(int(x)) == x
                for x in cols[2:]
            ),
            "result identity",
        )
        elapsed, when, n = map(int, cols[2:])
        require(
            elapsed <= LIMIT and event.q <= when <= LIMIT and n <= 16, "result timing"
        )
        durations.append(elapsed)
        ready.append(when)
        groups.append([next(lines, "") for _ in range(n)])
    require(next(lines, None) is None, "trailing record")
    return durations, ready, groups


def summary(values: Sequence[int]) -> dict:
    require(bool(values) and all(number(x) for x in values), "sample")
    x = sorted(values)
    return {
        name: x[(pct * len(x) + 99) // 100 - 1]
        for name, pct in (("p50", 50), ("p95", 95), ("p99", 99), ("max", 100))
    }


def verify(
    stream: Stream,
    scenario: tuple[str, int],
    ready: Sequence[int],
    groups: list[list[str]],
) -> dict:
    require(
        scenario in SCENARIOS and len(groups) == len(ready) == len(stream.events),
        "roster",
    )
    mode, jump = scenario
    rows = {w.q: w for w in windows(stream.start, stream.end, stream.events)}
    scores = {(m, u): Exposure(stream.start) for m in CAPS for u in (0, 1)}
    epoch = accepted = cuts = exposed = 0
    late = dict.fromkeys(("revocations", "stale", "ended", "superseded", "expired"), 0)
    active: list[int] = []
    for i, (e, done, lines) in enumerate(
        zip(stream.events, ready, groups, strict=True)
    ):
        require(number(done) and e.q <= done <= LIMIT, "completion")
        w = rows.get(e.q)
        if w is None or done >= w.stop:
            if lines:
                raise ArithmeticError("stale publication")
            if w is None:
                reason = "revocations" if e.p is None else "stale"
            elif w.stop == stream.end:
                reason = "ended"
            elif i + 1 < len(stream.events) and stream.events[i + 1].q == w.stop:
                reason = "superseded"
            else:
                reason = "expired"
            late[reason] += 1
            continue
        if epoch != w.epoch:
            prefix = Law(200, jump, mode)
            active.clear()
            epoch = w.epoch
        require(prefix.advance(w.p), "inconsistent prefix")
        active.append(i + 1)
        accepted += 1
        left = done
        check = []
        while left < w.stop:
            active = [
                j for j in active if rows[stream.events[j - 1].q].p.lo + TTL > left
            ]
            require(0 < len(active) <= 16, "capacity")
            fit = Law(200, jump, mode)
            for index in active:
                require(
                    fit.advance(rows[stream.events[index - 1].q].p), "inconsistent fit"
                )
            right = min(w.stop, rows[stream.events[active[0] - 1].q].p.lo + TTL)
            env = fit.bound(left)
            crossings = []
            for (goal, guard), score in scores.items():
                count = env.below((2 * goal - guard) * US * env.scale, right - left)
                score.add(left, left + count)
                crossings.append(count)
            check.append(
                " ".join(
                    map(
                        str,
                        (
                            "P",
                            left,
                            right,
                            env.lo,
                            env.hi,
                            len(active),
                            *active,
                            *crossings,
                        ),
                    )
                )
            )
            cuts += 1
            exposed += right - left
            left = right
        if check != lines:
            raise ArithmeticError(f"projection or crossing mismatch at record {i+1}")
    total = stream.end - stream.start
    thresholds = {}
    for goal in CAPS:
        a, b = scores[goal, 0], scores[goal, 1]
        result = a.summary(stream.start, stream.end)
        guarded = b.summary(stream.start, stream.end)
        thresholds[str(goal)] = dict(
            **result,
            guard=b.ticks,
            guard_gap=guarded["gap"],
            pass_guard=200 * b.ticks >= 199 * total,
            pass_midpoint=200 * a.ticks >= 199 * total,
        )
    return dict(
        mode=mode,
        jump_us=jump,
        total=total,
        admitted=accepted,
        **late,
        exposed=exposed,
        pieces=cuts,
        thresholds=thresholds,
        proof_sha256=sha(encode(groups)),
    )


def check_previous(result: dict, prior: dict) -> None:
    for name in ("exposed", "pieces", "total", "mode", "jump_us"):
        if result[name] != prior[name]:
            raise ArithmeticError("previous schedule mismatch")
    for m, fields in prior["recent"].items():
        if any(result["thresholds"][m][k] != v for k, v in fields.items()):
            raise ArithmeticError("previous coverage mismatch")
