"""Exact placement, identical target and feasibility counterexamples."""

from dataclasses import replace
from fractions import Fraction as F
import random
import unittest

from clock_observer.model import SCALE, NS
from clock_observer.placement import (
    direction,
    forecast,
    factorial,
    required_allowance,
    group_limits,
)
from clock_observer.placement_evidence import split
from tests.test_transitions_series import synthetic


class Geometry(unittest.TestCase):
    def test_held_out_read_cannot_select_origin_or_epoch(self):
        r = synthetic(1).record
        r.rows[:] = [
            replace(a, reads=(*a.reads, (a.begin - 100, a.begin - 99, 10)))
            for a in r.rows
        ]
        native, held = split(r)
        self.assertEqual(native.points, r.points)
        self.assertEqual(held[0][-1], 10)
        self.assertEqual(native.rows[0].best[1] - native.rows[0].best[0], 200)
        self.assertEqual(r.rows[0].best[2], 10)
        with self.assertRaises(ValueError):
            split(native)

    def test_prediction_has_no_target_value_and_keeps_half_ticks(self):
        s = synthetic(1)
        a = s.record.rows[0]
        m = s.record.rows[-1].q2 + 1
        # One changed ratio becomes visible 125 ms after the switch.
        h = [s.before[2][-1]]
        single, joint = forecast(a, h, m)
        expected = a.best[2] + F(2 * NS + 1, 2) + F(m - 2 * h[0].available, 100000)
        self.assertEqual(single, expected)
        self.assertEqual(joint, expected)
        self.assertEqual(
            forecast(
                a,
                h
                + [replace(h[0], begin=m // 2 + 10, available=m // 2 + 70, nominal=1)],
                m,
            ),
            (single, joint),
        )

    def test_direction_uses_one_shared_interval(self):
        self.assertEqual(direction(F(0), F(10), F(5), F(6)), "unresolved")
        self.assertEqual(direction(F(0), F(10), F(6), F(200)), "win")
        self.assertEqual(direction(F(10), F(0), F(6), F(200)), "loss")
        self.assertEqual(direction(F(10), F(10), F(1), F(20)), "equal")
        with self.assertRaises(ValueError):
            direction(F(0), F(1), F(5), F(4))

    def test_factorial_marginals_include_interaction(self):
        self.assertEqual(
            factorial(dict(SS=10, IS=8, SI=4, II=3)),
            dict(start_twice_fs=3, target_twice_fs=11, interaction_fs=1),
        )
        self.assertIsNone(factorial(dict(SS=None, IS=None, SI=None, II=None)))

    def test_pairwise_overlap_does_not_imply_joint_feasibility(self):
        limits = [(F(0), F(1)), (F(1), F(2)), (F(2), F(3))]
        zero = (F(0), F(0))
        self.assertEqual(required_allowance(limits[:2], [zero]), 0)
        self.assertEqual(required_allowance(limits[1:], [zero]), 0)
        self.assertEqual(required_allowance(limits, [zero, zero]), F(1, 2))
        self.assertEqual(required_allowance(limits, [(F(1), F(1))] * 2), 0)
        self.assertEqual(required_allowance([(F(301), F(100))], []), F(201, 2))

    def test_required_allowance_against_all_endpoint_pairs(self):
        rng = random.Random(6101)
        for _ in range(200):
            n = rng.randrange(1, 12)
            groups = [
                (F(rng.randrange(-30, 30), 3), F(rng.randrange(-30, 30), 7))
                for _ in range(n)
            ]
            moves = [
                (F(rng.randrange(-10, 0), 3), F(rng.randrange(10), 9))
                for _ in range(n - 1)
            ]
            worst = F(0)
            for i, (a, b) in enumerate(groups):
                for j in range(i, n):
                    lo, hi = groups[j]
                    earliest = sum(x for x, _ in moves[i:j])
                    latest = sum(y for _, y in moves[i:j])
                    worst = max(worst, a + earliest - hi, lo - b - latest)
            self.assertEqual(required_allowance(groups, moves), worst / 2)

    def test_impossible_intersection_retains_deficit(self):
        a = synthetic(1).record.rows[0]
        x, y, w = a.reads[-1]
        a = replace(a, reads=(*a.reads[:-1], (x, y, w + 401)))
        lo, hi = group_limits(a)
        self.assertEqual(lo - hi, 201)
        self.assertEqual((lo - hi) * SCALE // 2, 100_500_000)
        with self.assertRaises(ValueError):
            forecast(a, [], a.q2 + 2 * NS)
