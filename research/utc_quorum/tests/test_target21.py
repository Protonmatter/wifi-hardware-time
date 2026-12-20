"""B14.21B. Inverting fixed-delay pass sets."""

import unittest
from verification import target21 as t
from clock_observer import delays21 as sweep


class Inverse(unittest.TestCase):
    def test_common(self):
        self.assertEqual(
            t.common([(0, 2), (5, 10)], [(2, 3), (4, 7), (8, 12)]), [(5, 7), (8, 10)]
        )
        self.assertFalse(t.common([], [(0, 5)]))
        for x in ([(0, 6), (4, 9)], [(1, 1)], [(True, 2)]):
            with self.assertRaises(ValueError):
                t.common(x, [])

    def test_radius_search(self):
        for r in range(1, 501):
            self.assertEqual(t.first(lambda x: x >= r), r)
        with self.assertRaises(ValueError):
            t.first(lambda x: False)

    def test_generated(self):
        for m in t.controls().values():
            self.assertEqual(m["minimum"]["radius"], 27)
            self.assertEqual(
                m["minimum"]["schedules"]["left"]["selected"]["credited"], 19998
            )

    def test_threshold_and_exhaustive_lags(self):
        a = sweep.analyze(200, [(0, 200, 0, 199)])
        self.assertEqual(a["passing"], [(0, 2)])
        for n in (200, 201, 400, 500):
            for x in range(5):
                y = n - x
                z = sweep.fixed(n, [(0, n, 0, y)])
                passed = [k for k in range(n) if 200 * min(y, n - k) >= 199 * n]
                self.assertEqual(
                    [i for a, b in z["passing"] for i in range(a, b)], passed
                )
