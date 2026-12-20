"""Exact B13.2 guard and shared-intercept counterexamples."""

from fractions import Fraction
from random import Random
import unittest

from clock_observer import application as app, holdover as h


class Deadline(unittest.TestCase):
    def test_existing_lifetime_and_beyond_four_seconds(self):
        for sign in (-1, 1):
            for radius in (0, 1, 127026, 399999, 400000, 400001):
                self.assertEqual(
                    h.deadline(radius, 100_000_000, sign * 20_000_000),
                    app.lifetime(radius, Fraction(sign, 50000)),
                )
            self.assertEqual(
                h.deadline(127026, 34_594_800, sign * 20_000_000), 5_000_000_001
            )
        self.assertIsNone(h.deadline(400000, 0, 0))
        self.assertEqual(h.deadline(400001, 0, 0), 0)
        self.assertEqual(h.deadline(0, 1, 0), 400000 * 10**12 + 1)
        with self.assertRaises(ValueError):
            h.deadline(0, True, 0)
        with self.assertRaises(ValueError):
            h.deadline(-1, 100, 0)

    def test_future_both_signs(self):
        for sign in (-1, 1):
            d = h.future(sign * 20_000_000)
            self.assertEqual(d["shared_start_error_ns"], 0)
            self.assertEqual(d["worst_error_ns"], 600000)
            self.assertEqual(d["symmetric_interval_worst_ns"], 727026)
            self.assertEqual(d["errors_ns"][1] - d["errors_ns"][0], 1000000)
            self.assertEqual(d["reduced_guard_ns"], 400000)
            self.assertGreater(d["worst_error_ns"], d["reduced_guard_ns"])


class RateWitness(unittest.TestCase):
    def test_brute_grid_unequal_legs(self):
        rng = Random(132)
        for _ in range(125):
            rows = []
            for j in range(5):
                q = 10**9 * (j + 1)
                delta = rng.randint(-8, 8)
                rows.append(h.Packet(q, q + 100 + delta, q + 100 + delta, q + 200))
            x = rows[-1].q4
            m = rng.randint(85, 101)

            # Enumerate all clock pairs with direct rational intercept bands.
            def band(r):
                f = Fraction(r, 10**9)
                return (
                    max(p.t3 - p.q4 + m - f * (p.q4 - x) for p in rows),
                    min(p.t2 - p.q1 - m - f * (p.q1 - x) for p in rows),
                )

            bands = {r: band(r) for r in range(-7, 8)}
            widths = [
                b - a
                for a, v in bands.items()
                for b, w in bands.items()
                if a <= b and max(v[0], w[0]) <= min(v[1], w[1])
            ]
            expected = max(widths, default=None)
            pair = h.widest(rows, m, limit=7)
            self.assertEqual(None if pair is None else pair.high - pair.low, expected)
            self.assertEqual(pair, h.widest(rows[::-1], m, limit=7))

    def test_touch_identical_or_impossible(self):
        q = 10**9
        rows = [
            h.Packet(q, q + 5, q + 5, q + 10),
            h.Packet(2 * q, 2 * q + 5, 2 * q + 5, 2 * q + 10),
        ]
        self.assertIsNone(h.widest(rows, 6))
        pair = h.widest(rows, 5)
        self.assertEqual(pair.high - pair.low, 0)
        self.assertEqual(pair.left, pair.right)
        self.assertIsNone(h.certificate(rows, 5)["integer_example"])
        self.assertFalse(h.certificate(rows, 6)["feasible"])
        examples = [
            h.Packet(q, q + 1_000_000, q + 1_000_000, q + 2_000_000),
            h.Packet(2 * q, 2 * q + 1_000_000, 2 * q + 1_000_000, 2 * q + 2_000_000),
        ]
        simple = h.certificate(examples, 200_000)["integer_example"]
        self.assertEqual(simple["rates_ppm"], [-100, 100])
        self.assertGreaterEqual(simple["minimum_leg_floor_ns"], 200_000)
        with self.assertRaises(ValueError):
            h.widest([], 0)
        with self.assertRaises(ValueError):
            h.widest([h.Packet(q, 1, 2, q - 1)], 0)
        with self.assertRaises(ValueError):
            h.widest(rows, -1)
