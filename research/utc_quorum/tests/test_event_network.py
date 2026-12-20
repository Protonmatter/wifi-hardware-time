"""Event and evidence time are different even for a single clock."""

from dataclasses import replace
import unittest
from unittest.mock import patch
from verification import event_network as n
from utc_quorum.estimate import summarize


class Direct(unittest.TestCase):
    def setUp(self):
        with patch("socket.socket", side_effect=AssertionError):
            self.rows = n.virtual(n.scenarios()[-1])[:12]
        self.x = self.rows[-1].q1_ns + 100000

    def test_late_third_reply_and_suffix_identity(self):
        earlier = n.prefix(self.rows, self.x, self.x, 15)
        complete = n.prefix(self.rows, self.x, self.x + 250000000, 15)
        self.assertEqual((len(earlier), len(complete)), (3, 4))
        future = replace(
            self.rows[0],
            q1_ns=self.x + 1,
            q4_ns=self.x + 100,
            ip="192.0.2.200",
            ok=False,
        )
        self.assertEqual(
            set(n.prefix(self.rows + [future], self.x, self.x, 15)), set(earlier)
        )
        self.assertNotIn(
            future.server,
            n.prefix(self.rows + [future], self.x, self.x + 250000000, 15),
        )
        self.assertEqual(n.prefix(self.rows, self.x, self.x + 250000000, 1), {})

    def test_representatives_switch_with_age(self):
        a = summarize(self.rows[0].server, [self.rows[0]], min_good=1)
        b = replace(
            a,
            server="alt." + a.server,
            q_lower_ns=self.x,
            q_upper_ns=self.x,
            lower_ns=a.lower_ns - 50000,
            upper_ns=a.upper_ns + 50000,
        )
        source = {a.server: [a], b.server: [b]}
        self.assertEqual(
            n.representatives(source, self.x, 100, "delay")[0].name, b.server
        )
        self.assertEqual(
            n.representatives(source, self.x, 1, "delay")[0].name, a.server
        )
        with self.assertRaises(ValueError):
            n.direct(replace(a, lower_ns=None), self.x, 100)
        target = a.q_lower_ns + 1
        self.assertEqual(n.direct(a, target, 1).lo, a.lower_ns - 1)
        self.assertEqual(n.direct(a, target, 100).lo, a.lower_ns - 1)

    def test_split_and_touching(self):
        reps = [
            n.Interval(f"{j}.example", a, b, 30)
            for j, (a, b) in enumerate([(0, 12), (0, 2), (9, 12)])
        ]
        result = n.vote(reps)
        self.assertEqual(result["pieces"], [(0, 2), (9, 12)])
        self.assertEqual(result["radius_ns"], 30)
        self.assertEqual(result["agreeing"], 2)
        self.assertEqual(
            n.vote([reps[0], reps[1], replace(reps[2], lo=2)])["agreeing"], 3
        )
        with self.assertRaises(ValueError):
            n.vote(reps + reps[:1])

    def test_selection_and_acquisition(self):
        x = self.x + 10000000
        table = n.grid(self.rows, [(x, True)] * 6 + [(x, False)], 15, 0, True)
        delay, width = table[:2]
        self.assertGreater(delay["radius_ns"]["maximum"], width["radius_ns"]["maximum"])
        self.assertEqual(
            (delay["judged"], delay["agreed"], delay["invalid_or_unknown"]), (2, 1, 1)
        )
        self.assertEqual(len(delay["private_events"]), 7)

    def test_reference_budget(self):
        terms = dict(
            source=50000,
            transfer=20000,
            bias=-10000,
            calibration=10000,
            association=5000,
            holdover=5000,
        )
        ids = [("event", "boot", "epoch")] * 6
        self.assertEqual(
            n.reference(terms, ids, True),
            dict(fits=True, total_ns=100000, qualified=False),
        )
        self.assertFalse(n.reference(dict(terms, bias=-10001), ids, True)["fits"])
        self.assertFalse(
            n.reference(dict(terms, source=50001, bias=0), ids, True)["fits"]
        )
        self.assertFalse(n.reference(None, ids, True)["fits"])
        self.assertFalse(n.reference(terms, ids, False)["fits"])
        self.assertFalse(
            n.reference(terms, ids[:5] + [("other", "boot", "epoch")], True)["fits"]
        )
