"""Offline B8 passive controls. No physical transition required."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from verification import passive_clock as passive


class MonitorTests(unittest.TestCase):
    def example(self, off, stop):
        from dataclasses import replace
        from clock_observer.model import Model, NS
        from clock_observer.power import epochs
        from tests.test_power_watch import power
        from tests.test_transitions_series import synthetic

        base = synthetic(6).record
        model = Model()
        rows = []
        status = []
        for r in base.rows:
            z = power(r.slot, NS + 5000)
            if off <= r.slot < stop:
                z = replace(z, line=0, online=0, discharging=1, rate=2**32 - 4500)
                r = replace(r, power="battery")
            rows.append(r)
            status.append(z)
        clock = replace(base, rows=rows, points=[model.push(r) for r in rows])
        return passive.Watch(clock, status, epochs(status), {}, {}, "")

    def test_uniform_neighborhoods_skip_crossing_steps(self):
        from clock_observer.power_events import analyze

        data = analyze(self.example(6, 16))
        self.assertEqual(data["status"]["line_changes"], 2)
        self.assertEqual(data["paired"], 2)
        self.assertEqual(data["all"]["steps"], 22)
        for item in data["events"]:
            self.assertEqual(item["before"]["steps"], 3)
            self.assertEqual(item["after"]["steps"], 3)
            self.assertEqual(item["reason"], "")

    def test_overlapping_or_truncated_event_cannot_score(self):
        from clock_observer.power_events import analyze

        self.assertEqual(analyze(self.example(2, 3))["paired"], 0)
        self.assertEqual(analyze(self.example(8, 13))["paired"], 0)
        stable = analyze(self.example(30, 40))
        self.assertEqual(stable["events"], [])
        self.assertEqual(stable["paired"], 0)
        self.assertEqual(stable["all"]["steps"], 24)

    def test_unknown_sample_splits_integration(self):
        from dataclasses import replace
        from clock_observer.power_events import analyze
        from clock_observer.power import epochs

        s = self.example(30, 40)
        s.samples[11] = replace(s.samples[11], line=255)
        result = analyze(replace(s, labels=epochs(s.samples)))
        self.assertEqual(result["all"]["steps"], 22)
        self.assertEqual(result["paired"], 0)

    def test_duration_and_identity(self):
        for bad in (0, 1801, True):
            with self.assertRaises(ValueError):
                passive.plan(bad, 10_000_000, "b" * 32, 1, False)
        with self.assertRaises(ValueError):
            passive.plan(3, 0, "b" * 32, 1, False)
        with self.assertRaises(ValueError):
            passive.plan(3, 10_000_000, "bad", 1, False)

    def test_witness_must_be_new(self):
        with TemporaryDirectory() as d, patch.object(passive, "Monitor") as reader:
            with self.assertRaises(ValueError):
                passive.record(Path(d) / "out", 2, Path(d))
            reader.assert_not_called()

    def test_wrong_challenge_or_reversed_bracket(self):
        binding = dict(trial_sha256="f" * 64, watch_sha256="e" * 64, begin=100, end=200)
        passive.validate_link(binding, "e" * 64)
        for change in (
            dict(end=99),
            dict(begin=True),
            dict(trial_sha256="bad"),
            dict(watch_sha256="f" * 64),
        ):
            with self.assertRaises(ValueError):
                passive.validate_link(dict(binding, **change), "e" * 64)
