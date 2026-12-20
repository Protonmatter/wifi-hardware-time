"""Exact vertex checks and sample-specific best-case budget."""

from fractions import Fraction
from itertools import product
import unittest
from clock_observer import station_holdover as h
from clock_observer import rate_vertices as v


class VertexTests(unittest.TestCase):
    def test_interior(self):
        pts = v.vertices([(80, 1), (120, 3)])
        self.assertEqual(pts, [(0, 120, 1), (20, 60, 1), (80, 0, 1)])
        self.assertEqual(min((j + 2 * r) // d for r, j, d in pts), 100)

    def test_no_lines(self):
        self.assertEqual(v.vertices([]), [(0, 0, 1)])
        self.assertEqual(v.ticks([h.Use(0, 0, 100, 0)], v.vertices([]))["100"], 100)
        self.assertEqual(
            v.ticks([h.Use(0, 0, 100, 100000000)], v.vertices([]))["100"], 0
        )

    def test_fractional(self):
        for lines in (
            [(10, 2), (17, 4)],
            [(20, 3), (25, 3), (25, 4)],
            [(9, 1), (20, 6), (31, 16)],
        ):
            pts = v.vertices(lines)
            for a, t in product(range(0, 100), [1, 2, 5]):
                age = Fraction(a, t)
                best = min((j + age * r) / d for r, j, d in pts)
                # All intersection slopes have denominator <=16.
                for den in range(1, 17):
                    for i in (0, 5, 11, 22, 47, 94, 201):
                        rate = Fraction(i, den)
                        self.assertLessEqual(
                            best,
                            max([0] + [n - rate * x for n, x in lines]) + age * rate,
                        )

    def test_strict_age(self):
        data = [h.Use(0, 0, 5000, 99_490_000)]
        self.assertEqual(v.ticks(data, [(100, 0, 1)])["100"], 1000)
        self.assertEqual(v.ticks(data, [(200, 1, 2)])["100"], 1000)
        self.assertEqual(v.ticks(data, [(0, 10**10, 1)])["100"], 0)

    def test_bad(self):
        x = h.Use(10, 0, 20, 0)
        with self.assertRaises(ValueError):
            v.ticks([x, x], [(0, 0, 1)])
        with self.assertRaises(ValueError):
            v.ticks([x], [(1, 0, 0)])
        for bad in [[(1, 0)], [(1, -1)], [(1, True)]]:
            with self.assertRaises(ValueError):
                v.vertices(bad)
