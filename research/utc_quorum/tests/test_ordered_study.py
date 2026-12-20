"""Offline refusal and reproducibility contract."""

from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import ordered_study as st


class StudyTests(unittest.TestCase):
    def test_pinned_controls(self):
        data = st.run()
        self.assertFalse(data["qualified"])
        self.assertIsNone(data["sessions"])
        self.assertFalse(data["publication_authorized"])
        self.assertFalse(data["acquisition_authorized"])
        self.assertIsNone(data["utc_error_ns"])
        self.assertEqual(data["controls"]["varying_apertures"], 4)
        self.assertEqual(data["controls"]["recovered"], 4)
        self.assertFalse(data["actual_tie"])
        self.assertFalse(data["actual_triple"])

    def test_digest_drift(self):
        with patch.object(st, "GENERATED", "0" * 64), self.assertRaises(ValueError):
            st.run()
        with (
            patch.object(st, "HISTORY", "0" * 64),
            patch.object(st.fs, "run", return_value={}),
            self.assertRaises(ValueError),
        ):
            st.historical(Path("."), [Path(str(i)) for i in range(5)])

    def test_errors(self):
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "test.json"

            def call(options):
                with patch("sys.argv", ["test", *options, "--output", str(dest)]):
                    return st.main()

            mode = ["--simulate"]
            for args in (
                mode + ["--wht", temp],
                ["--station", *[temp] * 5],
                ["--station", *[temp] * 5, "--wht", temp],
            ):
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(call(args), 2)
                self.assertFalse(dest.exists())
            with (
                patch.object(st, "run", side_effect=ArithmeticError()),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(call(mode), 1)
            self.assertEqual(call(mode), 0)
            before = dest.read_bytes()
            with self.assertLogs(level="ERROR"):
                self.assertEqual(call(mode), 2)
            self.assertEqual(before, dest.read_bytes())
            self.assertEqual(json.loads(before), st.run())

    def test_missing_folder(self):
        with self.assertRaises(ValueError):
            st.run(Path("."), None)
        with self.assertRaises(ValueError):
            st.historical(Path("."), [])
