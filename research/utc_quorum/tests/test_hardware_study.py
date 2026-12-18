"""B14.1 offline reports bind the released starts to the B13.3 replay."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clock_observer.capture import encode, sha
from verification import hardware_study as study, reference_trial as trial
from tests.test_reference_trial import Fake


class Report(unittest.TestCase):
    def test_catalog_and_assumptions(self):
        r = study.report()
        self.assertEqual(set(r["routes"]), set("ABC"))
        self.assertIsNone(r["local"])
        self.assertFalse(r["physically_verified"])
        self.assertIsNone(r["utc_error_ns"])
        self.assertEqual(r["procurement"], "hold")
        self.assertEqual(r["physical_events"], 0)
        for entry in r["routes"].values():
            self.assertTrue(entry["blockers"])
            self.assertTrue(entry["candidates"])
            self.assertEqual(entry["decision"], "hold")
            self.assertTrue(entry["example"]["synthetic"])
        self.assertTrue(r["routes"]["B"]["example"]["fits"])
        self.assertFalse(r["routes"]["A"]["example"]["fits"])
        self.assertEqual(r["routes"]["C"]["example"]["radius_ns"], 50_000)

    def test_sensitivity_preserves_denominators(self):
        row = study.sensitivity([160_000, 160_001, 390_000, 390_001], 10)
        self.assertEqual((row["slots"], row["released"]), (10, 4))
        self.assertEqual(row["within_guard"]["120"], 1)
        self.assertEqual(row["within_guard"]["5"], 3)
        self.assertEqual(study.sensitivity([], 5)["within_guard"]["5"], 0)
        for guards in ([True], [-1], [400_001], [1, 2]):
            with self.assertRaises(ValueError):
                study.sensitivity(guards, 1)

    def test_bound_local_bytes_and_input_change(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "period-1.json"
            data = encode(trial.period(Fake(), "f" * 32, 1))
            for i in range(1, 4):
                (root / f"period-{i}.json").write_bytes(data)
            seal = encode(dict(periods=[dict(sha256=sha(data))] * 3))
            (root / "complete.json").write_bytes(seal)
            with patch.object(
                study,
                "local_report",
                return_value=dict(seal=sha(seal), sufficient=True),
            ):
                row = study.history(root)
                self.assertEqual(row["total"]["slots"], 780)
                self.assertEqual(row["total"]["released"], 324)
                self.assertEqual(row["total"]["within_guard"]["120"], 36)
                p.write_bytes(data + b" ")
                with self.assertRaises(ValueError):
                    study.history(root)
                (root / "complete.json").write_bytes(seal + b" ")
                with self.assertRaises(ValueError):
                    study.history(root)

    def test_three_period_replay_rejects_resealed_guard(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            clock = Fake()
            identity = "a" * 32
            header = encode(trial.design(identity))
            (root / "trial.json").write_bytes(header)
            records = []
            for i in range(1, 4):
                packet = trial.period(clock, identity, i)
                raw = encode(packet)
                (root / f"period-{i}.json").write_bytes(raw)
                worker = None
                if i == 2:
                    worker = dict(
                        start_ns=packet["plan"]["start"],
                        end_ns=packet["end"],
                        reason="finished",
                        batches=1,
                        cpu_ns=1,
                    )
                records.append(dict(sha256=sha(raw), worker=worker))
            receipt = dict(
                schema=trial.VERSION, trial_sha256=sha(header), periods=records
            )
            (root / "complete.json").write_bytes(encode(receipt))
            result = study.history(root)
            self.assertEqual(result["total"]["released"], 324)
            self.assertEqual(result["total"]["within_guard"]["120"], 36)
            packet["events"][0]["caller"]["guard"] += 1
            raw = encode(packet)
            (root / "period-3.json").write_bytes(raw)
            records[2]["sha256"] = sha(raw)
            (root / "complete.json").write_bytes(encode(receipt))
            with self.assertRaises(ArithmeticError):
                study.history(root)

    def test_cli_exclusive_outputs_and_invalid_trial(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "out.json"
            args = ["study", "--output", str(p)]
            with patch.object(sys, "argv", args):
                self.assertEqual(study.main(), 0)
                raw = p.read_bytes()
                self.assertEqual(json.loads(raw), study.report())
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)
                self.assertEqual(p.read_bytes(), raw)
            with (
                patch.object(sys, "argv", [*args, "--local", tmp]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(study.main(), 2)
