"""Negative evidence and CLI controls for the B14.7 offline study."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import (
    capture_records as cr,
    station_delivery as d,
    station_handoff as h,
)
from verification import handoff_study as study, native_handoff as native


class Archive(unittest.TestCase):
    def test_last_companion_after_mark(self):
        x = d.Delivery(100, 200, 300, 310, 400, 500, 150, 156, 333, 650, (), True, 0)
        group = cr.Group(150, 333, 151, 156, 650, 0, 12345, 222, 0)
        trial = study.archived(1, x, group, 450)
        self.assertEqual(
            [e.kind for e in trial],
            [h.BEGIN, h.TERMINAL, h.REPORT, h.SOC, h.MARK, h.DELAY, h.GATE, h.READ],
        )
        self.assertEqual(trial[-2].at, 650)
        self.assertEqual(h.decide(trial, archive=True), h.Result("unqualified", False))
        self.assertNotEqual(h.decide(trial).reason, "control")
        for stamp in (300, 700):
            with self.assertRaises(ValueError):
                study.archived(1, x, group, stamp)

    def test_controller_after_triplet(self):
        x = d.Delivery(100, 200, 700, 710, 800, 850, 150, 156, 333, 650, (), False, 0)
        group = cr.Group(150, 333, 151, 156, 650, 0, 12345, 222, 0)
        scalar = study.archived(2, x, group, 440)
        self.assertEqual(scalar[4].kind, h.TERMINAL)
        self.assertEqual(h.decide(scalar, archive=True), h.Result("late", False))

    def test_mismatched_read(self):
        x = d.Delivery(100, 200, 300, 310, 400, 500, 150, 156, 333, 650, (), True, 0)
        group = cr.Group(151, 333, 152, 156, 650, 0, 12345, 222, 0)
        with self.assertRaises(ValueError):
            study.archived(1, x, group, 500)

    def test_no_duplicate_session(self):
        with self.assertRaises(ValueError):
            study.historical(Path("."), [Path(".")] * 5, None)

    def test_known_percentiles(self):
        data = native.summary([[0, i, 2 * i] for i in range(1, 1001)])["returned"]
        self.assertEqual(
            [data[k] for k in ("p50", "p95", "p99", "p999", "maximum")],
            [1000, 1900, 1980, 1998, 2000],
        )
        threshold = native.summary([[0, 100000, 2000000], [1, 100001, 2000001]])
        self.assertEqual(threshold["handled"]["over_100us"], 1)
        self.assertEqual(threshold["returned"]["over_2ms"], 1)


class Interface(unittest.TestCase):
    def test_pacing_is_opt_in_with_benchmark_only(self):
        with self.assertRaises(ValueError):
            study.report(None, None, paced=True)

    def test_paced_durations_and_accounting(self):
        good = [[10, 20, 30, 100, 130]] * 300
        answer = native.pace_summary(good)
        self.assertEqual(answer["timings"]["returned"]["maximum"], 30)
        self.assertEqual(answer["timings"]["target_to_return"]["maximum"], 130)
        for error in (
            [10, 20, 30, -1, 29],
            [10, 20, 30, 0, 35],
            [10, 20, 30, 0],
            [30, 20, 20, 0, 20],
        ):
            with self.assertRaises(ArithmeticError):
                native.pace_summary([error] * 300)
        with self.assertRaises(ArithmeticError):
            native.pace_summary(good[1:])

    def run_case(self, target, *args):
        with patch.object(sys, "argv", ["handoff", *args, "--output", str(target)]):
            return study.main()

    def test_reports_are_exclusive_and_unqualified(self):
        with tempfile.TemporaryDirectory() as test:
            file = Path(test) / "control.json"
            self.assertEqual(self.run_case(file, "--simulate"), 0)
            blob = file.read_bytes()
            d = json.loads(blob)
            self.assertIsNone(d["utc_error_ns"])
            self.assertIsNone(d["performance"])
            self.assertIsNone(d["historical"])
            for key in (
                "publishable",
                "acquisition_authorized",
                "hardware_qualified",
                "utc_qualified",
                "qualified",
                "change_policy",
            ):
                self.assertIs(d[key], False)
            with self.assertLogs(level="ERROR"):
                self.assertEqual(self.run_case(file, "--simulate"), 2)
            self.assertEqual(blob, file.read_bytes())

    def test_mode_boundaries(self):
        with tempfile.TemporaryDirectory() as test:
            f = Path(test) / "test"
            with self.assertLogs(level="ERROR"):
                self.assertEqual(self.run_case(f, "--wht", "."), 2)
                self.assertEqual(
                    self.run_case(f, "--benchmark", "--station", *["."] * 5), 2
                )
            self.assertFalse(f.exists())

    def test_explicit_native_mode_does_not_fall_back(self):
        with (
            tempfile.TemporaryDirectory() as test,
            patch.object(native, "compiler", return_value=None),
            self.assertLogs(level="ERROR"),
        ):
            target = Path(test) / "native"
            self.assertEqual(self.run_case(target, "--native", "--simulate"), 2)
            self.assertFalse(target.exists())

    def test_disagreement_has_distinct_exit(self):
        with (
            patch.object(study, "report", side_effect=ArithmeticError()),
            patch.object(study, "write_once") as writer,
            self.assertLogs(level="ERROR"),
        ):
            self.assertEqual(self.run_case("unused", "--simulate"), 1)
            writer.assert_not_called()
