"""Exact residual, movement and expiry tests. No Windows or hardware calls."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer import residual as r
from clock_observer.model import NS, SCALE


def block(ppm, uncertainty=0):
    return r.Span(5 * NS * SCALE, ppm * 5000 * SCALE, uncertainty * SCALE, 0)


def history(slow, fast, pad=0, initial=None):
    blocks = [block(slow, pad)] * 5 + [block(fast, pad)]
    first = r.Span(25 * NS * SCALE, 25_000 * slow * SCALE, 5 * pad * SCALE, 0)
    full = r.Span(
        first.duration + blocks[-1].duration,
        first.movement + blocks[-1].movement,
        6 * pad * SCALE,
        0,
    )
    return r.learn(first, full, blocks, initial)


class Arithmetic(unittest.TestCase):
    def test_rate_and_switch(self):
        a = history(-20, -20)
        self.assertEqual(
            (a.rolling, a.adaptive, a.allowance), (-20_000_000, -20_000_000, 2_000_000)
        )
        b = history(-20, 10, initial=a.frozen)
        self.assertEqual(
            (b.frozen, b.rolling, b.adaptive), (-20_000_000, -15_000_000, 10_000_000)
        )
        self.assertTrue(b.switched)
        self.assertEqual(b.allowance, 30_000_000)
        self.assertFalse(history(0, 2, 5000).switched)
        self.assertTrue(history(0, 2, 4999).switched)

    def test_ties_and_interval_division(self):
        self.assertEqual(r.Span(2 * r.PPT, 1, 0, 0).rate().center, 0)
        self.assertEqual(r.Span(2 * r.PPT, -3, 0, 0).rate().center, -2)
        s = r.Span(1_000_000, -13, 4, 7)
        f = s.rate()
        for n in (-17, -9):
            for d in (999_993, 1_000_007):
                self.assertLessEqual(abs(F(n * r.PPT, d) - f.center), f.radius)
        self.assertEqual(s.radius_at(f.center), 4 * r.PPT + abs(f.center) * 7)

    def test_movement_classification_and_paired_counts(self):
        cases = ((10_000, "covered"), (10_001, "violated"), (9_999, "covered"))
        for error, label in cases:
            for sign in (1, -1):
                t = replace(block(0), movement=sign * error * SCALE)
                self.assertEqual(t.score(0).state, label)
                self.assertEqual(
                    replace(t, uncertainty=2 * SCALE).score(0).state, "unresolved"
                )
        t = replace(block(0), movement=10_000 * SCALE + 1)
        self.assertEqual(
            (t.score(0).point, t.score(0).upper, t.score(0).state),
            (10_000, 10_001, "violated"),
        )
        a = r.Comparison()
        for ppm in (0, 1, 2):
            a.add(block(ppm), dict(frozen=0, adaptive=2_000_000))
        result = a.summary()
        self.assertEqual(
            result["adaptive_vs"]["frozen"], dict(wins=1, ties=1, losses=1)
        )

    def test_aging_both_sides_of_cap(self):
        for g, age in (
            (160_000, 120 * NS),
            (390_000, 5 * NS),
            (127_026, 136_487_000_000),
            (400_000, 0),
        ):
            self.assertEqual(r.deadline(g, 2_000_000), age + 1)
            self.assertEqual(r.aged(g, age, 2_000_000), 400_000)
            self.assertEqual(r.aged(g, age + 1, 2_000_000), 400_001)
        for g, t, rate in (
            (False, 1, 1),
            (400001, 1, 1),
            (0, -1, 1),
            (0, True, 1),
            (0, 0, 0),
            (1, 1, 3.2),
        ):
            with self.assertRaises(ValueError):
                r.aged(g, t, rate)

    def test_bad_geometry(self):
        for args in (
            (1, 2, 0, 1),
            (False, 0, 0, 0),
            (10, 0, -1, 0),
            (10, 1.5, 0, 0),
            (10, False, 0, 0),
        ):
            with self.assertRaises(ValueError):
                r.Span(*args)
        with self.assertRaises(ValueError):
            r.learn(block(1), block(1), [block(1)] * 6, None)
