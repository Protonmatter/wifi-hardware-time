"""Generated delayed labels. No station or network activity."""

import unittest
from verification.delayed20 import fits, score, study, PERIOD


class Delayed(unittest.TestCase):
    def test_successor_can_qualify_first(self):
        d = score(2500000, left=5500000, right=230000)
        self.assertEqual((d["credited"], d["longest_loss"]), (2269999, 2730001))

    def test_signed_projection(self):
        for p in (0, 1, 10, 24, 25):
            radius = (99 - p - 25) * 50000
            for x in (0, 10 * p, -10 * p, radius - 1, radius, -radius + 1, -radius):
                with self.subTest(p=p, x=x):
                    self.assertEqual(fits(x, p), abs(x) < radius)

    def test_one_tick(self):
        d = study()
        self.assertTrue(d["target"]["target"])
        self.assertFalse(d["target_minus"]["target"])
        self.assertTrue(d["full"]["continuous"])
        self.assertEqual(d["full_minus"]["longest_loss"], 1)
        self.assertEqual(d["tie"]["longest_loss"], 1)
        self.assertEqual(d["wider"]["longest_loss"], 100001)
        self.assertEqual(d["skip_best"]["longest_loss"], 3600001)

    def test_delays(self):
        for extra in (0, 1, 5000, 20000, 45000, 1800001):
            d = score(2030001, right=230000 + extra)
            self.assertEqual(d["credited"], PERIOD - min(extra, 1800000))
        self.assertEqual(score(2030001, right=None)["credited"], 3200000)
        self.assertEqual(score(0, left=PERIOD, right=None)["credited"], 0)
        self.assertEqual(score(0, left=PERIOD, right=None)["longest_loss"], PERIOD)

    def test_limits(self):
        for x in (
            dict(lag=-1),
            dict(lag=True),
            dict(lag=0, placement=26),
            dict(lag=0, left=99),
            dict(lag=0, right=0),
            dict(lag=0, gap=1),
        ):
            with self.assertRaises(ValueError):
                score(**x)
