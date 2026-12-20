"""Scheduler, admission, deadline and fault-path controls without a workload."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from verification import application_trial as t


class Schedule(TestCase):
    def test_balanced_by_phase_and_period(self):
        spec = t.design("d" * 32)
        self.assertEqual(spec, t.design("d" * 32))
        for job in spec["runs"]:
            for phase in t.PHASES:
                v = [t.first(job["index"], j, phase) for j in range(t.CYCLES)]
                self.assertEqual(v.count("windows"), 12)
                self.assertEqual(v.count("application"), 12)

    def test_partial_files_on_failure_or_control_c(self):
        for failure in (KeyboardInterrupt, RuntimeError):

            def fail(path, item, observer, worker, updates, calls):
                updates.append({"seen": 1})
                raise failure()

            with (
                TemporaryDirectory() as d,
                patch.object(t, "_capture", side_effect=fail),
            ):
                with self.assertRaises(failure):
                    t._measure(Path(d), {}, Mock(), None)
                self.assertFalse((Path(d) / "receipt.json").exists())
                self.assertEqual(
                    (Path(d) / "partial-updates.jsonl").read_bytes(), b'{"seen":1}\n'
                )

    def test_refuses_unknown_ac(self):
        with TemporaryDirectory() as d, patch.object(t.b2, "OnAC") as ac:
            ac.return_value.power.return_value = "unknown"
            with self.assertRaises(t.b2.Hold):
                t.collect(Path(d) / "trial")
            self.assertFalse((Path(d) / "trial").exists())
