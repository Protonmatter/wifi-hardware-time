"""Small-grid oracle for current opportunity and before-receipt challenges."""

from dataclasses import replace
import unittest
from clock_observer import station_holdover as h
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Window


def series(count=7):
    return [
        Window(
            i * h.HZ + 5000,
            (i + 1) * h.HZ,
            Point(i * h.HZ, i * h.HZ + 2500, 1000 + i * 1000000, 1000 + i * 999962),
            1,
        )
        for i in range(count)
    ]


class HoldoverTests(unittest.TestCase):
    def test_exact_tick(self):
        for age in [0, 100, 250, 1000]:
            data = [h.Use(1, 0, 3001, age)]
            for r in (0, 17, 200):
                for cost in (0, 1, 14999999999, 20000000000, 500000000000):
                    jump = 99 * h.UNIT + h.UNIT // 2 - cost
                    hits = sum(
                        (age * 10**6 + jump + t * r * 100000) < 99500000000000
                        for t in range(1, 3001)
                    )
                    self.assertEqual(
                        h.cover(data, 0, 3045, r, jump)["100"]["ticks"], hits
                    )

    def test_loss_and_next_tick(self):
        x = h.Use(10, 0, 20000000, 0)
        v = h.cover([x], 0, 20000001, 200, 25 * h.UNIT)["100"]
        self.assertEqual(v["ticks"], 3725000 - 10)
        self.assertEqual(v["gap"], 20000001 - 3725000)
        self.assertEqual(v["refused"] + v["ticks"], 20000001)

    def test_age_threshold(self):
        with self.assertRaises(ValueError):
            h.last_rate([h.Use(0, 0, 50, 0)] * 2, 0, 100, 0, 100)
        values = [h.Use(1, 0, 10001, 0)]
        self.assertIsNone(h.last_rate([], 0, 10001, 0, 100))
        data = [h.Use(1, 0, h.HZ, 0)]
        r = h.last_rate(data, 0, h.HZ, 25, 100)
        self.assertEqual(r, 74)
        self.assertEqual(h.cover(values, 0, 10001, 0, 100 * h.UNIT)["100"]["ticks"], 0)

    def test_stale(self):
        data = series()
        data[0] = replace(data[0], stop=data[0].q + 100)
        self.assertEqual(len(h.uses(data, "tie")), 3)
        self.assertEqual(len(h.uses(data, "ideal")), 7)
        self.assertEqual(h.uses(data, "host")[0].p, 125000000)

    def test_in_gap(self):
        self.assertEqual(h.separation(10**12, 10**6), 200 * h.UNIT)
        self.assertEqual(h.separation(10**12, 1000200), 0)
        with self.assertRaises(ValueError):
            h.separation(10**12, 1000201)
        v = h.ambiguity(series())
        self.assertEqual(v["all"]["gaps"], 6)
        self.assertEqual(v["all"]["pulse"], 6)
        self.assertEqual(v["short"]["gaps"], 6)

    def test_prefix_challenge(self):
        data = series(10)

        def step(i):
            return replace(data[i], p=replace(data[i].p, tsf=data[i].p.tsf + 500))

        m = h.challenge(data, 5 * h.HZ, 0, "simultaneous")
        self.assertIsNone(m["first_rejected"])
        data[7] = step(7)
        bad = h.challenge(data, 5 * h.HZ, 0, "simultaneous")
        self.assertEqual(bad["first_rejected"], 8)
        self.assertEqual(bad["training_us"], m["training_us"])
        self.assertEqual(bad["conditional"]["disjoint"], 1)
        self.assertEqual(bad["withheld"], 2)
        data[9] = step(9)
        self.assertEqual(h.challenge(data, 5 * h.HZ, 0, "simultaneous"), bad)

    def test_reset(self):
        a = series(10)
        b = a[:6] + [replace(row, epoch=2) for row in a[6:]]
        r = h.challenge(b, 5 * h.HZ, 75, "either3")
        self.assertEqual(r["warmup"], 1)
        self.assertEqual(sum(r["host"].values()), 4)
        with self.assertRaises(ValueError):
            h.challenge(a, 0, 100, "host")

    def test_invalid_use(self):
        for args in (
            (-1, 2, 4, 12),
            (10, 11, 15, 0),
            (10, 8, 10, 0),
            (10, 8, 16, True),
        ):
            with self.assertRaises(ValueError):
                h.Use(*args)
        x = h.Use(10, 8, 16, 1000)
        with self.assertRaises(ValueError):
            h.cover([x, x], 0, 50, 3, 0)

    def test_monotone_upper(self):
        data = [h.Use(0, 0, h.HZ, 0)]
        for r in range(1, 201, 7):
            for j in (20, 28):
                a = h.cover(data, 0, h.HZ, r, j * h.UNIT)["100"]["ticks"]
                b = h.cover(data, 0, h.HZ, r + 2, (j + 1) * h.UNIT)["100"]["ticks"]
                self.assertGreaterEqual(a, b)

    def test_cadence(self):
        self.assertEqual(h.cadence(200, 25, 0)["100"]["5"]["slack_ps"], 172500000000)
        self.assertLess(h.cadence(200, 25, 0)["100"]["5"]["miss_ps"], 0)
        self.assertIsNone(h.cadence(0, 25, 0)["500"]["10"]["slack_ps"])
