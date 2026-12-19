"""Public, deterministic B14.7 controls with no archived timing identities."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from itertools import permutations
from random import Random

from clock_observer import station_handoff as h
from . import native_handoff as native


def sample(reverse: bool = False) -> tuple[h.Event, ...]:
    def event(kind: int, t: int, *args: int) -> h.Event:
        return h.Event(kind, t, 11, 1, *args)

    io = event(h.TERMINAL, 2250 if reverse else 1800, 1, 1, 1, 1)
    group = (
        event(h.REPORT, 2000, 55000, 4294967313, 42, 0),
        event(h.SOC, 2100, 53000, 1200, 1600, 0),
        event(h.DELAY, 2200, 2000, -4000, 4000, 1000),
    )
    middle = (*group, io) if reverse else (io, *group)
    return (
        event(h.BEGIN, 1000, 4294967313, 7, 42, 20001000),
        *middle,
        event(h.MARK, 2300),
        event(h.GATE, 2400, h.REQUIRED, 7, 10000000, 0),
        event(h.READ, 2500, 7, h.CURRENT, 42, 0),
    )


def controls(worker: native.Worker | None) -> dict:
    seed = 147_0618
    rng = Random(seed)
    positive = sample()
    vectors: list[native.Trace] = []
    expected: list[h.Result] = []
    categories: Counter[str] = Counter()

    def add(name: str, events: native.Trace, valid: bool | None = False) -> None:
        result = h.decide(events)
        if valid is not None and valid != (result.reason == "control"):
            raise ArithmeticError("unexpected " + name + " classification")
        vectors.append(events)
        expected.append(result)
        categories[name] += 1

    def alter(i: int, **kw: int) -> list[h.Event]:
        events = list(positive)
        events[i] = replace(events[i], **kw)
        return events

    add("success", positive, True)
    add("success", sample(True), True)
    add("odd", alter(4, c=3999), True)
    add("placement", alter(4, c=4001))
    add("signed", alter(4, b=-7000, c=-1000), True)
    add("signed", alter(4, b=1000, c=7000), True)
    for i, field, value in [
        (2, "b", 17),
        (2, "c", 43),
        (3, "d", 1),
        (3, "b", 0),
        (3, "c", 2100),
        (4, "a", 2001),
        (4, "b", -19000),
        (4, "d", -1),
        (6, "b", 8),
        (6, "c", 2500),
        (7, "a", 6),
        (7, "b", 7),
        (7, "at", 2476150),
        (0, "d", 2500),
        (1, "a", 2),
    ]:
        add("identity_or_time", alter(i, **{field: value}))
    add("budget_edge", alter(7, at=2476149), True)
    for bit in h.PROOFS.values():
        add("missing_proof", alter(6, a=h.REQUIRED ^ bit))
    alias = alter(3, a=positive[3].a + 2**32)
    alias[6] = replace(alias[6], a=h.REQUIRED ^ h.PROOFS["same_event"])
    add("same_low_word", alias)
    for k in (h.LOSS, h.CANCEL, h.RESET):
        for i in range(1, 9):
            add(
                "revocation",
                (*positive[:i], h.Event(k, positive[i - 1].at, 11, 1), *positive[i:]),
            )
    for i in range(8):
        add("absent", positive[:i] + positive[i + 1 :])
        add("duplicate", (*positive[:i], positive[i], *positive[i:]))
        add("wrong_epoch", alter(i, epoch=22))
        add("wrong_sequence", alter(i, seq=5))
    add("pending", positive[:1])
    add("overflow", positive * 3)
    for part in permutations(positive[1:6]):
        keys = [x.kind for x in part]
        ok = keys.index(h.TERMINAL) < keys.index(h.MARK) and keys.index(
            h.REPORT
        ) < keys.index(h.SOC) < keys.index(h.DELAY)
        add(
            "permutation",
            (positive[0], *(replace(e, at=2200) for e in part), *positive[6:]),
            ok,
        )

    for _ in range(4096):
        xs = list(sample(bool(rng.randrange(2))))
        xs[0] = replace(xs[0], a=rng.randint(1, h.LIMIT))
        i = next(i for i, x in enumerate(xs) if x.kind == h.REPORT)
        xs[i] = replace(xs[i], b=xs[0].a)
        xs[i + 2] = replace(
            xs[i + 2],
            b=rng.randint(-11000, 0),
            c=rng.randint(0, 11000),
            d=rng.randint(0, 1200),
        )
        xs[-1] = replace(xs[-1], at=rng.randint(2500, 3300000))
        if rng.randrange(2):
            j = rng.randrange(len(xs))
            field = rng.choice(("a", "b", "c", "d", "epoch", "seq", "at"))
            xs[j] = replace(xs[j], **{field: rng.choice((0, 1, h.LIMIT))})
        add("random", xs, None)

    locked = [h.decide(v, archive=True) for v in vectors]
    if any(x.reason == "control" for x in locked):
        raise ArithmeticError("archive origin bypass")
    if worker:
        worker.verify(vectors, expected, False)
        worker.verify(vectors, locked, True)
    return dict(
        seed=seed,
        traces=len(vectors),
        categories=dict(categories),
        synthetic=dict(Counter(x.reason for x in expected)),
        unresolved=sum(x.pending for x in expected),
        archive_injection_successes=0,
        archive_injections=len(locked),
    )
