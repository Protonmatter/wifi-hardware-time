"""Conditional derivative, translation and forecast controls."""

from fractions import Fraction as F
import random
import unittest

from clock_observer import correction_motion as m
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Window, HZ


def example(offsets, epoch=1):
    return [
        Window(
            i * HZ + 4000,
            i * HZ + 5000,
            Point(i * HZ, i * HZ + 3000, i * 10**6 + u, 999962 * i),
            epoch,
        )
        for i, u in enumerate(offsets)
    ]


class MotionTests(unittest.TestCase):
    def test_reachability(self):
        rows = example([0, 0, 0, 0])
        t, d = m.translation(rows)
        self.assertEqual(d, 300000000)
        self.assertEqual(len(t), 4)
        for amount in (0, d):
            for w, x in zip(rows, t):
                self.assertTrue(w.p.lo * 100000 <= x + amount <= w.p.hi * 100000)
        self.assertIsNone(m.reachable(rows, d + 1))

    def test_asymmetric_windows(self):
        a = Window(90, 100, Point(0, 80, 10, 10), 1)
        b = Window(10200, 10400, Point(10050, 10150, 1010, 1010), 1)
        t, d = m.translation([a, b])
        self.assertEqual(d, 3039000)
        self.assertEqual(t[1] - t[0], 1000039000)

    def test_broken_epochs(self):
        rows = example([0, 0])
        for bad in (
            [rows[1], rows[0]],
            rows + rows,
            example([0]) + example([0, 0], 3)[1:],
        ):
            with self.assertRaises(ValueError):
                m.check(bad)
        with self.assertRaises(ValueError):
            m.translation(example([0, 5000]))

    def test_exact_area(self):
        for value in (0, 10, -39, 100, 141, -180, 199):
            area = F(value)
            alpha, peak, slew = m.pulse(area, 10**12)
            self.assertEqual(peak * (1 - alpha), area)
            self.assertLessEqual(abs(peak), 200)
            self.assertEqual(abs(peak) / alpha, slew)
        with self.assertRaises(ValueError):
            m.pulse(F(200), 10**12)

    def test_gap_bounds(self):
        a, b = example([0, 0])
        x = m.interval(a.p, b.p, 25, 0)
        self.assertEqual(x.duration, 999963 * 1000039)
        y = m.interval(a.p, b.p, 25, 5)
        self.assertEqual(y.duration, x.duration + 10**7)
        self.assertTrue(y.lower <= x.lower <= x.upper <= y.upper)
        self.assertEqual(m.interval(a.p, b.p, 25, None).duration, 1000300000000)

    def test_enclose_fraction(self):
        rng = random.Random(613)
        for _ in range(400):
            u = rng.randint(-150, 150)
            a, b = example([0, u])
            j = rng.choice([0, 25])
            d = m.interval(a.p, b.p, j, 0)
            low = F((10**6 + u - 1 - j) * 10**12, 999963 * 1000039) - 10**6
            high = F((10**6 + u + 1 + j) * 10**12, 999961 * 1000037) - 10**6
            self.assertTrue(d.lower <= low * 10**6 < d.lower + 1)
            self.assertTrue(d.upper - 1 < high * 10**6 <= d.upper)

    def test_future_integral(self):
        for k in (0, 1, 25, 200, 400, 1600):
            for r in (-200, -137, -10, 0, 147, 200):
                for ms in m.AGES:
                    t = F(ms, 1000)
                    turn = min(t, F(200 - r, k)) if k else t
                    high = r * turn + F(k, 2) * turn**2 + 200 * (t - turn)
                    n, d = m.upper_area(r * 10**6, k, ms)
                    self.assertEqual(F(n, d), high)

    def test_cutoff_and_fork(self):
        self.assertFalse(m.enough(-200000000, 200000000, 0, 1023, 25))
        self.assertTrue(m.enough(0, 0, 0, 1023, 25))
        self.assertFalse(m.enough(-49495000, 49495000, 0, 1000, 25))
        self.assertTrue(m.enough(-49494999, 49494999, 0, 1000, 25))

    def test_rate_break(self):
        seq = example([0, 0, 0, 140, 140])
        data = m.evidence(seq, 0, 0)
        self.assertEqual(m.trace(data, 0, 0)["conflict"], 4)
        self.assertIsNone(m.trace(data, 0, 1600)["conflict"])
        self.assertGreater(m.local(data)["lower_micro_ppm_s"], 120 * 10**6)
        self.assertEqual(m.local(data)["disjoint"]["10"], 1)
        self.assertNotIn("supported", m.trace(data, 0, 0))

    def test_suffix_blind(self):
        rows = example([0, 0, 0, 0, 0, 140])
        seq = m.evidence(rows, 25, 0)
        self.assertEqual(seq[:5], m.evidence(rows[:5], 25, 0))
        states = list(m.ranges(seq, 10))
        self.assertEqual(states[:5], list(m.ranges(seq[:5], 10)))
        self.assertIsNone(states[-1])

    def test_fresh_epoch(self):
        rows = example([0, 0, 0]) + example([0, 0, 0, 150, 150], 2)[3:]
        t = m.trace(m.evidence(rows, 0, 0), 0, 0)
        self.assertIsNone(t["conflict"])
        self.assertEqual(t["anchors"], 5)

    def test_invalid_model(self):
        a, b = example([0, 0])
        for j, s in [(False, 5), (-1, 0), (25, -1), (10, False)]:
            with self.assertRaises(ValueError):
                m.interval(a.p, b.p, j, s)
        with self.assertRaises(ValueError):
            m.interval(b.p, a.p, 25, None)
        with self.assertRaises(ValueError):
            m.trace([()], 25, -1)

    def test_coverage_monotonicity(self):
        batches = m.evidence(example([0, 1, 1, 12, 13, 19, 17, 14, 5, 1]), 0, 0)
        good = [m.trace(batches, 0, k) for k in range(100)]
        flags = [a["conflict"] is None for a in good]
        self.assertEqual(sorted(flags), flags)
        self.assertIn(True, flags)
        self.assertIn(False, flags)
