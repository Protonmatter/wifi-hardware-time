"""B14.21B. Exhaustive finite reference for fixed and variable report time."""

from __future__ import annotations
import random
import unittest
from clock_observer import delays21 as d
from verification import study20
from clock_observer.validation18 import summary


class DelayTests(unittest.TestCase):
    def brute(self, n: int, cells: list[d.Tile]) -> None:
        latency = [[] for _ in range(n)]
        counts = [0] * n
        for a, b, u, v in cells:
            for x in range(u, v):
                for issue in range(max(x, a), b):
                    latency[x].append(issue - x)
                    counts[issue - x] += 1
        actual = d.analyze(n, cells)
        self.assertEqual(
            (actual["fixed"], actual["lag"]), (max(counts), counts.index(max(counts)))
        )
        self.assertEqual(
            {i for x, y in actual["passing"] for i in range(x, y)},
            {i for i, c in enumerate(counts) if 200 * c >= 199 * n},
        )
        waits = sorted(min(z) for z in latency if z)
        gap = max(map(len, "".join("X" if z else "-" for z in latency).split("X")))
        v = actual["variable"]
        self.assertEqual((v["credited"], v["gap"]), (len(waits), gap))
        self.assertEqual(v["latency"], summary(waits) if waits else None)
        self.assertEqual(v["immediate"], waits.count(0))
        for lag, c in enumerate(counts):
            self.assertEqual(d.at(cells, lag), c)

    def test_half_open_and_empty(self):
        for case in (
            [],
            [(4, 8, 0, 3)],
            [(1, 4, 0, 4), (4, 9, 0, 8)],
            [(0, 10, 0, 10)],
            [(4, 5, 0, 5), (8, 10, 2, 10)],
        ):
            self.brute(10, case)
        self.brute(200, [(0, 200, 0, 199)])

    def test_all_small_rectangles(self):
        for n in range(1, 7):
            for b in range(1, n + 1):
                for a in range(b):
                    for u in range(b):
                        for v in range(u + 1, b + 1):
                            self.brute(n, [(a, b, u, v)])

    def test_deficit_is_relative_to_the_goal(self):
        v = d.analyze(200, [(0, 200, 0, 199)])
        self.assertEqual(v["fixed_deficit"], 0)
        self.assertEqual(v["variable"]["deficit"], 0)
        self.assertEqual(v["variable"]["unserved"], 1)

    def test_every_target_and_delay(self):
        rng = random.Random(2121)
        for _ in range(180):
            n = rng.randint(5, 38)
            points = sorted({0, n, *(rng.randrange(n) for _ in range(6))})
            cells = []
            for i, a in enumerate(points[:-1]):
                b = points[i + 1]
                cuts = sorted({rng.randint(0, b) for _ in range(6)})
                cells.extend((a, b, u, v) for u, v in zip(cuts[::2], cuts[1::2]))
            self.brute(n, cells)

    def test_reject_overlap_or_impossible(self):
        for tiles in (
            [(0, 7, 0, 8)],
            [(1, 8, 0, 1), (1, 8, 0, 2)],
            [(1, 7, 5, 6), (6, 7, 5, 7)],
            [(True, 4, 1, 2)],
        ):
            with self.assertRaises(ValueError):
                d.analyze(10, tiles)

    def test_full_control_curve(self):
        s = study20.generated(True)
        m = d.labels.Design(True, 10)
        z = d.evaluate(s, m)
        regular = d.labels.score(s, m, limits=(100,))
        self.assertEqual(
            z["grid"], [x["methods"]["capped"]["100"]["credited"] for x in regular]
        )
        self.assertGreaterEqual(z["variable"]["credited"], z["fixed"])
