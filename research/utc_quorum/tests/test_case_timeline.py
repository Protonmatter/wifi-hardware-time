from dataclasses import replace
import unittest

from clock_observer import case_timeline as ct
from tests.test_placement_states import observations


class TimelineTests(unittest.TestCase):
    def test_matching(self):
        rows = observations()
        a = ct.panel(rows, [41, 80], 200)
        b = ct.panel(rows, [41, 80], 200)
        self.assertEqual(a, b)
        self.assertEqual(len(a["panel"]), 20)
        self.assertEqual(len({r["ordinal"] for r in a["panel"]}), 20)
        self.assertEqual(a["five_word"], 121)
        self.assertEqual(a["ranked"], 93)
        self.assertEqual(sum(r["case"] for r in a["panel"]), 2)
        self.assertFalse(
            any(
                abs(k - r["ordinal"]) <= 2
                for k in (41, 80)
                for r in a["panel"]
                if not r["case"]
            )
        )

    def test_no_counter_or_future_in_score(self):
        x = observations()
        a = ct.score(x, 80)
        p = x[80].w.p
        x[80] = replace(x[80], w=replace(x[80].w, p=replace(p, soc=4, tsf=10)))
        x[81] = replace(x[81], io=x[81].w.q)
        self.assertEqual(ct.score(x, 80), a)
        self.assertEqual(ct.score(x[:81], 80), a)
        x[80] = replace(x[80], io=x[80].io + 1000)
        self.assertEqual(ct.score(x, 80), 100)

    def test_missing_epoch_and_short_pool(self):
        data = observations(36)
        with self.assertRaises(ValueError):
            ct.panel(data, [32], 36)
        data[-1] = replace(data[-1], w=replace(data[-1].w, epoch=2))
        self.assertIsNone(ct.score(data, len(data) - 1))
        self.assertIsNone(ct.score(data, 29))

    def test_tie_order(self):
        a = ct.panel(observations(), [41, 80], 200)
        x = ct.rank([a])
        self.assertEqual(len(x["top"]), 4)
        self.assertEqual(x["pool"], 20)
        self.assertEqual(x["hits"], sum(y["case"] for y in x["top"]))

    def test_retrospective_clock_fence(self):
        v = ct.around([(100, 101), (201, 400)], 200, 250, (0, 10**9))
        self.assertEqual(v["closest_ticks"], 1)
        self.assertEqual(v["known_by_q"], 1)
        self.assertTrue(v["censored"])
        self.assertIsNone(ct.around([], 200, 250, (0, 10**9))["closest_ticks"])
        with self.assertRaises(ValueError):
            ct.around([(15, 12)], 10, 20, (0, 100))
