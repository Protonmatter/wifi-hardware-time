import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from verification import anchor_study as study


class StudyTests(unittest.TestCase):
    def test_scope(self):
        report = study.run()
        self.assertFalse(report["qualified"])
        self.assertIsNone(report["sessions"])
        self.assertFalse(report["publication_authorized"])
        self.assertIsNone(report["physical_capture"])
        self.assertEqual(len(report["controls"]["events"]), 432)
        self.assertEqual(report["controls"]["fault"]["outside_ticks"], 2225000)
        self.assertEqual(report["controls"]["midpoint"]["800"], [75, 1])

    def test_source_drift(self):
        for key in ("PLAN", "GENERATED"):
            with (
                self.subTest(key=key),
                patch.object(study, key, "0" * 64),
                self.assertRaises(ValueError),
            ):
                study.run()
        with (
            patch.object(study.previous, "run", return_value={}),
            self.assertRaises(ValueError),
        ):
            study.historical(Path("."), [Path(str(i)) for i in range(5)])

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
