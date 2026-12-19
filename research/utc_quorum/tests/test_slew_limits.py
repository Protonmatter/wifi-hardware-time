"""Closed-form checks against an independent rational integral."""

from fractions import Fraction as F
from itertools import product
import unittest
from clock_observer import slew_limits as s
from clock_observer.recent_anchors import pieces
from tests.test_recent_anchors import series, window


def integral(u, k, t):
    rate = F(u, 10**6)
    sec = F(t, 10**12)
    ramp = min(sec, (200 - rate) / k)
    return (ramp * (rate + k * ramp / 2) + 200 * (sec - ramp)) * 10**6


class SlewTests(unittest.TestCase):
    def test_last_rate(self):
        for mean in (-40, 0, 40):
            self.assertEqual(
                s.terminal_profile(F(mean), 10**12),
                (F(105 if mean else 50), F(310 if mean else 150)),
            )
        for mean, dt in [(105, 10**12), (0, 10**11), (100, 10**12), (0, 0)]:
            with self.assertRaises(ValueError):
                s.terminal_profile(F(mean), dt)

    def test_separation(self):
        d = 199000000
        a = 10099500000
        self.assertEqual(s.separation(d, a), 200000000)
        self.assertLess(s.separation(d, a - s.TICK), 200000000)
        with self.assertRaises(ValueError):
            s.separation(d, d)

    def test_prefix_sensitive(self):
        from dataclasses import replace

        for lag, passed in [(25000, False), (240000, True)]:
            y = window(1, 1983, delay=lag)
            x = replace(window(0, 2500), stop=y.q)
            summary = s.terminal_pair([x, y])
            self.assertEqual(summary["prefix"], 1)
            self.assertEqual(summary["changed"], int(passed))
            self.assertEqual(
                summary["excluded"], x.stop - x.q + (y.stop - y.q if passed else 0)
            )
        self.assertEqual(s.terminal_pair([window(0, 80)])["excluded"], 0)

    def test_exact_area(self):
        for rate, k, t in product(
            (-200000000, -19001590, 0, 1, 25000000, 200000000),
            (1, 400, 800, 1600),
            (0, 1, 999999, 10**11, 250000000000, 10**12, 10**14),
        ):
            self.assertEqual(F(s.area(rate, k, t), s.scale(k)), integral(rate, k, t))

    def test_width(self):
        for part in pieces(series(), 25, "simultaneous", 0):
            f = s.width_function(part, 25, 800)
            start = f(0)
            finish = f(part.stop - part.start - 1)
            self.assertLessEqual(start, finish)
            env = part.recent
            self.assertLessEqual(start, F(env.hi - env.lo, env.scale))
            for m in (100, 250, 500):
                cap = 2 * m * 10**6
                n = s.prefix(f, cap, part.stop - part.start)
                if n:
                    self.assertLess(f(n - 1), cap)
                if n < part.stop - part.start:
                    self.assertGreaterEqual(f(n), cap)

    def test_slope_and_bounds_against_reference(self):
        for part in pieces(series(), 0, "simultaneous", 0):
            a, b, low, high = s.arrival(part.active, 0, 800)
            self.assertLessEqual(low, 0)
            self.assertGreaterEqual(high, 0)
            x = part.active[-1]
            self.assertTrue(x.lo * s.TICK <= a <= b <= x.hi * s.TICK)
            for i in (0, part.stop - part.start - 1):
                q = (part.start + i) * s.TICK
                left = (x.tsf * s.US + q - b) - integral(-low, 800, q - b)
                right = ((x.tsf + 1) * s.US + q - a) + integral(high, 800, q - a)
                m = part.recent
                u = F(m.hi + i * (s.TICK * m.scale + m.growth), m.scale)
                lwr = F(m.lo + i * (s.TICK * m.scale - m.growth), m.scale)
                self.assertEqual(
                    s.width_function(part, 0, 800)(i), min(right, u) - max(left, lwr)
                )

    def test_interpolation(self):
        self.assertEqual(s.midpoint_us(800, 1), F(75))
        self.assertEqual(s.midpoint_us(400, 1), F(50))
        self.assertEqual(s.midpoint_us(0, 1), 0)
        self.assertGreater(s.midpoint_us(800, 1) + F(51, 2), 100)
        self.assertLess(s.midpoint_us(784, 1) + F(51, 2), 100)
        self.assertGreater(s.midpoint_us(785, 1) + F(51, 2), 100)

    def test_deadline(self):
        for j, p, k in product((25, 0), (0, 5, 25), (800, 1600)):
            v = s.event(100, p, j, k, 200, 23)
            self.assertEqual(v["last_age_ticks"], int((100 - p - j - 0.5) * 50000) - 1)
            self.assertEqual(v["spacing_ticks"], v["last_age_ticks"] - 230000)
            self.assertEqual(v["one_miss_ticks"], v["spacing_ticks"] // 2)
        self.assertEqual(s.event(100, 0, 25, 800, 200, 23)["extra_1s"], 2)
        self.assertEqual(s.event(100, 25, 25, 800, 200, 23)["extra_1s"], 4)

    def test_rate_prior(self):
        v = s.event(100, 0, 0, 800, 0, 0)
        self.assertGreater(
            v["last_age_ticks"], s.event(100, 0, 0, 800, 200, 0)["last_age_ticks"]
        )
        self.assertEqual(v["last_age_ticks"], 6224999)

    def test_witness(self):
        v = series()
        stats = s.witness(v, 25, 800)
        self.assertEqual(stats["eligible"], sum(x.stop - x.q for x in v))
        self.assertTrue(0 < stats["excluded"]["100"] <= stats["eligible"])
        self.assertLessEqual(stats["excluded"]["250"], stats["excluded"]["100"])
        self.assertEqual(stats["excluded"]["500"], 0)
        x = stats["epochs"][0]
        self.assertEqual(x["shift_ps"], 10 * 10**6 - 1)

    def test_inconsistent_rate(self):
        for args in [(1, 0, 0), (200000001, 1, 1), (0, True, 1), (0, 800, -1)]:
            with self.assertRaises(ValueError):
                s.area(*args)
        with self.assertRaises(ValueError):
            s.event(100, -1, 25, 800, 100, 1)

    def test_tick_equality(self):
        self.assertEqual(s.prefix(lambda t: F(t, 10), 5, 100), 50)
        self.assertEqual(s.prefix(lambda t: F(5), 5, 100), 0)
        self.assertEqual(s.prefix(lambda t: F(4), 5, 100), 100)
