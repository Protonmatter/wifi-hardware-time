"""Independent constraints for B14.14A timing alternatives."""

from fractions import Fraction as F
import unittest

from clock_observer import counter_worlds as cw
from clock_observer.joint_fit import Point


def sample(dip=90, width=2000):
    return [
        Point(
            1000 + i * 10_000_000,
            1000 + i * 10_000_000 + width,
            1_000_000 + i * 1_000_000 - (dip if i == 2 else 0),
            10_000_000 + 999962 * i,
        )
        for i in range(5)
    ]


class WorldTests(unittest.TestCase):
    def test_three_worlds_no_additive_floor(self):
        pts = sample()
        d = cw.solve(pts, 2, pts[2].lo + 50, pts[2].hi)
        base = d["windows"]["submission"]
        self.assertTrue(all(base[k] for k in ("motion", "shift_t", "shift_s", "split")))
        self.assertEqual(d["t_change_ps"], 90 * 10**6)
        self.assertEqual(d["s_change_millionths"], -89996580)
        self.assertLess(abs(base["witness_skew_ps"] - 90 * 10**6), 200)
        self.assertEqual(d["chord_sign"], "T_before_S")
        self.assertGreater(d["s_shift_range"][0], 86 * 10**6)
        self.assertLess(d["t_shift_range"][1], -86 * 10**6)

    def test_only_narrow_split_fails(self):
        pts = sample(width=600)
        r = cw.solve(pts, 2, pts[2].lo, pts[2].hi)
        self.assertFalse(r["windows"]["submission"]["split"])
        self.assertTrue(r["windows"]["submission"]["motion"])
        self.assertTrue(r["windows"]["submission"]["shift_t"])

    def test_other_direction(self):
        pts = sample(-70)
        r = cw.solve(pts, 2, pts[2].lo, pts[2].hi)
        self.assertEqual(r["chord_sign"], "S_before_T")
        self.assertLess(r["windows"]["submission"]["witness_skew_ps"], 0)

    def test_earlier_fence_changes_eligibility(self):
        pts = sample()
        r = cw.solve(pts, 2, pts[2].hi - 200, pts[2].hi)
        self.assertTrue(r["windows"]["submission"]["split"])
        self.assertFalse(r["windows"]["command"]["split"])
        r = cw.solve(pts, 2, pts[2].lo, pts[2].lo + 10)
        self.assertFalse(r["windows"]["terminal"]["split"])

    def test_knot_check(self):
        a = cw.Knot(F(0), F(0), 0, 0)
        b = cw.Knot(F(1_000_000), F(999962), 10**12, 10**12)
        self.assertEqual(cw.realize([a, b]), [0, 10**12])
        self.assertIsNone(cw.realize([b, a]))
        self.assertIsNone(cw.realize([a, cw.Knot(F(2), F(3), 10**12, 10**12)]))

    def test_no_kinematic_inference_from_equal_word(self):
        pts = sample(0)
        r = cw.solve(pts, 2, pts[2].lo, pts[2].hi)
        self.assertEqual(r["chord_sign"], "coincident")
        self.assertEqual(r["windows"]["submission"]["witness_skew_ps"], 0)
        self.assertTrue(r["t_shift_range"][0] <= 0 <= r["t_shift_range"][1])

    def test_narrow_affine_enclosure(self):
        a = sample(98)
        lo, hi, _, _ = cw.shifts(a)
        for n in range(101):
            slope = F(1_000_000, 999962) + F(n - 50, 10**9)
            outside = a[:2] + a[3:]
            left = max(z.tsf - slope * (z.soc + 1) for z in outside)
            h = min(z.tsf + 1 - slope * z.soc for z in outside)
            self.assertLessEqual(lo, a[2].tsf - slope * (a[2].soc + 1) - h)
            self.assertGreaterEqual(hi, a[2].tsf + 1 - slope * a[2].soc - left)

    def test_reject_unordered_and_out_of_bounds(self):
        pts = sample()
        for i in (0, True, 4, 5):
            with self.assertRaises(ValueError):
                cw.solve(pts, i, 0, 0)
        with self.assertRaises(ValueError):
            cw.shifts(pts[::-1])
