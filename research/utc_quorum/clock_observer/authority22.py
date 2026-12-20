"""B14.22A. Independent check of delivered authority, source changes and timing."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from . import lease21 as lease
from .capture import sha
from .progression import Law, US
from .joint_replay import windows
from .station_handoff import require
from .validation18 import TTL, number, summary

STEP = lease.STEP
Action = lease.old.Action


@dataclass(frozen=True)
class Case:
    trial: lease.Trial
    guard: bool
    notices: tuple[tuple[int, int], ...]

    def __post_init__(self) -> None:
        require(
            type(self.guard) is bool
            and type(self.notices) is tuple
            and len(self.notices) <= 10000,
            "channel",
        )
        last = -1
        limit = 2 * max(self.eras(), default=0) + 1
        for due, token in self.notices:
            require(
                number(due)
                and number(token)
                and last <= due < self.trial.horizon
                and 2 <= token <= limit,
                "notice",
            )
            last = due

    def eras(self) -> list[int]:
        s = self.trial.stream
        entries = {w.q: w.epoch for w in windows(s.start, s.end, s.events)}
        return [entries.get(e.q, 0) for e in s.events]

    def request(self) -> str:
        first, *rows = self.trial.request().splitlines()
        body = [f"{first} {int(self.guard)} {len(self.notices)}"]
        body.extend(f"{v} {g}" for v, g in zip(rows, self.eras(), strict=True))
        body.extend(f"{t} {key}" for t, key in self.notices)
        return "\n".join([*body, ""])


@dataclass(frozen=True)
class Notice:
    due: int
    wake: int
    before: int
    after: int
    token: int
    resulting: int


def decode(
    job: Case, wire: str
) -> tuple[
    list[lease.old.Publication],
    list[list[Action]],
    lease.Fault | None,
    list[Notice],
    list[tuple[int, int, int]],
]:
    require(
        0 < len(wire) <= 40_000_000 and wire.isascii() and wire.endswith("\n"),
        "transcript",
    )
    lines = wire[:-1].split("\n")
    n = job.trial.published + int(bool(job.trial.stage))
    stop = n + len(job.notices)
    require(len(lines) >= stop + 3, "incomplete transcript")
    log = []
    previous = state = 0
    for i, (due, token) in enumerate(job.notices):
        f = lines[n + i].split(" ")
        require(len(f) == 8 and f[:2] == ["N", str(i + 1)], "notification order")
        d, w, b, a, msg, observed = lease.old.integers(f[2:])
        lease.grid(w, b, a)
        require(
            due == d and msg == token and max(d, previous) <= w <= b <= a,
            "notification time",
        )
        state = max(state, token)
        if observed != state:
            raise ArithmeticError("authority moved backwards or reopened")
        log.append(Notice(d, w, b, a, token, state))
        previous = a
    # Preserve the B14.21 parser and its empty result checks. Only translate
    # the new refusal tag for this call, then restore it by ordinal.
    striped = lines[:n]
    extra = []
    authority = set()
    for i, row in enumerate(lines[stop:-3]):
        parts = row.split(" ")
        require(len(parts) == 20 and parts[0] == "A", "action framing")
        if parts[10] == "authority":
            require(job.guard, "control refused on authority")
            parts[10] = "busy"
            authority.add(i)
        first, second, g = lease.old.integers(parts[17:])
        extra.append((first, second, g))
        striped.append(" ".join(parts[:17]))
    pubs, groups, fault = lease.parse(job.trial, "\n".join(striped + lines[-3:]) + "\n")
    ordinal = 0
    for group in groups:
        for i, action in enumerate(group):
            if ordinal in authority:
                group[i] = replace(action, status="authority")
            ordinal += 1
    require(ordinal == len(extra), "action count")
    return pubs, groups, fault, log, extra


def transitions(log: list[Notice]) -> dict[int, tuple[int | None, int | None]]:
    # For each observable state, the latest entry and earliest exit marks.
    states: dict[int, tuple[int | None, int | None]] = {0: (None, None)}
    state = 0
    for n in log:
        if n.resulting != state:
            states[state] = states[state][0], n.before
            state = n.resulting
            states[state] = n.after, None
    return states


def observe(log: list[Notice], token: int, lo: int, hi: int) -> None:
    # Test existence, not just a numeric range (seals can skip absent grants).
    actual = 0
    for n in log:
        if n.before > hi + STEP:
            break
        if actual == token and n.after + STEP >= lo:
            return
        actual = n.resulting
    if actual != token:
        raise ArithmeticError("token impossible in observed window")


def refusal(
    job: Case,
    pubs: list[lease.old.Publication],
    fault: lease.Fault | None,
    g: int,
    a: Action,
    first_denied: bool,
) -> None:
    """Check precedence for a clock-validated ticket whose payload was discarded."""
    trial = job.trial
    frame = pubs[g - 1]
    event = trial.tick(a.event)
    active = [w for w in frame.points if w.p.lo + TTL > event]
    require(bool(active), "no active suffix")
    law = Law(200, 25, "simultaneous")
    for w in active:
        require(law.advance(w.p), "invalid refusal history")
    end = min(active[0].p.lo + TTL, trial.stream.end)
    require(event < end, "late lookup")
    band = law.bound(event)
    original = event + band.below(999 * US * band.scale, end - event)
    change = lease.edge(trial, pubs, fault, g)
    require(
        trial.tick(a.returned) < original
        and (change is None or change[1] + STEP >= a.returned),
        "impossible validation",
    )
    if first_denied:
        require(a.status == "authority", "initial grant precedence")
        return
    cutoff = (
        min(original, trial.stream.events[g - 1].q + trial.lease)
        if trial.lease
        else original
    )
    if a.status == "replaced":
        require(
            change is not None
            and change[0] <= a.final + STEP
            and trial.tick(a.action) < cutoff,
            "impossible replacement",
        )
    elif trial.tick(a.end) >= cutoff:
        require(
            a.status == ("lease" if cutoff < original else "expired"),
            "expiry precedence",
        )
    else:
        require(a.status == "authority", "unexplained refusal")


def evaluate(job: Case, wire: str) -> dict:
    pubs, groups, fault, log, extra = decode(job, wire)
    trial = job.trial
    grants = transitions(log)
    ages = []
    readers = []
    counts: Counter[str] = Counter()
    pos = 0
    for r, group in enumerate(groups):
        # Numeric audit for every native success, including uncredited actions.
        row = lease.reader(trial, pubs, fault, r, group)
        current = 0
        strict = []
        for a in group:
            pre, post, g = extra[pos]
            pos += 1
            if not g:
                require(
                    pre == post == 0 and a.status not in ("ok", "authority", "lease"),
                    "missing validated ticket",
                )
                strict.append(a)
                continue
            require(
                1 <= g <= len(pubs)
                and current <= pre <= post
                and pubs[g - 1].epoch > 0,
                "authority chronology",
            )
            require(
                a.status in ("ok", "authority", "expired", "lease", "replaced", "wide"),
                "validator outcome",
            )
            if trial.tick(a.event) < trial.tick(pubs[g - 1].visible):
                raise ArithmeticError("pre-publication candidate")
            observe(log, pre, a.returned, a.validated)
            observe(log, post, a.end, a.final)
            current = post
            expected = 2 * pubs[g - 1].epoch
            denied = pre != expected or post != expected
            if a.status == "authority":
                require(denied, "spurious authority denial")
            if a.status != "ok":
                refusal(job, pubs, fault, g, a, job.guard and pre != expected)
                strict.append(a)
                continue
            if a.generation != g or (job.guard and denied):
                raise ArithmeticError("unapproved clock action")
            counts["different_grant"] += int(denied)
            entry, exit_mark = grants.get(expected, (None, None))
            definite = any(
                n.resulting > expected and n.after + STEP < a.action for n in log
            )
            counts["after_notice"] += int(definite)
            if job.guard and definite:
                raise ArithmeticError("delivered revocation ignored")
            if job.guard and (
                entry is None
                or entry + STEP >= a.returned
                or (exit_mark is not None and exit_mark <= a.final + STEP)
            ):
                counts["ambiguous_channel"] += 1
                strict.append(replace(a, status="ambiguous"))
            else:
                strict.append(a)
        # Never use the tighter screen to hide a successful but stale result.
        if counts["ambiguous_channel"]:
            checked = lease.reader(trial, pubs, fault, r, strict)
            for key in ("credited", "span", "gap_ns", "longest_lost", "recovery"):
                row[key] = checked[key]
        readers.append(row)
        if row["max_unseen_age_ticks"] is not None:
            ages.append(row["max_unseen_age_ticks"])
    actions = [a for group in groups for a in group]
    status = Counter(a.status for a in actions)
    wake = [n.wake - n.due for n in log]
    elapsed = [n.after - n.due for n in log]
    withdrawals = [n for n in log if n.token % 2 and n.resulting == n.token]
    separate = None
    if fault and trial.stage == 3 and withdrawals:
        separate = fault.final + STEP < min(withdrawals[0].wake, withdrawals[0].before)
    keys = (
        "scheduled",
        "attempted",
        "missed",
        "credited",
        "span",
        "unseen",
        "through_revocation",
        "nominal",
        "source_break",
        "post_lease",
        "ambiguous",
        "late",
    )
    totals = {k: sum(row[k] for row in readers) for k in keys}
    durations = {
        "channel_wake": wake,
        "channel_apply": elapsed,
        "publication": [p.released - p.due for p in pubs],
        "reader_wake": [a.event - a.due for a in actions],
        "finish": [a.final - a.due for a in actions],
        "service": [a.final - a.event for a in actions],
    }
    return dict(
        **totals,
        guard=job.guard,
        board=trial.policy,
        offset_ns=trial.offset,
        notices=len(log),
        ignored=len(log) - len(grants) + 1,
        independent=separate,
        authority=status["authority"],
        different_grant=counts["different_grant"],
        after_notice=counts["after_notice"],
        ambiguous_channel=counts["ambiguous_channel"],
        max_unseen_age_ticks=max(ages, default=None),
        gap_ns=max(row["gap_ns"] for row in readers),
        ns={k: summary(v) if v else None for k, v in durations.items()},
        withdrawal_lag_ns=withdrawals[0].after
        - trial.due(trial.stream.events[trial.fault - 1].q)
        if withdrawals and trial.fault
        else None,
        readers=readers,
        status=dict(status),
        digest=sha(wire.encode("ascii")),
    )
