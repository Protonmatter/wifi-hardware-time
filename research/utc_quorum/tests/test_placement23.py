"""Schedule controls including exact half-open boundaries and variable phase counts."""

from itertools import combinations
import random
import unittest
from fractions import Fraction
from clock_observer import placement23 as p


class PhaseTests(unittest.TestCase):
    def test_compare_literal_enumeration(self):
        rng = random.Random(14569)
        for _ in range(230):
            n = rng.randrange(8, 50)
            flags = [rng.randrange(3) > 0 for _ in range(n)]
            runs = [
                (a, b)
                for a, b in zip(
                    [a for a in range(n) if flags[a] and (a == 0 or not flags[a - 1])],
                    [
                        b
                        for b in range(1, n + 1)
                        if flags[b - 1] and (b == n or not flags[b])
                    ],
                    strict=True,
                )
            ]
            step = rng.randrange(3, n + 1)
            jitter = rng.randrange((step + 1) // 2)
            result = p.fold(runs, n, step, jitter)
            fractions = []
            for phase in range(step):
                ids = range(phase, n, step)
                served = sum(
                    all(flags[max(0, x - jitter) : x + jitter + 1]) for x in ids
                )
                fractions.append(Fraction(served, len(ids)))
            self.assertEqual(
                result["passing"], sum(f >= Fraction(199, 200) for f in fractions)
            )
            for key, f in (("minimum", min(fractions)), ("maximum", max(fractions))):
                row = result[key]
                self.assertEqual(row["phase"], fractions.index(f))
                self.assertEqual(Fraction(row["credited"], row["offered"]), f)

    def test_joint_gap_packing(self):
        for bits in range(256):
            gaps = [i for i in range(8) if bits & (1 << i)]
            hits = [(i, i + 1) for i in range(8) if i not in gaps]
            for s in (1, 2, 3, 5):
                brute = max(
                    len(v)
                    for n in range(len(gaps) + 1)
                    for v in combinations(gaps, n)
                    if all(b - a >= s for a, b in zip(v, v[1:]))
                )
                self.assertEqual(p.holes(hits, 8, s)["max_missed"], brute)
        self.assertEqual(p.holes([(4, 5)], 8, 4)["max_missed"], 2)
        self.assertEqual(p.holes([(1, 2)], 3, 4)["max_missed"], 1)

    def test_empty_phases_and_nonmaximal_runs_refused(self):
        with self.assertRaises(ValueError):
            p.holes([(3, 3)], 8, 4)
        for runs, length, step, jitter in [
            ([], 2, 3, 0),
            ([], 3, 2, 1),
            ([(0, 2), (2, 4)], 4, 3, 0),
        ]:
            with self.assertRaises(ValueError):
                p.fold(runs, length, step, jitter)
