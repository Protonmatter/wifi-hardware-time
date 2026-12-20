"""Offline design for a bracketed S1,T,S2 record. No live entry point."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace

from .clock_closure import number
from .correction_motion import A, B, HZ, TICK
from .lag_events import LOW, HIGH, J, UNIT
from .station_handoff import require

PROOFS = (
    "original_owned",
    "committed",
    "order",
    "both_s_valid",
    "tsf_valid",
    "same_source",
    "mapping",
    "generation",
    "event_owner",
    "fresh",
    "loss_free",
    "clock_scale",
    "complete",
)
REQUIRED = (1 << len(PROOFS)) - 1
APERTURE_PS = 5_000_000
LIMIT = 200 * UNIT


@dataclass(frozen=True)
class Scope:
    build: int
    firmware: int
    adapter: int
    link: int
    bank: int
    generation: int

    def __post_init__(self) -> None:
        require(all(number(x) and x > 0 for x in vars(self).values()), "scope")


SCOPE = Scope(1, 1, 1, 1, 1, 1)  # generated identifiers, no production binding


@dataclass(frozen=True)
class Triple:
    version: int
    scope: Scope
    sequence: int
    echo: int
    flags: int
    s1: int
    tsf: int
    s2: int
    lo: int
    hi: int
    received: int
    verified: int


def aperture(delta: int) -> tuple[int, int]:
    require(number(delta), "reversed S pair")
    return max(0, delta - 1) * A, (delta + 1) * B


def valid(x: Triple, expected: Scope, i: int) -> bool:
    """A synthetic echo checks association. Freshness is separately required."""
    return (
        isinstance(x, Triple)
        and isinstance(expected, Scope)
        and x.scope == expected
        and all(number(v) for k, v in vars(x).items() if k != "scope")
        and x.version == 1
        and x.sequence == i
        and x.echo == 10000 + i
        and x.flags == REQUIRED
        and x.lo < x.hi <= x.received <= x.verified
        and x.s1 <= x.s2
        and aperture(x.s2 - x.s1)[0] <= (x.hi - x.lo) * TICK
        and aperture(x.s2 - x.s1)[1] < APERTURE_PS
    )


def width(n: int, span: int) -> int:
    require(number(n) and number(span) and n > span, "overlapping events")
    return 2 * J + UNIT + (HIGH + LOW) * (span + 1) + (HIGH - LOW) * n


def cutoff(span: int) -> int:
    require(number(span), "aperture")
    result = (LIMIT - 1 - 2 * J - UNIT - (HIGH + LOW) * (span + 1)) // (HIGH - LOW)
    return result if result > span else 0


def safe_positions(gap: int, span: int) -> int:
    """Count nonoverlapping first words strictly between equal-width records."""
    require(number(gap) and number(span) and gap > 2 * span + 1, "gap")
    return min(gap - 1 - 2 * span, 2 * max(0, cutoff(span) - span))


def _travel(a: Triple, b: Triple) -> tuple[int, int]:
    require(a.scope == b.scope and a.s1 <= a.s2 < b.s1 <= b.s2, "counter order")
    return LOW * (b.s1 - a.s2 - 1) - J, HIGH * (b.s2 - a.s1 + 1) + J


def _consistent(a: Triple, b: Triple) -> bool:
    lo, hi = _travel(a, b)
    return lo - UNIT <= (b.tsf - a.tsf) * UNIT <= hi + UNIT


def interval(a: Triple, c: Triple, b: Triple) -> tuple[int, int]:
    """No use of the withheld T word."""
    l1, h1 = _travel(a, c)
    l2, h2 = _travel(c, b)
    return max(a.tsf * UNIT + l1, b.tsf * UNIT - h2), min(
        (a.tsf + 1) * UNIT + h1, (b.tsf + 1) * UNIT - l2
    )


def bin_test(lo: int, hi: int, tsf: int) -> str:
    require(number(tsf), "word")
    if lo > hi or hi < tsf * UNIT or lo > (tsf + 1) * UNIT:
        return "miss"
    return "contains" if lo <= tsf * UNIT and (tsf + 1) * UNIT <= hi else "touch"


def _ordered(a: Triple, b: Triple) -> bool:
    return (
        a.hi <= b.lo
        and a.s2 < b.s1
        and (b.s1 - a.s1 - 1) * A <= (b.hi - a.lo) * TICK
        and (b.s1 - a.s1 + 1) * B >= (b.lo - a.hi) * TICK
    )


def _issue(x: Triple | None, expected: Scope, i: int, spacing: int) -> str | None:
    if x is None:
        return "missing"
    if not isinstance(x, Triple) or not isinstance(x.scope, Scope):
        return "malformed"
    if x.scope.generation != expected.generation:
        return "generation"
    if x.scope != expected or x.sequence != i or x.echo != 10000 + i:
        return "identity"
    if not valid(x, expected, i):
        return "fields_or_proof"
    if x.verified >= x.lo + 3 * HZ:
        return "stale"
    # Generated test vectors start at zero. Bind the immutable slot count
    # coordinate and host schedule independently of any acceptance deadline.
    if x.s1 != i * spacing or x.lo != i * spacing * 1_000_038 // TICK:
        return "schedule"
    return None


def assess(slots: Sequence[Triple | None], expected: Scope, spacing: int) -> dict:
    """Five scheduled slots per test. No trimming holes or choosing centers
    by their errors. The raw comparison precedes outer eligibility tests.
    """
    require(5 <= len(slots) <= 100000 and number(spacing) and spacing > 0, "protocol")
    require(isinstance(expected, Scope), "expected identity")
    bad: Counter[str] = Counter()
    rows = []
    for index, x in enumerate(slots):
        reason = _issue(x, expected, index, spacing)
        if reason:
            bad[reason] += 1
        rows.append(None if reason else x)
    why: Counter[str] = Counter({"edge": 4})
    raw = violations = quarantine = 0
    lags = []
    for i in range(2, len(rows) - 2):
        left, a, c, b, right = rows[i - 2 : i + 3]
        if not (a and b and c):
            why["missing_or_invalid"] += 1
            continue
        if not (_ordered(a, c) and _ordered(c, b)):
            why["order"] += 1
            continue
        low, high = interval(a, c, b)
        status = bin_test(low, high, c.tsf)
        raw += 1
        violations += int(status == "miss")
        # Anchor checks exclude c.tsf. No assignment of blame inside a bad triple.
        if not (left and right):
            why["missing_outer"] += 1
            continue
        if not (_ordered(left, a) and _ordered(b, right)):
            why["outer_order"] += 1
            continue
        if not (_consistent(left, a) and _consistent(a, b) and _consistent(b, right)):
            quarantine += 1
            why["quarantine"] += 1
            continue
        lag = max(x.verified for x in (left, a, c, b, right)) - c.lo
        if c.lo + lag >= left.lo + 3 * HZ:
            why["expired"] += 1
            continue
        # Each side must meet the short-spacing design, even if a particular
        # opposite intersection could rescue one of the longer results.
        if any(
            h - lower + UNIT >= LIMIT for lower, h in (_travel(a, c), _travel(c, b))
        ):
            why["distance"] += 1
            continue
        if status != "contains":
            why[status] += 1
            continue
        lags.append(lag)
    n = len(rows)
    rejected = sum(why.values())
    if rejected + len(lags) != n:
        raise ArithmeticError("lost slots")
    p99 = sorted(lags)[(99 * len(lags) - 1) // 100] if lags else None
    # The design period is in S counts. Use the lower conversion for the
    # allowed latency and the measured QPC duration through validation.
    passed = (
        len(lags) >= 3000
        and len(lags) * 100 >= 95 * n
        and violations == 0
        and all(k == "missing" for k in bad)
        and quarantine * 500 <= n
        and p99 is not None
        and p99 * TICK <= 2 * spacing * A + 50_000_000_000
    )
    return dict(
        scheduled=n,
        invalid=dict(bad),
        valid_input=n - sum(bad.values()),
        screened=len(lags),
        unavailable=rejected,
        refusals=dict(why),
        raw=raw,
        violations=violations,
        quarantine=quarantine,
        p99_ticks=p99,
        engineering_screen=passed,
        qualified=False,
        publication_authorized=False,
    )


def generated(n: int, spacing: int, span: int = 0) -> list[Triple]:
    require(
        number(n)
        and 5 <= n <= 100000
        and number(spacing)
        and spacing > span
        and number(span),
        "generated series",
    )
    data = []
    for i in range(n):
        first = i * spacing
        time = first * 1_000_038
        low = time // TICK
        data.append(
            Triple(
                1,
                SCOPE,
                i,
                10000 + i,
                REQUIRED,
                first,
                time // 10**6,
                first + span,
                low,
                low + 60,
                low + 230000,
                low + 231000,
            )
        )
    return data


def controls() -> dict:
    seq = generated(3200, 180000)
    clean = assess(seq, SCOPE, 180000)
    damaged = list(seq)
    damaged[101] = replace(damaged[101], tsf=damaged[101].tsf - 97)
    pulse = assess(damaged, SCOPE, 180000)
    loss: list[Triple | None] = list(seq)
    loss[101] = None
    step = [replace(x, tsf=x.tsf + 97) if x.sequence >= 101 else x for x in seq]
    slow = [replace(x, verified=x.received + 600000) for x in seq]
    results = dict(
        clean=clean,
        pulse=pulse,
        step=assess(step, SCOPE, 180000),
        missing=assess(loss, SCOPE, 180000),
        slow=assess(slow, SCOPE, 180000),
        outside=assess(generated(3200, 500000), SCOPE, 500000),
        bracketed=assess(generated(3200, 200000, 3), SCOPE, 200000),
    )
    if not (
        clean["engineering_screen"]
        and results["bracketed"]["engineering_screen"]
        and pulse["violations"]
        and not pulse["engineering_screen"]
        and not results["slow"]["engineering_screen"]
    ):
        raise ArithmeticError("guard control")
    return dict(
        runs=results,
        distances=[
            dict(
                span=d,
                last=cutoff(d),
                before=width(cutoff(d), d),
                after=width(cutoff(d) + 1, d),
                one_miss=cutoff(d) // 2,
            )
            for d in range(4)
        ],
    )
