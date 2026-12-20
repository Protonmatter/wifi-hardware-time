"""B14.22B archived omission. An internal falsifier, never an independent clock."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from fractions import Fraction as F
from . import labels21 as exact, labels22 as fifo
from .clock_closure import number
from .joint_fit import Point
from .station_handoff import require
from .validation18 import Stream

FOLDS = 5
OUTCOMES = ("contained", "overlap", "disjoint", "incomplete", "contradiction")


def compare_word(anchors: tuple[exact.Anchor, ...], a: int, b: int, word: int) -> str:
    """Compare [word,word+1] against every label on a nonempty [a,b).

    Caller has already verified full guard coverage and a constant eligible
    set. Both interval endpoints increase strictly on this slice.
    """
    # The deliberate +10 ms comparison is arithmetic, not a new uint64
    # observation. Keep the full shifted value even at the top of a bin.
    require(
        number(a)
        and number(b)
        and a < b
        and type(word) is int
        and 0 <= word < 2**64 + 10000,
        "word comparison",
    )

    def at(x: int) -> tuple[F, F]:
        value = exact.interval(anchors, x, "intersection")
        if value is None:
            raise ArithmeticError("missing or crossed projection")
        return value

    earliest = at(a)
    latest = at(b - 1)
    if latest[0] <= word and earliest[1] >= word + 1:
        return "contained"
    if latest[1] < word or earliest[0] > word + 1:
        return "disjoint"
    # At the first upper endpoint reaching the bin, the lower endpoint
    # must still reach it from the other side. Do not infer this from a hull.
    left, right = a, b - 1
    while left < right:
        mid = (left + right) // 2
        if at(mid)[1] < word:
            left = mid + 1
        else:
            right = mid
    return "overlap" if at(left)[0] <= word + 1 else "disjoint"


def classify(slices: list[fifo.Slice], starts: list[int], p: Point) -> tuple[str, str]:
    """Do not credit just the favorable positions of an uncertain event."""
    end = p.hi + 1
    found = 0
    original = set()
    altered = set()
    i = bisect_right(starts, p.lo) - 1
    require(i >= 0, "missing start")
    while i < len(slices) and starts[i] < end:
        s = slices[i]
        a, b = max(p.lo, s.start), min(s.stop, end)
        if s.anchors and a < b:
            spans = exact.runs(s.anchors, a, b, 25, (500,))["intersection"]
            if spans[0]:
                return "contradiction", "contradiction"
            for lo, hi in spans[500]:
                found += hi - lo
                original.add(compare_word(s.anchors, lo, hi, p.tsf))
                altered.add(compare_word(s.anchors, lo, hi, p.tsf + 10000))
        i += 1
    if found != end - p.lo:
        return "incomplete", "incomplete"

    def collapse(results: set[str]) -> str:
        if results == {"contained"}:
            return "contained"
        if results == {"disjoint"}:
            return "disjoint"
        return "overlap"

    return collapse(original), collapse(altered)


def split(s: Stream, fold: int) -> tuple[Stream, tuple[Point, ...]]:
    require(number(fold) and fold < FOLDS, "fold")
    retained = []
    withheld = []
    for i, e in enumerate(s.events):
        if i % FOLDS == fold and e.p is not None:
            withheld.append(e.p)
        else:
            retained.append(e)
    return Stream(s.start, s.end, tuple(retained)), tuple(withheld)


def audit(s: Stream) -> dict:
    results = []
    counts: Counter[str] = Counter({k: 0 for k in OUTCOMES})
    shifted = counts.copy()
    for fold in range(FOLDS):
        sub, hidden = split(s, fold)
        slices = list(fifo.slices(fifo.Job(sub)))
        starts = [w.start for w in slices]
        before: Counter[str] = Counter()
        after: Counter[str] = Counter()
        for row in hidden:
            status, control = classify(slices, starts, row)
            before[status] += 1
            after[control] += 1
        results.append(
            dict(
                fold=fold,
                withheld=len(hidden),
                original=dict(before),
                shifted=dict(after),
            )
        )
        counts.update(before)
        shifted.update(after)
    n = sum(e.p is not None for e in s.events)
    if sum(counts.values()) != n or sum(shifted.values()) != n:
        raise ArithmeticError("lost observation")
    return dict(total=n, original=dict(counts), shifted=dict(shifted), folds=results)
