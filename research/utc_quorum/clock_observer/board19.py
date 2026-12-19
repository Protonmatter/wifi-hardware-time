"""B14.19A. Independent integer audit for the publication-to-use replay."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from . import validation18 as ref
from .capture import sha
from .joint_replay import windows, Window
from .ordered_transfer import Exposure
from .progression import Law
from .station_handoff import require

STAGES = (
    "invalidated",
    "prepared",
    "visible",
    "notify",
    "wake",
    "event",
    "lookup_return",
    "validate_begin",
    "validate_return",
    "end",
)
STATUS = ("ok", "revoked", "stale", "ended", "wide", "expired", "busy")
SELFTEST = "1 0 1 3\n0 0 0 0 0\n"


def request(s: ref.Stream, mode: int) -> str:
    require(
        ref.number(mode) and mode <= 2 and (mode != 2 or len(s.events) <= 100),
        "invalid mode",
    )
    header = f"{len(s.events)} {s.start} {s.end} {mode}"
    rows = []
    for v in s.events:
        p = v.p
        fields = (p.lo, p.hi, p.tsf, p.soc) if p is not None else (0, 0, 0, 0)
        rows.append(" ".join(map(str, (v.q, *fields))))
    return "\n".join([header, *rows, ""])


def stamp(q: int, ns: int) -> int:
    require(ref.number(q) and ref.number(ns) and ns <= ref.LIMIT, "clock input")
    mark = q + (ns + 99) // 100 + 1
    require(mark <= ref.LIMIT, "mark overflow")
    return mark


@dataclass(frozen=True)
class Attempt:
    marks: tuple[int, ...]
    event: int
    end: int
    status: str
    gen: int
    epoch: int
    suffix: int
    lo: int
    hi: int
    cutoff: int


def parse(s: ref.Stream, wire: str) -> tuple[list[Attempt], list[list[str]]]:
    require(
        0 < len(wire) <= 80_000_000 and wire.endswith("\n") and wire.isascii(),
        "transcript",
    )
    lines = iter(wire[:-1].split("\n"))
    raw = []
    attempts = []
    for i, e in enumerate(s.events, 1):
        row = next(lines, "").split(" ")
        require(
            len(row) == 21 and row[:2] == ["A", str(i)] and row[14] in STATUS, "attempt"
        )
        for token in row[2:14] + row[15:]:
            require(0 < len(token) <= 56 and str(int(token)) == token, "integer")
        marks = tuple(map(int, row[2:12]))
        require(
            0 <= marks[0] and sorted(marks) == list(marks) and marks[-1] <= ref.LIMIT,
            "mark order",
        )
        a = Attempt(marks, int(row[12]), int(row[13]), row[14], *map(int, row[15:]))
        require(
            a.gen == i
            and a.event == stamp(e.q, marks[5])
            and a.end == stamp(e.q, marks[-1]),
            "wrong domain",
        )
        if i < len(s.events):
            require(a.end < s.events[i].q, "attempt would overlap next receipt")
        attempts.append(a)
        record = next(lines, "")
        tokens = record.split(" ")
        require(
            len(tokens) == 5
            and 0 < len(tokens[-1]) <= 2
            and 0 <= int(tokens[-1]) <= 16,
            "cut count",
        )
        raw.append(record)
        raw.extend(next(lines, "") for _ in range(int(tokens[-1])))
    require(next(lines, None) is None, "extra record")
    costs, visible, groups = ref.parse(s, "\n".join(raw) + "\n")
    for e, t, x, y in zip(s.events, attempts, costs, visible, strict=True):
        require(t.marks[2] == x and stamp(e.q, x) == y, "publication mark")
    return attempts, groups


def ticket(
    active: list[Window], a: Attempt, end: int
) -> tuple[str, int, int, int, int]:
    """Compute the ticket at the reader mark and the result at caller completion."""
    if a.event >= end:
        return ("ended", 0, 0, 0, 0)
    remain = [w for w in active if w.p.lo + ref.TTL > a.event]
    if not remain:
        return ("stale", 0, 0, 0, 0)
    fit = Law(200, 25, "simultaneous")
    for w in remain:
        require(fit.advance(w.p), "bad reader history")
    band = fit.bound(a.event)
    n = min(end, remain[0].p.lo + ref.TTL) - a.event
    available = band.below(999 * ref.US * band.scale, n)
    if not available:
        return ("wide", 0, 0, 0, 0)
    cutoff = a.event + available
    if a.end >= cutoff:
        return ("expired", 0, 0, 0, 0)
    return "ok", len(active) - len(remain), band.lo, band.hi, cutoff


def validate(s: ref.Stream, attempts: list[Attempt], groups: list[list[str]]) -> dict:
    rows = {w.q: w for w in windows(s.start, s.end, s.events)}
    ready = [stamp(e.q, a.marks[2]) for e, a in zip(s.events, attempts, strict=True)]
    report = ref.verify(s, ref.PRIMARY, ready, groups)
    active: list[Window] = []
    epoch = 0
    for i, (e, a) in enumerate(zip(s.events, attempts, strict=True)):
        row = rows.get(e.q)
        if row is None:
            active.clear()
            result = ("revoked" if e.p is None else "stale", 0, 0, 0, 0)
        else:
            if row.epoch != epoch:
                active.clear()
            epoch = row.epoch
            # Store exactly the plan at Q. Suffix indexes refer to this array.
            active = [x for x in active if x.p.lo + ref.TTL > row.q] + [row]
            result = ticket(active, a, s.end)
        if a.epoch != (row.epoch if row else 0):
            raise ArithmeticError("cross-epoch receipt")
        if a.status == "busy":
            result = ("busy", 0, 0, 0, 0)
        if result != (a.status, a.suffix, a.lo, a.hi, a.cutoff):
            raise ArithmeticError(
                f"attempt {i+1}, expected {result[0]}, observed {a.status}"
            )
    return report


def clipped(
    s: ref.Stream, groups: list[list[str]], opens: Sequence[int], allow: Sequence[bool]
) -> dict:
    """Score validated support intervals, delayed once per generation. No reader retry."""
    counters = {(m, g): Exposure(s.start) for m in ref.CAPS for g in (0, 1)}
    for chunk, t, ok in zip(groups, opens, allow, strict=True):
        require(ref.number(t) and type(ok) is bool, "clip")
        if not ok:
            continue
        for row in chunk:
            p = row.split()
            left = int(p[1])
            for counter, n in zip(counters.values(), map(int, p[-6:]), strict=True):
                counter.add(max(left, t), left + n)
    total = s.end - s.start
    result = {}
    for m in ref.CAPS:
        a, b = (counters[m, k].summary(s.start, s.end) for k in (0, 1))
        result[str(m)] = dict(
            midpoint=a["ticks"],
            gap=a["gap"],
            guard=b["ticks"],
            guard_gap=b["gap"],
            pass_guard=200 * b["ticks"] >= 199 * total,
        )
    return result


def exposure(
    s: ref.Stream, groups: list[list[str]], attempts: Sequence[Sequence[Attempt]]
) -> dict:
    pub = []
    end = []
    accepted = []
    for e, items in zip(s.events, zip(*attempts, strict=True), strict=True):
        pub.append(max(stamp(e.q, a.marks[2]) for a in items))
        end.append(max(a.end for a in items))
        accepted.append(all(a.status == "ok" for a in items))
    all_rows = [True] * len(s.events)
    return dict(
        publish=clipped(s, groups, pub, all_rows),
        use=clipped(s, groups, end, all_rows),
        confirmed=clipped(s, groups, end, accepted),
    )


def distribution(attempts: Sequence[Attempt]) -> dict:
    """One sample per event, including actual refusals."""
    stats = {
        k: ref.summary([a.marks[n] for a in attempts]) for n, k in enumerate(STAGES)
    }
    for name, start, stop in (
        ("fit", 0, 1),
        ("commit", 1, 2),
        ("wake_wait", 3, 4),
        ("lookup", 5, 6),
        ("validation", 7, 8),
        ("read_to_end", 5, 9),
    ):
        stats[name] = ref.summary([a.marks[stop] - a.marks[start] for a in attempts])
    return stats


def evaluate(s: ref.Stream, wires: Sequence[str]) -> dict:
    """Use the first validated plan to clip per-ID maxima, never mix event identities."""
    require(0 < len(wires) <= 3, "run count")
    attempts = []
    runs: list[dict] = []
    first = []
    for raw in wires:
        trial, groups = parse(s, raw)
        reference = validate(s, trial, groups)
        if not runs:
            first = groups
        cov = exposure(s, groups, [trial])
        for m, item in cov["publish"].items():
            before = reference["thresholds"][m]
            if (item["midpoint"], item["guard"], item["guard_gap"]) != (
                before["ticks"],
                before["guard"],
                before["guard_gap"],
            ):
                raise ArithmeticError("publication discrepancy")
        runs.append(
            dict(
                status=dict(Counter(a.status for a in trial)),
                ns=distribution(trial),
                coverage=cov,
                digest=sha(raw.encode()),
                pieces=reference["pieces"],
            )
        )
        attempts.append(trial)
    maximum = exposure(s, first, attempts)
    return dict(
        ticks=s.end - s.start,
        rows=len(s.events),
        runs=runs,
        maxima=maximum,
        max_end_ns=ref.summary(
            [
                max(a.marks[-1] for a in records)
                for records in zip(*attempts, strict=True)
            ]
        ),
        input_sha256=sha(request(s, 0).encode("ascii")),
    )
