"""Synthetic capture identity, ambiguity, and exact signed-skew checks."""

from dataclasses import replace
from fractions import Fraction as F
import itertools
import random
import unittest

from clock_observer import capture_identity as ci, soc_clock as sc


def tags():
    return [
        sc.Tag(
            i + 1,
            50_000_000 + i * 10_000_380,
            50_003_000 + i * 10_000_380,
            50_004_000 + i * 10_000_380,
            50_000_050 + i * 10_000_380,
            1_000_000 + i * 1_000_000,
            3_000_000 + i * 1_000_000,
        )
        for i in range(5)
    ]


def brute(host, edges, k):
    pairs = []
    for i, (a, b) in enumerate(host):
        options = list(itertools.product(range(a, b + 1), repeat=2))
        feasible = []
        for t, s in options:
            if abs(t - s) > k:
                continue
            if not i or any(
                edges[i - 1][0] <= t - x <= edges[i - 1][1]
                and edges[i - 1][2] <= s - y <= edges[i - 1][3]
                for x, y in pairs
            ):
                feasible.append((t, s))
        pairs = feasible
    return set(pairs)


class Paths(unittest.TestCase):
    def test_exact_minimum_one_ps_flip_and_both_directions(self):
        for e in ((11, 11, 8, 8), (8, 8, 11, 11)):
            host = [(0, 10), (8, 20)]
            self.assertIsNone(ci.path(host, [e], 1))
            x = ci.path(host, [e], 2)
            self.assertIsNotNone(x)
            self.assertEqual(ci.minimum(host, [e]), 2)
        self.assertIsNone(ci.minimum([(0, 1), (8, 9)], [(8, 8, 20, 20)]))

    def test_exhaustive_oracle_small_integer_histories(self):
        rng = random.Random(146)
        for _ in range(220):
            host = [(10 * i, 10 * i + rng.randrange(1, 6)) for i in range(4)]
            edges = [
                tuple(
                    a + v
                    for a in (rng.randrange(6, 13), rng.randrange(6, 13))
                    for v in (0, 2)
                )
                for _ in range(3)
            ]
            expected = None
            for k in range(6):
                possible = brute(host, edges, k)
                answer = ci.path(host, edges, k)
                self.assertEqual(bool(possible), answer is not None)
                if answer is not None:
                    self.assertIn(answer[-1], possible)
                    if expected is None:
                        expected = k
            self.assertEqual(ci.minimum(host, edges), expected)

    def test_unseen_history_and_constant_skew(self):
        rows = tags()
        out = ci.witness(rows)
        self.assertTrue(out["simultaneous"])
        self.assertEqual(out["order_swap_ps"], 290_000_000)
        self.assertEqual(out["fixed_soc_twice_radius_ps"], 290_000_000)
        self.assertEqual(out["stale_before_request"], len(rows))
        self.assertEqual(out["stale_after_previous_ready"], len(rows) - 1)
        self.assertEqual(out["min_skew_200_ps"], 0)
        self.assertEqual(out["min_skew_100_ps"], 0)
        self.assertLess(
            ci.witness(rows, command=True)["order_swap_ps"], out["order_swap_ps"]
        )

    def test_bin_jump_difference_and_signed_skew(self):
        a, b = tags()[:2]
        b = replace(b, tsf=a.tsf + 999_890)
        low, high = ci.delta(a, b, 100)
        self.assertIsInstance(high, F)
        self.assertLess(high, 0)
        self.assertLess(low, high)
        self.assertLessEqual(ci.delta(a, b, 200)[0], 0)
        self.assertGreaterEqual(ci.delta(a, b, 200)[1], 0)
        self.assertGreater(ci.delta(a, replace(b, tsf=a.tsf + 1_000_190), 100)[0], 0)

    def test_pairwise_budget_and_group_separation(self):
        a, b = tags()[:2]
        b = replace(b, tsf=a.tsf + 999890)
        row = ci.pair_scan([[a, b]])
        self.assertEqual(row["pairs"], 1)
        self.assertFalse(row["conflicts"]["200"])
        (item,) = row["conflicts"]["100"]
        gap = -ci.delta(a, b, 100)[1]
        self.assertEqual(F(*item["change_ps"]), gap)
        self.assertEqual(item["direction"], "decrease")
        for field, k in (("symmetric_min_ns", 2000), ("one_sided_min_ns", 1000)):
            self.assertLess((item[field] - 1) * k, gap)
            self.assertGreaterEqual(item[field] * k, gap)
        with self.assertRaises(ValueError):
            ci.pair_scan([[a, replace(b, seq=3)]])

    def test_equal_increment_swap_single_picosecond(self):
        host = [(10, 15), (25, 29)]
        edges = [(10, 15, 14, 17)]
        early = ci._earliest(host, edges)
        self.assertEqual(early, [10, 25])
        with self.assertRaises(ArithmeticError):
            ci.verify(host, edges, 4, [(10, 14), (25, 30)])
        with self.assertRaises(ArithmeticError):
            ci.verify(host, edges, 3, [(10, 14), (25, 29)])
        ci.verify(host, edges, 4, [(10, 14), (25, 29)])

    def test_well_formed_single_clock_contradiction(self):
        a, b = tags()[:2]
        with self.assertRaises(ValueError):
            ci.delta(a, replace(b, soc=b.soc + 5000), 100)
        with self.assertRaises(ValueError):
            ci.pair_scan([[a, replace(b, soc=b.soc + 5000)]])

    def test_no_witness_on_contradiction_and_no_cross_gap(self):
        rows = tags()
        bad = [rows[0], replace(rows[1], soc=rows[1].soc + 2000)]
        self.assertFalse(ci.witness(bad)["simultaneous"])
        with self.assertRaises(ValueError):
            ci.witness([rows[0], rows[2]])
        with self.assertRaises(ValueError):
            ci.path([(0, 2)], [], True)
        with self.assertRaises(ValueError):
            ci.path([(0, 2), (10, 11)], [(11, 9, 5, 6)], 1)
        with self.assertRaises(ValueError):
            ci.path([(2, 0)], [], 0)
        with self.assertRaises(ValueError):
            ci.witness([rows[0], replace(rows[1], soc=rows[0].soc)])
