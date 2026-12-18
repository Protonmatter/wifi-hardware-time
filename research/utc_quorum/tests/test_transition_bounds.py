"""All grid points, both switch directions and an unchanged trajectory."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer.model import SCALE
from clock_observer.provider import residual
from tests.test_clock_observer import row
from verification import transition_bounds as t


class Switch(unittest.TestCase):
    def test_exhaustive(self):
        for n in (9998, 10000, 10002):
            a = row(0, reads=((1000, 1100, 100000),), begin=1200, available=1300)
            b = row(
                1,
                reads=((1600, 1700, 100600),),
                begin=1800,
                available=1900,
                nominal=n,
                adjusted=10000,
            )
            values = []
            for u in range(900, 1201, 50):
                for v in range(1500, 1801, 50):
                    for switch in range(1100, 2001, 25):
                        elapsed = sum(
                            (a.ratio if x < switch else b.ratio) * 25
                            for x in range(u, v, 25)
                        )
                        values.append((600 - elapsed) * SCALE)
            self.assertEqual(
                t.envelope(a, b), (min(values) - 200 * SCALE, max(values) + 200 * SCALE)
            )
            status = t.check(a, b, residual(a, b))
            self.assertEqual(status["extra_fs"] == 0, n == 10000)
            self.assertFalse(status["miss"])

    def test_after_read_and_extremes(self):
        self.assertEqual(t.movement(100, 200, 300, F(1), F(2)), 100)
        self.assertEqual(t.movement(100, 200, 100, F(1), F(2)), 200)
        self.assertEqual(t.movement(100, 200, 150, F(1), F(2)), 150)
        a, b = row(0), row(1, 50000, nominal=10002000)
        self.assertTrue(t.check(a, b, residual(a, b))["old"])
        self.assertFalse(t.check(a, b, residual(a, b))["miss"])
        with self.assertRaises(ValueError):
            t.envelope(replace(a, available=b.available), b)
        with self.assertRaises(t.Mismatch):
            t.check(a, b, dict(residual(a, b), padded_low_fs=-(10**22)))
