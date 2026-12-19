"""Identical local observations with distinct feasible external epochs."""

from dataclasses import replace
import unittest
from verification.event_network import virtual, scenarios
from verification.wall_identifiability import scenarios as alternatives


class Ambiguity(unittest.TestCase):
    def test_two_directions_and_negative_control(self):
        fast = virtual(scenarios()[0])[:8]
        slow = virtual(scenarios()[2])[:8]
        self.assertEqual(
            [x["feasible"] for x in alternatives(fast)["scenarios"]],
            [False, True, False],
        )
        self.assertEqual(
            [x["feasible"] for x in alternatives(slow)["scenarios"]], [True, True, True]
        )
        self.assertEqual(alternatives(slow), alternatives(slow[::-1]))
        self.assertIsNone(alternatives(slow)["utc_error_ns"])
        self.assertFalse(alternatives(slow)["controller_identified"])

    def test_inconsistent_slope_and_missing_fields(self):
        rows = virtual(scenarios()[0])[:8]
        for change in (
            dict(t1_ns=rows[0].t1_ns - 10**9),
            dict(ok=False),
            dict(wq4_ns=-1),
            dict(wq1_ns=True),
        ):
            with self.assertRaises(ValueError):
                alternatives([replace(rows[0], **change)] + rows[1:])
        with self.assertRaises(ValueError):
            alternatives(rows[:1])
