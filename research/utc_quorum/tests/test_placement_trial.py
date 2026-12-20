"""B6 collection boundaries. Tests never read a device or start a real worker."""

from contextlib import redirect_stderr
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from verification import placement_trial as trial


class CollectorTests(unittest.TestCase):
    def test_design_and_opt_in(self):
        plan = trial.design()
        self.assertEqual(plan["reads"], 8)
        self.assertEqual(plan["seconds"], 120)
        self.assertEqual(
            [s["label"] for s in plan["runs"]],
            ["idle", "loaded", "loaded", "idle", "idle", "loaded"],
        )
        self.assertEqual({s["mode"] for s in plan["runs"]}, {"adaptive"})
        with (
            patch("sys.argv", ["runner", "--output", "x"]),
            patch.object(trial, "collect") as collect,
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            trial.main()
        collect.assert_not_called()

    def test_off_ac_no_capture_or_reuse(self):
        with (
            tempfile.TemporaryDirectory() as name,
            patch.object(trial.b2, "OnAC") as ac,
            patch.object(trial, "_run") as run,
        ):
            root = Path(name) / "new"
            ac.return_value.power.return_value = "battery"
            with self.assertRaises(trial.b2.Hold):
                trial.collect(root)
            self.assertFalse(root.exists())
            ac.return_value.power.return_value = "ac"
            with self.assertRaises(FileExistsError):
                trial.collect(Path(name))
            run.assert_not_called()

    def test_interruption_stops_owned_worker(self):
        with (
            tempfile.TemporaryDirectory() as name,
            patch.object(trial.mp, "get_context") as ctx,
            patch.object(trial, "_measure", side_effect=KeyboardInterrupt),
        ):
            ch = Mock()
            ch.recv.return_value = "ready"
            ctx.return_value.Pipe.return_value = ch, Mock()
            worker = ctx.return_value.Process.return_value
            worker.is_alive.side_effect = [True, False]
            with self.assertRaises(KeyboardInterrupt):
                trial._run(Path(name) / "run", trial.design()["runs"][1])
            worker.terminate.assert_called_once()
            worker.close.assert_called_once()
            ch.close.assert_called_once()

    def test_failure_leaves_no_seal(self):
        with (
            tempfile.TemporaryDirectory() as name,
            patch.object(trial.b2, "OnAC") as ac,
            patch.object(trial, "_run", side_effect=OSError),
        ):
            ac.return_value.power.return_value = "ac"
            root = Path(name) / "run"
            with self.assertRaises(OSError):
                trial.collect(root)
            self.assertTrue((root / "trial.json").exists())
            self.assertFalse((root / "complete.json").exists())
