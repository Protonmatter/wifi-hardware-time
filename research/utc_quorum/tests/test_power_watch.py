"""Passive status controls. No hardware or clock API calls."""

from dataclasses import replace
import unittest

from clock_observer.power import Reading, coverage, epochs, summary, PowerState, rate_mw
from clock_observer.model import NS


def power(i: int, start: int = NS) -> Reading:
    t = start + i * NS // 4
    return Reading(
        i, t, t + 100, 0, 1, 1, 80, 0, t + 150, t + 300, 0, 1, 1, 0, 0, 52500, 42000, 0
    )


class PowerTests(unittest.TestCase):
    def test_failed_calls_are_unknown_not_zeros(self):
        row = power(1)
        with self.assertRaises(ValueError):
            replace(row, error=5).validate()
        line = replace(row, error=5, line=None, flags=None, percent=None, saver=None)
        battery = replace(
            row,
            ntstatus=5,
            online=None,
            present=None,
            charging=None,
            discharging=None,
            remaining=None,
            capacity=None,
            rate=None,
        )
        for value in (line, battery):
            value.validate()
            self.assertIsNone(value.state())
        self.assertEqual(summary([battery])["rate_samples"], 0)
        self.assertEqual(summary([line])["reported_battery"], 0)

    def test_false_status_does_not_claim_a_cable_event(self):
        x = [power(i) for i in range(5)]
        x[2] = replace(x[2], line=0)
        v = summary(x)
        self.assertEqual(v["disagreements"], 1)
        self.assertEqual(v["invalid"], 1)
        self.assertEqual(v["line_changes"], 0)
        self.assertEqual(v["epochs"], 2)
        with self.assertRaises(ValueError):
            epochs([x[0], x[0]])
        with self.assertRaises(ValueError):
            replace(x[0], rate=True).validate()

    def test_passive_call_width_and_gap_cutoffs(self):
        a = power(0)
        b = power(1, NS + NS // 4)
        self.assertEqual(epochs([a, b]), [1, 1])
        self.assertEqual(epochs([a, replace(b, battery_end=b.battery_end + 1)]), [1, 2])
        self.assertFalse(coverage([a, b], [1, 1], a.begin, b.begin))

    def test_signed_bits_and_status_layout(self):
        import ctypes as ct

        self.assertEqual(ct.sizeof(PowerState), 32)
        self.assertEqual(PowerState.rate.offset, 16)
        self.assertEqual(rate_mw(4294967295), -1)
        self.assertEqual(rate_mw(8000), 8000)
        self.assertIsNone(rate_mw(1 << 31))
        self.assertIsNone(rate_mw(None))
        with self.assertRaises(ValueError):
            rate_mw(True)

    def test_natural_changes_retained_and_split(self):
        samples = [power(i) for i in range(9)]
        samples[4] = replace(
            samples[4], line=0, online=0, discharging=1, rate=2**32 - 2000
        )
        self.assertEqual(epochs(samples), [1, 1, 1, 1, 2, 3, 3, 3, 3])
        self.assertFalse(coverage(samples, epochs(samples), NS + 400, NS * 2 + 1000))
        self.assertEqual(summary(samples)["changes"], 2)
        self.assertTrue(coverage(samples, epochs(samples), NS + 400, NS + 749999999))

    def test_stale_unknown_disagreement_and_change_of_flags(self):
        for changes in (
            dict(line=255),
            dict(flags=255),
            dict(online=0),
            dict(charging=1, flags=9),
            dict(saver=1),
            dict(discharging=1),
            dict(battery_end=power(4).battery_begin + 25_000_001),
        ):
            samples = [power(i) for i in range(9)]
            samples[4] = replace(samples[4], **changes)
            self.assertFalse(
                coverage(samples, epochs(samples), NS + 400, NS * 2 + 1000)
            )
        rows = [power(0), power(1), power(3)]
        self.assertEqual(epochs(rows), [1, 1, 2])
        self.assertFalse(coverage(rows, epochs(rows), NS + 500, NS + 400000000))

    def test_exact_brackets_and_capacity_changes(self):
        p = power(2)
        self.assertIsNotNone(
            replace(p, battery_end=p.battery_begin + 25_000_000).state()
        )
        self.assertIsNone(replace(p, battery_end=p.battery_begin + 25_000_001).state())
        rows = [
            power(0),
            replace(power(1), remaining=41000, percent=79, rate=14),
            power(2),
        ]
        self.assertEqual(epochs(rows), [1, 1, 1])
        self.assertTrue(coverage(rows, epochs(rows), NS + 300, NS + NS // 2))
        self.assertFalse(coverage(rows, epochs(rows), NS + 299, NS + NS // 2))
        self.assertFalse(coverage(rows, epochs(rows), NS + 300, NS + NS // 2 + 1))
