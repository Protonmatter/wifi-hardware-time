"""Check strict bin comparison against direct per-tick labels."""

from fractions import Fraction
import unittest
from verification import sensitivity22 as s
from clock_observer.labels21 import Anchor, interval
from clock_observer.joint_fit import Point


class Power(unittest.TestCase):
    def test_touch_counts_as_overlap(self):
        values = [(Fraction(1), Fraction(1), Fraction(4), Fraction(4))]
        self.assertEqual(s.thresholds(values, 2), (3, 3))
        self.assertEqual(
            [s.verdict(values, i) for i in (-1, 0, 1, 2, 3, 4, 5)],
            [
                "disjoint",
                "overlap",
                "contained",
                "contained",
                "contained",
                "overlap",
                "disjoint",
            ],
        )

    def test_signed_shifts(self):
        anchors = (Anchor(100, 240, 450), Anchor(400, 640, 475))
        pts = [interval(anchors, x, "intersection") for x in range(30, 333)]
        self.assertNotIn(None, pts)
        bands = [(pts[0][0], pts[-1][0], pts[0][1], pts[-1][1])]
        for i in range(300, 600):
            result = "overlap"
            if all(lo > i + 1 or hi < i for lo, hi in pts):
                result = "disjoint"
            if all(lo <= i and hi >= i + 1 for lo, hi in pts):
                result = "contained"
            self.assertEqual(s.verdict(bands, i), result)

    def test_shift_and_empty_training_group(self):
        cases = s.study({"generated": s.old.generated(False)})
        a = cases["interleaved"]["sessions"]["generated"]
        self.assertEqual(a["common_shift_matches"], 24)
        self.assertEqual(a["testable"], 22)
        self.assertEqual(a["with_later"], 0)
        self.assertEqual(cases["blocks"]["sessions"]["generated"]["testable"], 0)

    def test_separate_slices(self):
        a = s.h.fifo.Slice(0, 5, "active", (1,), (Anchor(0, 0, 100),))
        b = s.h.fifo.Slice(5, 10, "active", (2,), (Anchor(30, 30, 300),))
        bands, future = s.ranges(Point(0, 9, 200, 1), [a, b], [0, 5])
        self.assertTrue(future)
        self.assertEqual(s.verdict(bands, 200), "disjoint")
