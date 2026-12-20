"""Dense exact projections and generated independent observation checks."""

from __future__ import annotations
from dataclasses import replace
from fractions import Fraction as F
from itertools import combinations
import random
import unittest

from clock_observer import scan_envelopes as en, source_discrimination as sd


def fixture(n=6):
    return [
        sd.Point(
            5_000_000 + i * 10_000_380,
            10**15 + i * 1_000_038 + (21000 if i in (1, 4) else 0),
            10**14 + i * 1_000_000,
            None if i in (1, 4) else 4_995_000 + i * 10_000_380,
        )
        for i in range(n)
    ]


def dense(rows, first, outer, include):
    """Independent complete graph. No auxiliary vertices or sparse solver."""
    n = len(rows)
    d = [[0 if i == j else 10**50 for j in range(n + 1)] for i in range(n + 1)]
    for i, r in enumerate(rows):
        d[n][i] = (r.at + 1) * 100000
        d[i][n] = 0 if r.lo is None else -r.lo * 100000
    for i, j in combinations(range(n), 2):
        s = rows[j].soc - rows[i].soc
        d[i][j] = (s + outer) * 1000039
        d[j][i] = -(s - outer) * 1000037
    for alt in [False, True]:
        if alt and not include:
            continue
        indices = [i for i in range(n) if (i in first) == alt]
        for i, j in zip(indices, indices[1:]):
            dt = rows[j].tsf - rows[i].tsf
            lo = F((dt - 25 - outer) * 10**12, 1000200)
            hi = F((dt + 25 + outer) * 10**12, 999800)
            import math

            d[i][j] = min(d[i][j], math.ceil(hi) if outer else math.floor(hi))
            d[j][i] = min(d[j][i], -math.floor(lo) if outer else -math.ceil(lo))
    for k in range(n + 1):
        for i in range(n + 1):
            for j in range(n + 1):
                d[i][j] = min(d[i][j], d[i][k] + d[k][j])
    return d


class ProjectionTests(unittest.TestCase):
    def test_all_pairs_against_dense_closure(self):
        rng = random.Random(1410)
        first = frozenset({1, 4})
        seen = set()
        for _ in range(35):
            rows = [replace(r, tsf=r.tsf + rng.randint(-15, 15)) for r in fixture()]
            if rng.randrange(3) == 0:
                rows[3] = replace(rows[3], tsf=rows[3].tsf + 1000)
            for outer in (True, False):
                for keep in (True, False):
                    matrix = dense(rows, first, outer, keep)
                    bad = any(matrix[i][i] < 0 for i in range(len(matrix)))
                    seen.add(bad)
                    args = en.constraints(rows, first, outer, keep)
                    if bad:
                        with self.assertRaises(ValueError):
                            en.Projection(*args)
                        continue
                    g = en.Projection(*args)
                    for i, j in combinations(range(len(rows) + 1), 2):
                        self.assertEqual(
                            g.interval(3 * i, 3 * j), (-matrix[j][i], matrix[i][j])
                        )
        self.assertEqual(seen, {True, False})

    def test_extreme_ps_contact_and_no_accumulating_bins(self):
        a = frozenset({1, 4})
        rows = fixture()
        n, edges = en.constraints(rows, a, True, False)
        g = en.Projection(n, edges)
        lo, hi = g.interval(3, 12)
        self.assertEqual((lo, hi), ((3000000 - 1) * 1000037, (3000000 + 1) * 1000039))
        for v in (lo, hi):
            self.assertIsNotNone(sd.path(n, edges + [(3, 12, v, v)]))
        for v in (lo - 1, hi + 1):
            self.assertIsNone(sd.path(n, edges + [(3, 12, v, v)]))
        # Local ±1 bins alone admit three intervals each one bin too short.
        self.assertGreater(lo, 3 * 999999 * 1000037)

    def test_singleton_reset_and_infeasible_anchor(self):
        points = fixture(3)
        one = frozenset({1})
        result, s = en.analyze(points, one, False)
        self.assertIsNone(s)
        self.assertIsNone(result["minimum_phase_change_us"])
        bad = points.copy()
        bad[1] = replace(points[1], soc=1)
        with self.assertRaises(ValueError):
            en.analyze(bad, one, True)
        with self.assertRaises(ValueError):
            en.analyze(points, frozenset({0}), True)
        bad[1] = points[1]
        bad[2] = replace(points[2], lo=1, at=points[1].at + 1)
        with self.assertRaises(ValueError):
            en.analyze(bad, one, True)

    def test_hold_out_the_alternate_edge(self):
        rows = fixture()
        rows[4] = replace(rows[4], tsf=rows[4].tsf + 15000)
        args = (rows, frozenset({1, 4}), False)
        self.assertIsNotNone(en.Projection(*en.constraints(*args, False)))
        with self.assertRaises(ValueError):
            en.Projection(*en.constraints(*args, True))

    def test_phase_spends_one_step(self):
        # Two 1 ms pieces. Each rate contributes 0.2 us. A symmetric phase
        # shift consumes twice its magnitude in the two-piece step budget.
        for outer in (False, True):
            lo, hi = en.ordinary(100, 2100, 10**9, 10**9, outer)
            radius = F(127, 10) + F(int(outer), 2)
            self.assertEqual((lo / en.AS, hi / en.AS), (1100 - radius, 1100 + radius))
        with self.assertRaises(ValueError):
            en.ordinary(100, 2130, 10**9, 10**9, False)

    def test_known_pulse_inside_bounds(self):
        rows = fixture()
        for outer in (False, True):
            summary, s = en.analyze(rows, frozenset({1, 4}), outer)
            for lo, hi in summary["phase_us"]:
                self.assertLessEqual(F(*lo), 21000)
                self.assertGreaterEqual(F(*hi), 21000)
            self.assertEqual(F(*summary["minimum_phase_change_us"]), 0)
            a, b = s.rate(0)
            self.assertLessEqual(a, 0)
            self.assertGreaterEqual(b, 0)

    def test_common_slope_budget_at_contact(self):
        a = en.Secant(1000000, (10**12, 10**12), (10**12, 10**12), False)
        b = replace(a, dt=a.dt + 150)
        self.assertEqual(a.rate(0), (0, 0))
        for step in [0, 25]:
            value = en.common([a, b], step)
            self.assertFalse(value["intersects"])
            self.assertEqual(F(*value["extra_per_interval_us"]), 75 - step)
        self.assertTrue(en.common([a, a], 0)["intersects"])
        with self.assertRaises(ValueError):
            en.common([a], 25)
        with self.assertRaises(ValueError):
            a.rate(True)


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.a = en.Snapshot(
            (110, 112),
            114,
            (60, 70),
            118,
            "control",
            1,
            2,
            (0, 0),
            (-1, 1),
            ((0, 0), (100, 100), (500, 500), (600, 600)),
            (0, 0),
        )
        self.b = replace(
            self.a, event=(122, 125), available=132, effective=(118, 119), expires=150
        )

    def test_simultaneous_changes_and_cancellation(self):
        r = en.transition(
            self.a,
            replace(self.b, selector=(1, 1), generation=3, global_ps=(-600, -600)),
            132,
        )
        for key in (
            "mac_changed",
            "bank_changed",
            "generation_changed",
            "global_changed",
        ):
            self.assertTrue(r[key])
        self.assertFalse(r["total_changed"])
        self.assertFalse(any(r["bank_offsets_changed"]))

    def test_overlap_and_effective_time(self):
        result = en.transition(self.a, replace(self.b, global_ps=(1, 6)), 132)
        self.assertFalse(result["global_changed"])
        for bad in (
            dict(available=133),
            dict(effective=(120, 123)),
            dict(effective=(110, 111)),
            dict(expires=125),
            dict(epoch=2),
            dict(source="unknown"),
            dict(complete=False),
            dict(selector=(0, 2)),
            dict(generation=1),
            dict(event=(112, 116)),
            dict(provenance="same_pair"),
        ):
            self.assertFalse(
                en.transition(self.a, replace(self.b, **bad), 132)["resolved"]
            )

    def test_inactive_mapping_changed(self):
        b = replace(self.b, by_bank=(*self.a.by_bank[:3], (500, 500)))
        r = en.transition(self.a, b, 132)
        self.assertEqual(r["bank_offsets_changed"], [False, False, False, True])
        self.assertFalse(r["total_changed"])
