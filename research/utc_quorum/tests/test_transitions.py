"""Joint switch timing on synthetic observations with known histories."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer.model import NS, Observation
from clock_observer.piecewise import fit, project

BASE = 1_800_000_000 * NS


def history(rates=(0, 0, 80, 80, -40), width=100):
    """Exact motion, one switch halfway through each change gap. Rates in ppm."""
    result = []
    for i, rate in enumerate(rates):
        q = NS + i * NS // 4
        if not i:
            w = BASE
        else:
            w += NS // 4 + (rates[i - 1] + rate) * 125
        result.append(
            Observation(
                i, ((q - width, q + width, w),), q + 2000, q + 4000, 10**6, 10**6 + rate, False, "ac", q, 0, 0
            )
        )
    return result


class Geometry(unittest.TestCase):
    def test_multiswitch_signs_and_shared_intercept(self):
        rows = history(width=0)
        fit0 = fit(rows)
        self.assertEqual(fit0.status, "feasible")
        self.assertEqual(fit0.switches, {2: (F(1_375_000_000),) * 2, 4: (F(1_875_000_000),) * 2})
        broader = fit(history(), 100)
        for index, (lo, hi) in broader.switches.items():
            self.assertLess(lo, fit0.switches[index][0])
            self.assertGreater(hi, fit0.switches[index][1])

    def test_pairwise_solution_may_be_jointly_impossible(self):
        # Middle intercept must equal 0 on the left and 4 on the right.
        boxes = [(F(0), F(0)), (F(0), F(4)), (F(4), F(4))]
        edge = (F(0), F(0))
        self.assertIsNotNone(project(boxes[:2], [edge]))
        self.assertIsNotNone(project(boxes[1:], [edge]))
        self.assertIsNone(project(boxes, [edge, edge]))

    def test_tight_edge_projection_and_hidden_segment(self):
        a, b = (F(0), F(0)), (F(3), F(3))
        result = project([a, None, b], [(F(0), F(2)), (F(0), F(2))])
        boxes, gaps = result
        self.assertEqual(boxes[1], (F(1), F(2)))
        self.assertEqual(gaps, [(F(1), F(2))] * 2)
        self.assertIsNone(project([a, None, b], [(F(0), F(1))] * 2))

    def test_masked_wall_never_enters_fit(self):
        rows = history((0, 0, 20, 0, 0))
        old = fit(rows, omit={2})
        self.assertEqual(old.status, "feasible")
        a, b, w = rows[2].reads[0]
        rows[2] = replace(rows[2], reads=((a, b, w + 500_000),))
        self.assertEqual(fit(rows, omit={2}), old)
        self.assertNotEqual(fit(rows).status, "feasible")

    def test_all_seven_reads_constrain_intercept(self):
        rows = history((0, 0, 0))
        a, b, w = rows[1].reads[0]
        rows[1] = replace(rows[1], reads=((a, b, w), (b + 50, b + 100, w + 400)))
        self.assertEqual(fit(rows).status, "inconsistent_reads")
        self.assertEqual(fit(rows, 100).status, "feasible")
        self.assertEqual(fit(rows, 100).switches, {})

    def test_reject_bad_domain_and_no_cross_epoch_solution(self):
        rows = history()
        for arg in (True, -1, 0.2):
            with self.assertRaises(ValueError):
                fit(rows, arg)
        for bad in (
            [],
            rows[::-1],
            rows[:2] + rows[3:],
            [rows[0], replace(rows[1], disabled=True)],
            [rows[0], replace(rows[1], power="battery")],
        ):
            with self.assertRaises(ValueError):
                fit(bad)
        for skip in ({0}, {4}, {7}):
            with self.assertRaises(ValueError):
                fit(rows, omit=skip)
