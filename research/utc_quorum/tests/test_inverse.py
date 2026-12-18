"""Inverse checks against direct forward-envelope membership, including edge cases."""

from dataclasses import replace
from fractions import Fraction
from random import Random
import unittest

from clock_observer.station import Tsf
from clock_observer import inverse as inv

HZ = 10_000_000
A = Tsf(1, 1_000_000, HZ, HZ + 100, HZ + 1000)
B = Tsf(3, 3_000_000, 3 * HZ, 3 * HZ + 100, 3 * HZ + 1000)
E = inv.Event(2_000_000, 2 * HZ + 3000, 2)
T = inv.Epoch(HZ, 0, 10 * HZ)


class Exact(unittest.TestCase):
    def test_forward_membership(self):
        rng = Random(347)
        for hz in (999983, 10_000_000, 3_125_000):
            for _ in range(80):
                s = replace(
                    A,
                    lower_qpc=10000,
                    upper_qpc=10000 + rng.randrange(5),
                    available_qpc=10100,
                )
                e = s.tsf_us + rng.randrange(-70, 71)
                low, high = inv.inverse(s, e, hz)
                for q in range(8900, 11100):
                    x = q - s.lower_qpc
                    y = q - s.upper_qpc - 1
                    direct = (s.tsf_us - 25) * hz + y * (
                        999800 if y >= 0 else 1000200
                    ) <= (e + 1) * hz and (s.tsf_us + 26) * hz + x * (
                        1000200 if x >= 0 else 999800
                    ) >= e * hz
                    self.assertEqual(low <= q <= high, direct)

    def test_holdout_and_order(self):
        fast = inv.immediate(T, E, A)
        later = inv.settled(T, E, A, B)
        self.assertEqual((fast.state, later.state), ("available", "available"))
        self.assertGreaterEqual(later.lo, fast.lo)
        self.assertLessEqual(later.hi, fast.hi)
        self.assertEqual(later.at, B.available_qpc)
        self.assertEqual(
            inv.settled(T, E, A, replace(B, sequence=4)).state, "missing_sequence"
        )
        self.assertEqual(inv.settled(T, E, A, None).state, "missing_sequence")
        delayed = replace(A, available_qpc=B.available_qpc + 5)
        self.assertEqual(inv.immediate(T, E, delayed).state, "pending")
        self.assertEqual(inv.settled(T, E, delayed, B).at, delayed.available_qpc)
        self.assertEqual(inv.immediate(T, E, A), fast)

    def test_clock_and_deadline_boundaries(self):
        for dt in (25, 26):
            self.assertEqual(
                inv.immediate(T, replace(E, tsf_us=A.tsf_us + dt), A).state, "ambiguous"
            )
        self.assertEqual(
            inv.settled(T, E, A, replace(B, tsf_us=E.tsf_us + 26)).state, "ambiguous"
        )
        self.assertEqual(
            inv.settled(T, E, A, replace(B, tsf_us=B.tsf_us + 10000)).state,
            "inconsistent",
        )
        self.assertEqual(
            inv.settled(
                T,
                E,
                A,
                replace(
                    B,
                    lower_qpc=4 * HZ + 102,
                    upper_qpc=4 * HZ + 110,
                    available_qpc=5 * HZ,
                ),
            ).state,
            "stale_gap",
        )
        for offset, state in ((0, "available"), (1, "late")):
            self.assertEqual(
                inv.limit(T, Fraction(HZ), Fraction(HZ + 50), 4 * HZ + offset).state,
                state,
            )
        self.assertEqual(
            inv.limit(T, Fraction(HZ), Fraction(HZ + 50), HZ - 1).state, "future"
        )
        with self.assertRaises(ValueError):
            inv.inverse(A, True, HZ)
        with self.assertRaises(ValueError):
            inv.inverse(A, E.tsf_us, 0)
