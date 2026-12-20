"""Exact accounting of controlled B14.8B software notifications."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from itertools import zip_longest

from .station_handoff import require

ARMS = ("stream", "condition", "event", "preposted")
COLUMNS = (
    "quiet",
    "round",
    "position",
    "arm",
    "trial",
    "reversed",
    "eligible",
    "dispatch",
    "before_signal",
    "after_signal",
    "first",
    "handled",
    "returned",
)
ROUNDS = 12
PERIOD = 200_000_000
LIMIT_NS = 600_000_000_000


def order(index: int) -> tuple[int, ...]:
    return tuple((base + index) % 4 for base in (0, 1, 3, 2))


def counts(profile: int, smoke: bool) -> tuple[int, int]:
    if smoke:
        return 1, 2
    return (2, 25) if profile else (10, 400)


def design(smoke: bool) -> Iterator[tuple[int, ...]]:
    for p in (0, 1):
        warm, n = counts(p, smoke)
        for r in range(ROUNDS):
            for j, k in enumerate(order(r)):
                for i in range(warm + n):
                    yield p, r, j, k, i


def stats(values: Sequence[int]) -> dict[str, int]:
    require(
        bool(values) and all(type(v) is int and 0 <= v <= LIMIT_NS for v in values),
        "invalid durations",
    )
    a = sorted(values)
    return {
        **{
            label: a[(len(a) * q - 1) // 1000]
            for label, q in (
                ("median", 500),
                ("p95", 950),
                ("p99", 990),
                ("p999", 999),
                ("maximum", 1000),
            )
        },
        "above_100us": sum(v > 100_000 for v in a),
        "above_2ms": sum(v > 2_000_000 for v in a),
    }


def decode(
    rows: Sequence[list[int]], smoke: bool = False
) -> Iterator[tuple[int, int, int, bool, int, dict[str, int]]]:
    """Validate the complete chronologically ordered file before reporting a result."""
    require(type(smoke) is bool, "profile")
    period = 1_000_000 if smoke else PERIOD
    previous = slot = 0
    for expected, row in zip_longest(design(smoke), rows):
        if (
            not expected
            or type(row) is not list
            or len(row) != len(COLUMNS)
            or any(type(x) is not int or x < -1 or x > LIMIT_NS for x in row)
            or tuple(row[:5]) != expected
        ):
            raise ValueError("unexpected row or trial order")
        p, r, _, arm, i = expected
        if i == 0:
            previous = slot = 0
        reverse, eligible, start, before, after, first, handled, end = row[5:]
        require(
            reverse == (r + i) % 2
            and previous <= eligible <= start
            and 0 <= first <= handled <= end
            and start + end <= LIMIT_NS,
            "invalid chronology",
        )
        previous = start + end
        obs = {
            "first": first,
            "decision": handled,
            "return": end,
            "work": handled - first,
            "ack": end - handled,
        }
        if arm == 0:
            require(before == after == -1, "invented stream marks")
        else:
            require(0 <= before <= after <= first, "notification bracket")
            obs.update(
                prepare=before,
                signal_call=after - before,
                signal_low=first - after,
                signal_high=first - before,
            )
        missed = 0
        if p:
            # The next index must be strictly after eligibility, never a catch-up.
            next_slot = max(slot + 1, eligible // period + 1)
            missed = next_slot - slot - 1
            slot = next_slot
            late = start - slot * period
            require(late >= 0, "early producer dispatch")
            obs.update(producer=late, target_return=late + end)
        yield p, r, arm, i < counts(p, smoke)[0], missed, obs


def summarize(
    samples: list[tuple[int, dict[str, int]]], warmups: int, missed: int
) -> dict:
    by_metric = {k: stats([m[k] for _, m in samples]) for k in samples[0][1]}
    overall = by_metric["return"]
    blocks = [stats([m["return"] for r, m in samples if r == i]) for i in range(ROUNDS)]
    tail = {k: 0 for k in ("first", "work", "ack")}
    for _, m in samples:
        if m["return"] > 100_000:
            tail[
                "first"
                if m["first"] > 100_000
                else "work"
                if m["decision"] > 100_000
                else "ack"
            ] += 1
    if sum(tail.values()) != overall["above_100us"]:
        raise ArithmeticError("first crossing count")
    return dict(
        measured=len(samples),
        warmups=warmups,
        missed_slots=missed,
        metrics=by_metric,
        blocks=blocks,
        crossings=tail,
        candidate=overall["p95"] <= 100_000 and not overall["above_2ms"] and not missed,
        every_return_within_100us=not overall["above_100us"],
    )


def compare(quiet: dict) -> tuple[dict, str | None]:
    a, b = (quiet[k] for k in ("condition", "event"))
    paired = {
        name + "_delta_ns": [
            y[name] - x[name] for x, y in zip(a["blocks"], b["blocks"], strict=True)
        ]
        for name in ("median", "p95")
    }
    diff = paired["p95_delta_ns"]
    wins = sum(t < 0 for t in diff)
    losses = sum(t > 0 for t in diff)
    p = a["metrics"]["return"]["p95"]
    q = b["metrics"]["return"]["p95"]
    choice = None
    if wins >= 9 and b["candidate"] and p > 0 and q * 10 <= p * 9:
        choice = "event"
    if losses >= 9 and a["candidate"] and q > 0 and p * 10 <= q * 9:
        choice = "condition"
    return dict(
        **paired, event_wins=wins, condition_wins=losses, ties=len(diff) - wins - losses
    ), choice


def analyze(rows: Sequence[list[int]], *, smoke: bool = False) -> dict:
    samples: dict[tuple[int, int], list[tuple[int, dict[str, int]]]] = {}
    missed: dict[tuple[int, int], int] = {}
    for p, r, k, warm, skip, m in decode(rows, smoke):
        key = p, k
        missed[key] = missed.get(key, 0) + skip
        if not warm:
            samples.setdefault(key, []).append((r, m))
    summary: dict = {}
    for p, name in enumerate(("active", "quiet")):
        warm_count, _ = counts(p, smoke)
        summary[name] = {
            arm: summarize(samples[p, k], warm_count * ROUNDS, missed[p, k])
            for k, arm in enumerate(ARMS)
        }
    summary["comparison"], summary["preference"] = compare(summary["quiet"])
    return summary
