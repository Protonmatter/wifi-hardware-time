"""Exhaust the reduced one-request model. No scheduling or machine timing input."""

from itertools import combinations
from collections import Counter
import json
import sys
from collections.abc import Iterator

from clock_observer.labels22 import check


def orders() -> Iterator[str]:
    """All merges with fixed lane order and an exclusive sink critical section.

    L lock, H first check, W tentative write, F final observation, K clock
    close, U unlock, R reply, X later external use. I invoke, P publish, A
    apply under the same mutex. E is the exclusive effective expiry boundary.
    In a refusal W, F, R and X denote the scheduled positions, even if unused.
    """
    for other in combinations(range(11), 3):
        tx, rev = iter("LHWFKURX"), iter("IPA")
        seq = "".join(next(rev if i in other else tx) for i in range(11))
        if seq.index("L") < seq.index("A") < seq.index("U"):
            continue
        for pos in range(12):
            yield seq[:pos] + "E" + seq[pos:]


def run(seq: str, guard: bool) -> tuple[bool, bool]:
    applied = pending = expired = staged = cancelled = False
    for op in seq:
        if op == "P":
            pending = True
        elif op == "A":
            applied = True
        elif op == "E":
            expired = True
        elif op == "H":
            cancelled = applied or (guard and pending) or expired
        elif op == "W" and not cancelled:
            staged = True
        elif op == "F" and guard and pending:
            staged = False
        elif op == "K" and expired:
            staged = False
        elif op == "X":
            return staged, staged and (pending or expired)
    raise ValueError("missing later use")


def study() -> dict:
    counts: Counter[str] = Counter()
    examples: dict[str, str] = {}
    for seq in orders():
        counts["histories"] += 1
        idx = seq.index
        kept, stale = run(seq, True)
        control, _ = run(seq, False)
        expected = idx("P") > idx("F") and idx("E") > idx("K")
        check(expected == kept, "guarded order")
        check(control == (idx("A") > idx("L") and idx("E") > idx("K")), "control order")
        counts["retained"] += int(kept)
        counts["control_retained"] += int(control)
        counts["control_stale_at_observation"] += int(control and idx("P") < idx("F"))
        counts["guarded_stale_at_observation"] += int(kept and idx("P") < idx("F"))
        counts["unguarded_later_use_stale"] += int(stale)
        if kept and idx("P") < idx("U"):
            examples.setdefault("withdrawal_before_unlock", seq)
        if kept and idx("R") < idx("P") < idx("A") < idx("X") < idx("E"):
            examples.setdefault("withdrawal_after_reply", seq)
        if kept and idx("R") < idx("E") < idx("X") < idx("P"):
            examples.setdefault("expiration_after_reply", seq)
    check(
        len(examples) == 3 and counts["control_stale_at_observation"] > 0,
        "missing witness",
    )
    return dict(
        schema="wht/orders24-v1",
        counts=dict(counts),
        examples=examples,
        qualified=False,
    )


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit(2)
    try:
        sys.stdout.write(json.dumps(study(), sort_keys=True) + "\n")
    except ArithmeticError:
        raise SystemExit(1)
