"""Reduced two-owner order model. No physical clock or external action."""

from collections import Counter
from itertools import combinations
import json
import sys
from collections.abc import Iterator

from clock_observer.labels22 import check


def histories() -> Iterator[str]:
    # A single staged handoff precedes the delivery. Each owner has a private
    # write W/w, final atomic check F/f, time close K/k, unlock U/u and reply R/r.
    # The same authority mutex orders application A against both locks.
    for notice_positions in combinations(range(17), 3):
        tx = iter("LHWFKURlhwfkur")
        notice = iter("IPA")
        seq = "".join(next(notice if i in notice_positions else tx) for i in range(17))
        if any(
            seq.index(locked) < seq.index("A") < seq.index(unlocked)
            for locked, unlocked in (("L", "U"), ("l", "u"))
        ):
            continue
        for expiry in range(18):
            yield seq[:expiry] + "E" + seq[expiry:]


def result(seq: str, guard: bool) -> tuple[bool, bool]:
    canceled = expired = issued = use = False
    for op in seq:
        if op == "P":
            canceled = True
        if op == "E":
            expired = True
        if op == "H":
            issued = not canceled and not expired
        if op == "F":
            issued &= not canceled
        if op == "K":
            issued &= not expired
        if op == "h":
            use = issued and (not guard or not (canceled or expired))
        if guard and op == "f":
            use &= not canceled
        if guard and op == "k":
            use &= not expired
    return issued, use


def study() -> dict:
    counts: Counter[str] = Counter()
    witness: dict[str, str] = {}
    for seq in histories():
        loc = seq.index
        first, unguarded = result(seq, False)
        _, guarded = result(seq, True)
        valid = loc("P") > loc("f") and loc("E") > loc("k")
        check(first == unguarded and guarded == valid, "two-stage equivalence")
        counts["schedules"] += 1
        counts["first_accepted"] += int(first)
        counts["second_accepted"] += int(guarded)
        counts["obsolete_control"] += int(unguarded and not valid)
        counts["obsolete_guarded"] += int(guarded and not valid)
        if first and loc("R") < loc("I") < loc("A") < loc("l") and loc("E") > loc("r"):
            witness.setdefault("cancel_in_queue", seq)
        if first and loc("w") < loc("P") < loc("f") and loc("E") > loc("r"):
            witness.setdefault("cancel_during_write", seq)
        if first and loc("R") < loc("E") < loc("l") and loc("P") > loc("r"):
            witness.setdefault("expire_in_queue", seq)
        if guarded and loc("f") < loc("P") < loc("u"):
            counts["late_notice_before_visibility"] += 1
            witness.setdefault("notice_after_final", seq)
    check(
        len(witness) == 4 and counts["obsolete_control"] > 0, "missing counterexample"
    )
    return dict(
        schema="wht/orders25-v1", counts=dict(counts), witness=witness, qualified=False
    )


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit(2)
    try:
        sys.stdout.write(json.dumps(study(), sort_keys=True) + "\n")
    except ArithmeticError:
        raise SystemExit(1)
