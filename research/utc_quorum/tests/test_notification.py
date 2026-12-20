"""Exact scheduling, paired calculations and corruption controls."""

import unittest
from collections import Counter
from copy import deepcopy

from clock_observer import notification as n


def fixture():
    records = []
    for p, r, j, k, i in n.design(True):
        step = 1_000_000 if p else 0
        basis = i * 1_000_000 + (600000 if p and i else 0)
        start = (i + 1) * step + 400 if p else basis + 400
        early, late = (-1, -1) if not k else (100, 200)
        end = (50000, 100000, 90000, 20000)[k]
        records.append(
            [p, r, j, k, i, (r + i) % 2, basis, start, early, late, 800, 5000, end]
        )
    return records


class Notification(unittest.TestCase):
    def test_balanced_positions_and_carryover(self):
        order = [n.order(i) for i in range(12)]
        self.assertTrue(all(sorted(v) == [0, 1, 2, 3] for v in order))
        self.assertEqual(
            Counter((i, j) for v in order for i, j in zip(v, v[1:])),
            Counter({(i, j): 3 for i in range(4) for j in range(4) if i != j}),
        )
        self.assertTrue(
            all(Counter(v) == Counter({i: 3 for i in range(4)}) for v in zip(*order))
        )
        self.assertEqual(len(list(n.design(False))), 48 * (410 + 27))

    def test_quiet_and_active_separate(self):
        y = n.analyze(fixture(), smoke=True)
        self.assertEqual(y["preference"], "event")
        a = y["quiet"]["condition"]
        self.assertEqual((a["measured"], a["warmups"], a["missed_slots"]), (24, 12, 0))
        self.assertEqual(a["metrics"]["return"]["above_100us"], 0)
        self.assertEqual(a["metrics"]["target_return"]["above_100us"], 24)
        self.assertEqual(a["metrics"]["signal_low"]["median"], 600)
        self.assertEqual(a["metrics"]["signal_high"]["median"], 700)
        self.assertNotIn("signal_low", y["quiet"]["stream"]["metrics"])
        self.assertNotIn("producer", y["active"]["stream"]["metrics"])
        self.assertEqual(y["comparison"]["event_wins"], 12)
        self.assertEqual(y["comparison"]["p95_delta_ns"], [-10000] * 12)

    def test_thresholds_and_round_decision(self):
        self.assertEqual(n.stats([100000, 100001, 2000000, 2000001])["above_2ms"], 1)
        self.assertEqual(n.stats([100000, 100001, 2000000, 2000001])["above_100us"], 3)
        self.assertEqual(n.stats(list(range(1, 1001)))["p999"], 999)
        rows = fixture()
        for r in rows:
            if r[3] == 2:
                r[-1] = 90001
        self.assertIsNone(n.analyze(rows, smoke=True)["preference"])
        rows = fixture()
        for r in rows:
            if r[3] == 2 and r[1] < 4:
                r[-1] = 100000
        self.assertIsNone(n.analyze(rows, smoke=True)["preference"])

    def test_overrun_never_disappears(self):
        rows = fixture()
        a, b, c = [z for z in rows if z[:4] == [1, 0, 1, 1]]
        a[-1] = 1450000
        for x in (b, c):
            x[6] += 1000000
            x[7] += 1000000
        measurement = n.analyze(rows, smoke=True)["quiet"]["condition"]
        self.assertEqual(measurement["missed_slots"], 1)
        self.assertFalse(measurement["candidate"])

    def test_no_credit_for_warmup(self):
        rows = fixture()
        for r in rows:
            if r[4] == 0:
                r[12] = 500000
        self.assertEqual(
            n.analyze(rows, smoke=True)["quiet"]["condition"]["metrics"]["return"][
                "maximum"
            ],
            100000,
        )

    def test_bad_shape_type_order_and_early_start(self):
        rows = fixture()
        for pos, v in [
            (0, True),
            (1, 10),
            (2, 3),
            (3, 2),
            (4, 1),
            (5, 1),
            (6, 401),
            (7, -1),
            (8, 0),
            (9, 0),
            (10, 5001),
            (11, 10),
            (12, False),
        ]:
            bad = deepcopy(rows)
            bad[0][pos] = v
            with self.subTest(column=pos), self.assertRaises(ValueError):
                n.analyze(bad, smoke=True)
        for bad in (rows[:-1], rows + [rows[0]], [rows[1], rows[0]] + rows[2:]):
            with self.assertRaises(ValueError):
                n.analyze(bad, smoke=True)
        a = next(row for row in rows if row[0])
        a[7] = 999999
        with self.assertRaises(ValueError):
            n.analyze(rows, smoke=True)

    def test_deadline_ordering_and_bracket_reversal(self):
        rows = fixture()
        for i, v in ((6, -1), (7, 0), (8, 201), (9, 810), (11, 20), (12, 2**63)):
            bad = deepcopy(rows)
            row = next(z for z in bad if z[0] and z[3] == 1)
            row[i] = v
            with self.assertRaises(ValueError):
                n.analyze(bad, smoke=True)

    def test_empty_distributions(self):
        for values in ([], [True], [1.5], [-1]):
            with self.assertRaises(ValueError):
                n.stats(values)
