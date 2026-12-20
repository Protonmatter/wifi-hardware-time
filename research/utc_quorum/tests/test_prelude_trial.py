"""Assignment, admission, cleanup and clocks are tested without a field run."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from verification import prelude_trial as trial
from verification.burst import VARIANTS, PATHS


class PreludeTests(unittest.TestCase):
    def test_each_block_balanced(self):
        seen = set()
        for run in range(1, 7):
            cases = trial.schedule(run)
            self.assertEqual(len(cases), 96)
            for start in range(0, 96, 16):
                block = cases[start : start + 16]
                self.assertEqual(
                    sorted(block), sorted([p, v] for v in VARIANTS for p in PATHS)
                )
                seen.add(tuple(tuple(v) for v in block))
        self.assertEqual(len(seen), 36)

    def test_offline_no_build(self):
        with (
            tempfile.TemporaryDirectory() as name,
            patch.object(trial.b2, "OnAC") as ac,
            patch.object(trial.burst, "build") as build,
        ):
            ac.return_value.power.return_value = "battery"
            with self.assertRaises(trial.b2.Hold):
                trial.collect(Path(name) / "new", Path(name))
            build.assert_not_called()

    def test_joins_on_interrupt(self):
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
                trial._run(Path(name) / "run", dict(label="loaded"), Mock())
            worker.terminate.assert_called_once()
            worker.close.assert_called_once()
