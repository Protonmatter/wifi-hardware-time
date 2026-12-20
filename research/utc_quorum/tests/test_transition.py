"""Conditional single-switch timing, tested with known continuous clocks."""

import unittest
from verification.transition import relative_window


def sample_line(old, new):
    cut = 360_000_000
    offset = 1_800_000_000 * 10**9
    data = []
    for i in range(11):
        t = i * 100_000_000
        wall = offset + (min(cut, t) * old + max(0, t - cut) * new) // 1_000_000
        data.append(
            dict(
                reads=[[t - 20, t + 20, wall]],
                available=t + 1_000,
                nominal=old if t < cut else new,
                adjusted=1_000_000,
            )
        )
    return data


class Transition(unittest.TestCase):
    def test_known_switch_in_either_direction(self):
        for old, new in ((1_000_020, 999_950), (999_950, 1_000_020)):
            data = sample_line(old, new)
            result = relative_window(data, 0)
            self.assertEqual(result["status"], "feasible_single_switch")
            lo, hi = result["lead_before_first_new_availability_ns"]
            self.assertLess(lo, 40_001_000)
            self.assertGreater(hi, 40_001_000)
            relaxed = relative_window(data, 100)["lead_before_first_new_availability_ns"]
            self.assertLess(relaxed[0], lo)
            self.assertGreater(relaxed[1], hi)

    def test_unresolved_slope_and_group_assignment(self):
        rows = sample_line(1_000_000, 1_000_000)
        self.assertEqual(relative_window(rows, 0)["status"], "not_one_sampled_change")
        rows = sample_line(1_000_020, 999_950)
        rows[7]["nominal"] = rows[0]["nominal"]
        self.assertEqual(relative_window(rows, 0)["status"], "not_one_sampled_change")
        rows = sample_line(1_000_020, 999_950)
        rows[3]["available"] = 380_000_000
        self.assertEqual(relative_window(rows, 0)["status"], "group_assignment_unresolved")

    def test_reject_inconsistent_extra_read_or_invalid_tolerance(self):
        rows = sample_line(1_000_020, 999_950)
        rows[1]["reads"].append([100_000_030, 100_000_070, rows[1]["reads"][0][2] + 2_000])
        self.assertEqual(relative_window(rows, 0)["status"], "empty_intercept")
        for bad in (-1, True, 0.125):
            with self.assertRaises(ValueError):
                relative_window(rows, bad)
