"""Exact feasible sets, quantization, prefix causality and ambiguity controls."""

from dataclasses import replace
from fractions import Fraction as F
from itertools import combinations
from random import Random
import unittest

from clock_observer import soc_clock as sc


def series(n=101, width=2200, ppm=38):
    return [
        sc.Tag(
            i + 1,
            10_000_000 * (i + 1) + 10 * ppm * i,
            10_000_000 * (i + 1) + 10 * ppm * i + width,
            10_000_000 * (i + 1) + 10 * ppm * i + width + 100,
            10_000_000 * (i + 1) + 10 * ppm * i + 11,
            1_000_000 * (i + 1),
            1_000_000 * (i + 1),
        )
        for i in range(n)
    ]


def oracle(rows, x):
    # Pair every boundary line, then check candidate vertices from first principles.
    lines = [(r.soc + 1, r.lo) for r in rows] + [(r.soc, r.hi + 1) for r in rows]
    feasible = []
    for (s, t), (z, w) in combinations(lines, 2):
        if s == z:
            continue
        a = F(t - w, s - z)
        b = t - a * s
        if a > 0 and all(
            a * (r.soc + 1) + b >= r.lo and a * r.soc + b <= r.hi + 1 for r in rows
        ):
            feasible.append((a, b))
    return min(a * x + b for a, b in feasible), max(
        a * (x + 1) + b for a, b in feasible
    )


class Geometry(unittest.TestCase):
    def test_quantized_hull_against_independent_vertices(self):
        rng = Random(143)
        for _ in range(35):
            rows = [
                replace(r, lo=r.lo - rng.randrange(800), soc=r.soc + 2**56)
                for r in series(6)
            ]
            poly = sc.fit(rows)
            for row in (rows[0], rows[2], rows[-1]):
                self.assertEqual(poly.project(row.soc), oracle(rows, row.soc))

    def test_nominal_fails_and_free_rate_passes(self):
        rows = series()
        poly = sc.fit(rows)
        self.assertGreater(poly.rates[0], 10)
        self.assertLess(poly.rates[0], F(1000038, 100000))
        self.assertGreater(poly.rates[1], F(1000038, 100000))
        self.assertGreater(sc.nominal_gap(rows), 0)

    def test_zero_area_and_empty(self):
        rows = [
            sc.Tag(
                i + 1,
                lower,
                lower + 19,
                lower + 30,
                lower + 1,
                100 * (i + 1),
                100 * (i + 1),
            )
            for i, lower in enumerate((1000, 2030, 3000))
        ]
        self.assertEqual(sc.fit(rows).rates, (F(10), F(10)))
        rows[1] = replace(rows[1], lo=2031, command=2032)
        with self.assertRaises(sc.Incompatible):
            sc.fit(rows)

    def test_reject_malformed_and_late(self):
        a, b, c = series(3)
        for row in (
            replace(b, seq=True),
            replace(b, command=b.hi + 1),
            replace(b, tsf=a.tsf),
            replace(b, lo=b.hi + 1),
            replace(b, soc=a.soc),
            replace(b, ready=c.lo),
            replace(b, hi=-1),
            replace(b, lo=1.0),
        ):
            with self.assertRaises(ValueError):
                sc.validate([a, row, c])
        for rows in ([], [a], [b, a]):
            with self.assertRaises(ValueError):
                sc.fit(rows)

    def test_prefix_does_not_leak(self):
        rows = series(20)
        raw = sc.Calibration()
        for row in rows[:10]:
            raw.observe(row)
        self.assertEqual(
            raw.region.project(rows[10].soc), oracle(rows[:10], rows[10].soc)
        )
        one = sc.prefix(rows)
        rows[10] = replace(rows[10], hi=rows[10].hi - 500)
        self.assertEqual(sc.prefix(rows)[:10], one[:10])
        self.assertEqual(sc.prefix(rows)[:10], sc.prefix(rows[:10]))

    def test_ambiguous_paths_and_positive_control(self):
        rows = series(80, width=2800)
        result = sc.ambiguity(rows, True)
        self.assertGreater(result["above_100"], 0)
        self.assertEqual(result["events"], len(sc.grid(rows, 0)))
        self.assertEqual(sc.ambiguity(series(80, width=400), True)["above_100"], 0)
        self.assertFalse(sc.ambiguity(series(10, width=30), False)["feasible"])

    def test_slope_change_resets(self):
        rows = series(20)
        rows[10:] = [replace(r, seq=r.seq + 1) for r in rows[10:]]
        groups = sc.segments(rows)
        self.assertEqual(list(map(len, groups)), [10, 10])
        self.assertEqual(sc.prefix(groups[1])[:2], [p.window for p in groups[1][:2]])
