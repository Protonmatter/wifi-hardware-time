"""Integer-event counts and masked-word checks independent of the recordings."""

from fractions import Fraction as F
import random
import unittest

from clock_observer import lag_events as le
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Window


def tag(s, t):
    return Point(s * 10, s * 10 + 100, t, s)


def oracle(n, dt, u):
    a = F(9998, 10000) * F(1000037, 10**6)
    b = F(10002, 10000) * F(1000039, 10**6)
    return max(a * (u - 1) - 25, dt - 25 - b * (n - u + 1)), min(
        26 + b * (u + 1), dt + 26 - a * (n - u - 1)
    )


class EventTests(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(le.last_count(100), 365657)
        self.assertEqual(le.single_width(365657), 199999747986800)
        self.assertEqual(le.single_width(365658), 200000150002000)
        for gap, expected in [
            (731314, 731313),
            (731315, 731314),
            (731316, 731314),
            (999962, 731314),
        ]:
            self.assertEqual(le.count(gap, gap, 100)[0], expected)

    def test_intersection_can_help(self):
        self.assertEqual(le.count(731316, 731316, 100), (731314, 731315))
        self.assertEqual(le.count(1000000, 1000038, 100), (731314, 731314))
        self.assertEqual(le.count(1000000, 1000235, 100), (731314, 999999))
        self.assertEqual(le.count(1000000, 999825, 100), (731314, 999999))

    def test_enumeration(self):
        gen = random.Random(441920)
        for _ in range(35):
            n = gen.randint(4, 140)
            dt = n + gen.randint(-3, 3)
            for target in (26, 27, 30, 100):
                near = joint = 0
                for u in range(1, n):
                    lo, hi = oracle(n, dt, u)
                    z = le.bracket(n, dt, u)
                    self.assertEqual((lo, hi), (F(z[0], le.UNIT), F(z[1], le.UNIT)))
                    near += (
                        F(265000380002, 10**10) + F(2010076, 10**10) * min(u, n - u)
                        < target
                    )
                    joint += hi - lo < 2 * target
                self.assertEqual(le.count(n, dt, target), (near, joint))

    def test_long_random(self):
        r = random.Random(771)
        for _ in range(800):
            n = r.randint(800000, 2500000)
            dt = n + r.randint(-100, 160)
            for u in (1, n - 1, 365657, n - 365658, n // 2):
                lo, hi = oracle(n, dt, u)
                self.assertEqual(
                    tuple(v * le.UNIT for v in (lo, hi)), le.bracket(n, dt, u)
                )

    def test_reject_bad_gap_and_endpoints(self):
        for n, dt, u in [
            (1, 1, 0),
            (3, 110, 1),
            (5, 5, 0),
            (5, 5, 5),
            (5, 5, True),
            (8, -1, 2),
            (8, 1.0, 1),
        ]:
            with self.assertRaises(ValueError):
                le.bracket(n, dt, u)
        with self.assertRaises(ValueError):
            le.count(10**6, 1000400, 100)

    def test_hidden_word_is_for_scoring_only(self):
        a, b = tag(0, 100), tag(2000000, 2000100)
        x = le.predict(a, b, 1000000)
        self.assertEqual(x[0], F(2000201, 2))
        self.assertGreater(x[2] - x[1], 200 * le.UNIT)
        with self.assertRaises(ValueError):
            le.predict(b, a, 1000000)

    def test_no_bridge(self):
        rows = [
            Window(
                i * 10000000 + 1000,
                i * 10000000 + 2000,
                tag(i * 1000000, i * 1000000),
                1 + i // 3,
            )
            for i in range(6)
        ]
        r = le.score(rows)
        self.assertEqual((r["gaps"], r["masks"], r["interior"]), (4, 2, 3999996))
        self.assertEqual(r["mask_max_nano_us"], 0)
        self.assertEqual(r["mask_near100"], 0)
        self.assertEqual(le.score(rows[:1])["mask_max_nano_us"], None)

    def test_translated_counters(self):
        k = 2**64 - 5000000
        a = le.predict(
            Point(0, 1, k, k), Point(10, 11, k + 900000, k + 900000), k + 123456
        )
        b = le.predict(tag(0, 0), tag(900000, 900000), 123456)
        self.assertEqual(a[0] - b[0], k)
        self.assertEqual(a[1] - b[1], k * le.UNIT)

    def test_hidden_event_separation(self):
        for n in range(2, 73):
            for seconds, dt, k in (
                (1, 1000000, 100),
                (1, 1000100, 100),
                (1, 999850, 50),
                (2, 2000000, 250),
            ):
                hit = 0
                r = F(1, 5000)
                for u in range(1, n):
                    t = F(seconds * u, n) * 10**6
                    other = seconds * 10**6 - t
                    hi = min((1 + r) * t, dt - (1 - r) * other)
                    lo = max((1 - r) * t, dt - (1 + r) * other)
                    hit += hi - lo + 50 >= 2 * k
                self.assertEqual(le.excluded(n, seconds * 10**12, dt, k), hit)

    def test_witness_equality_and_reversal(self):
        # Central word. 150 us range from slope plus 50 us phase.
        self.assertEqual(le.excluded(2, 750000000000, 750000, 100), 1)
        self.assertEqual(le.excluded(2, 749999999999, 750000, 100), 0)
        with self.assertRaises(ValueError):
            le.excluded(0, 750000000000, 750000, 100)
        with self.assertRaises(ValueError):
            le.excluded(2, 1000000000000, 500000, 100)

    def test_decimation(self):
        for errors, expected in (
            ([0, 0, 60, 60, 60], F(1)),
            ([0, 0, 0, 60, 120], F(1, 2)),
            ([40, 10, 0, 10, 40], F(1, 4)),
            ([0, 0, 60, 0, 0], F(1)),
        ):
            v = le.pattern(
                [tag(1000000 * i, 1000000 * i + e) for i, e in enumerate(errors)]
            )
            self.assertEqual(v["ratio_ppm"], expected * 1000000)
        self.assertFalse(
            le.pattern(
                [
                    tag(1000000 * i, 1000000 * i + e)
                    for i, e in enumerate([0, 0, 60, 60, 60])
                ]
            )["forced"]
        )
        self.assertTrue(
            le.pattern(
                [
                    tag(1000000 * i, 1000000 * i + e)
                    for i, e in enumerate([0, 0, 100, 100, 100])
                ]
            )["forced"]
        )

    def test_spacing_and_null(self):
        rows = [
            Window(
                i * 10000000 + 1000,
                i * 10000000 + 2000,
                tag(i * 1000000, i * 1000000),
                i // 5 + 1,
            )
            for i in range(10)
        ]
        v = le.decimation(rows)
        self.assertEqual(v["all"]["tested"], 2)
        self.assertEqual(v["short"]["decision"], "inconclusive")
        self.assertEqual(v["short"]["tails"], [])
        extra = le.pattern([tag(i * 2000000, i * 2000000) for i in range(5)])
        self.assertFalse(extra["regular"])
        self.assertIsNone(extra["ratio_ppm"])

    def test_correction_shapes(self):
        a = le.shape_control()
        self.assertEqual(a["endpoints_us"], [0, 0, 60, 60, 60])
        self.assertEqual(a["smooth_peak_ppm"], 120)
        self.assertEqual(a["step_exceeds_j"], True)

    def test_persistent_change_and_pulse(self):
        for signal, cut, pulse in (
            ([0, 0, 90, 90, 90], [2], False),
            ([0, 0, 90, 0, 0], [], True),
        ):
            a = [tag(i * 10**6, i * 10**6 + e) for i, e in enumerate(signal)]
            s = le.explanations(a, 0)
            self.assertFalse(s["single"])
            self.assertEqual(s["cuts"], cut)
            self.assertEqual(s["center"], pulse)
            self.assertTrue(le.explanations(a, 90000)["single"])

    def test_control_windows(self):
        seq = [tag(i * 10**6, i * 10**6) for i in range(5)]
        self.assertTrue(le.explanations(seq, 0)["single"])
        self.assertEqual(le.explanations(seq, 0)["cuts"], [1, 2, 3, 4])
        for v in (seq[:4], seq[::-1]):
            with self.assertRaises(ValueError):
                le.explanations(v, 0)
