"""B14.22A. Notification order must be visible before it can affect a private read."""

from __future__ import annotations
from dataclasses import replace
import unittest
from clock_observer import authority22 as auth
from tests.test_lease21 import case, payload


def fixture(guard: bool = True) -> auth.Case:
    return auth.Case(case(), guard, ((10000, 2), (350000000, 3), (360000000, 2)))


def events(j: auth.Case) -> list[str]:
    b = payload(j.trial)
    b[2] += " 2 2 1"
    return (
        b[:2]
        + [
            "N 1 10000 10000 10100 10200 2 2",
            "N 2 350000000 350000000 350000100 350000200 3 3",
            "N 3 360000000 360000000 360000100 360000200 2 3",
        ]
        + b[2:]
    )


def report(j: auth.Case, b: list[str]) -> dict:
    return auth.evaluate(j, "\n".join(b) + "\n")


class Test(unittest.TestCase):
    def test_no_fictional_replacement_or_expiry(self):
        job = fixture()
        for code in ("replaced", "wide", "expired", "lease"):
            b = events(job)
            b[5] = (
                f"A 0 0 0 300000000 300000100 300000200 300000300 355000000 355000100 {code} 0 0 0 0 0 0 2 3 1"
            )
            with self.assertRaises((ValueError, ArithmeticError)):
                report(job, b)
        b[5] = b[5].replace(" lease ", " authority ")
        self.assertEqual(report(job, b)["authority"], 1)

    def test_hidden(self):
        j = fixture()
        d = report(j, events(j))
        self.assertEqual((d["unseen"], d["credited"], d["authority"]), (1, 0, 0))
        self.assertTrue(d["independent"])
        self.assertEqual(d["ignored"], 1)

    def test_replayed_token(self):
        j = fixture()
        for idx, t in [(0, "4"), (1, "4"), (2, "2")]:
            b = events(j)
            b[2 + idx] = b[2 + idx][:-1] + t
            with self.assertRaises((ArithmeticError, ValueError)):
                report(j, b)
        for r in ((), ((0, 2), (1, 3), (2, 9)), ((3, 2), (2, 2)), ((True, 2),)):
            if r:
                with self.assertRaises(ValueError):
                    replace(j, notices=r)

    def test_wrong_token_or_candidate(self):
        j = fixture()
        for bad in ("3 3 1", "0 0 0", "2 0 1", "2 2 2", "0 0 1", "2 3 1"):
            b = events(j)
            b[5] = b[5].rsplit(" ", 3)[0] + " " + bad
            with self.assertRaises((ArithmeticError, ValueError)):
                report(j, b)

    def test_dropped_and_no_grant(self):
        j = replace(fixture(), notices=())
        b = events(j)
        b = b[:2] + b[5:]
        b[2] = b[2].rsplit(" ", 3)[0] + " 0 0 1"
        with self.assertRaises((ValueError, ArithmeticError)):
            report(j, b)
        self.assertEqual(report(replace(j, guard=False), b)["unseen"], 1)
        b[2] = b[2].split(" ok ")[0] + " authority 0 0 0 0 0 0 0 0 1"
        self.assertEqual(report(j, b)["authority"], 1)
        with self.assertRaises((ValueError, ArithmeticError)):
            report(replace(j, guard=False), b)

    def test_strict_margin(self):
        base = case(early=False)
        for dt in (0, 100, 200):
            j = auth.Case(base, True, ((200000000, 2),))
            b = payload(base)
            b.insert(2, f"N 1 200000000 200000000 200000100 {300000100-dt} 2 2")
            b[3] += " 2 2 1"
            self.assertEqual(report(j, b)["credited"], int(dt == 200))


class Balance(unittest.TestCase):
    def test_every_treatment_and_order(self):
        from verification import study22 as s
        from collections import Counter
        from itertools import pairwise

        runs = s.jobs({})
        self.assertEqual(len(runs), 128)
        for scenario in s.GENERATED:
            for phase in (0, 1):
                blocks = [
                    [
                        k.split("-p" + str(phase) + "-")[1]
                        for k in runs
                        if k.startswith(f"{scenario}-b{b}-p{phase}-")
                    ]
                    for b in range(4)
                ]
                for position in zip(*blocks, strict=True):
                    self.assertEqual(set(position), set(s.TREATMENTS))
                counts = Counter(a for group in blocks for a in pairwise(group))
                self.assertEqual((len(counts), max(counts.values())), (12, 1))
        self.assertEqual(len(runs["drop-b0-p0-shared-guard"].notices), 1)
        self.assertFalse(runs["missing-b0-p0-shared-control"].notices)

    def test_all_essential_sources_pinned(self):
        from verification import study22 as study

        p = study.pins()
        for module in (
            "clock_observer/lease21.py",
            "clock_observer/stream20.py",
            "clock_observer/authority22.py",
            "verification/study22.py",
            "verification/study21.py",
            "stream22.cpp",
            "EXPERIMENT-B14.22.md",
        ):
            self.assertEqual(len(p[module]), 64)

    def test_ties_and_one_tick(self):
        j = fixture()
        log = [
            auth.Notice(100, 100, 100, 200, 2, 2),
            auth.Notice(300, 300, 300, 400, 3, 3),
        ]
        auth.observe(log, 2, 500, 500)
        with self.assertRaises(ArithmeticError):
            auth.observe(log, 2, 501, 601)
        for idx in (2, 3, 4):
            b = events(j)
            del b[idx]
            with self.assertRaises(ValueError):
                report(j, b)
