"""CLI refusal and aggregate-only reporting checks."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import forensic_study as fs


class StudyTests(unittest.TestCase):
    def test_scope(self):
        demo = fs.run()
        for k in (
            "qualified",
            "acquisition_authorized",
            "publication_authorized",
            "change_policy",
        ):
            self.assertIs(demo[k], False)
        self.assertIsNone(demo["sessions"])
        self.assertTrue(demo["controls"]["runs"]["clean"]["engineering_screen"])
        self.assertFalse(demo["controls"]["runs"]["pulse"]["engineering_screen"])
        self.assertTrue(demo["controls"]["worlds"]["windows"]["submission"]["split"])
        self.assertTrue(demo["controls"]["cycle_rejected"])

    def test_bad_pin(self):
        with patch.object(fs, "PLAN", "0" * 64), self.assertRaises(ValueError):
            fs.run()

    def test_cli(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "demo.json"

            def call(args):
                with patch("sys.argv", ["test", *args, "--output", str(out)]):
                    return fs.main()

            for opts in (
                ["--simulate", "--wht", tmp],
                ["--station", *[tmp] * 5],
                ["--station", *[tmp] * 5, "--wht", tmp],
            ):
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(call(opts), 2)
                self.assertFalse(out.exists())
            with (
                patch.object(fs, "controls", side_effect=ArithmeticError()),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(call(["--simulate"]), 1)
            self.assertEqual(call(["--simulate"]), 0)
            orig = out.read_bytes()
            with self.assertLogs(level="ERROR"):
                self.assertEqual(call(["--simulate"]), 2)
            self.assertEqual(orig, out.read_bytes())
