import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import progression_study as study


class StudyTests(unittest.TestCase):
    def test_scope(self):
        report = study.run()
        self.assertFalse(report["qualified"])
        self.assertIsNone(report["sessions"])
        self.assertFalse(report["publication_authorized"])
        self.assertIsNone(report["physical_capture"])
        tests = report["controls"]
        self.assertEqual(tests["hidden_ps"], 100000000)
        self.assertEqual(tests["minimum_rate"], 0)
        self.assertEqual(tests["frame"]["fault"], "disjoint")
        self.assertEqual(tests["step"], 4)

    def test_source_drift(self):
        for key in ("PLAN", "GENERATED", "SUPPLEMENT"):
            with (
                self.subTest(key=key),
                patch.object(study, key, "0" * 64),
                self.assertRaises(ValueError),
            ):
                study.run()

    def test_refusals(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "test.json"

            def call(args):
                with patch("sys.argv", ["tool", *args, "--output", str(p)]):
                    return study.main()

            for argv in (
                ["--simulate", "--wht", d],
                ["--station", *[d] * 5],
                ["--wht", d, "--station", *[d] * 5],
            ):
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(call(argv), 2)
                self.assertFalse(p.exists())
            with (
                patch.object(study, "run", side_effect=ArithmeticError),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(call(["--simulate"]), 1)
            self.assertEqual(call(["--simulate"]), 0)
            saved = p.read_bytes()
            with self.assertLogs(level="ERROR"):
                self.assertEqual(call(["--simulate"]), 2)
            self.assertEqual(p.read_bytes(), saved)
            self.assertEqual(json.loads(saved), study.run())
