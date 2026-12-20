"""B7 schedule and operating boundary tests, without host calls or real workers."""

from contextlib import redirect_stderr
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from verification import order_trial as trial


class OrderTests(unittest.TestCase):
    def test_assignment_balanced_and_distinct(self):
        spec = trial.design("a" * 32)
        self.assertEqual(len(spec["runs"]), 6)
        seen = set()
        for run in spec["runs"]:
            orders = run["targets"]
            self.assertEqual(len(orders), 96)
            for k in range(0, len(orders), 16):
                block = orders[k : k + 16]
                self.assertEqual(
                    sorted(block), [[g, j] for g in (0, 1) for j in range(1, 9)]
                )
                seen.add(tuple(map(tuple, block)))
        self.assertEqual(len(seen), 36)
        self.assertEqual(spec, trial.design("a" * 32))

    def test_opt_in_and_offline_hold(self):
        with tempfile.TemporaryDirectory() as d, patch.object(trial.b2, "OnAC") as ac:
            dest = Path(d) / "trial"
            with (
                patch("sys.argv", ["trial", "--output", str(dest)]),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                trial.main()
            ac.return_value.power.return_value = "battery"
            with self.assertRaises(trial.b2.Hold):
                trial.collect(dest)
            self.assertFalse(dest.exists())

    def test_interrupt_closes_owned_worker(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(trial.mp, "get_context") as ctx,
            patch.object(trial, "_measure", side_effect=KeyboardInterrupt),
        ):
            ch = Mock()
            ch.recv.return_value = "ready"
            ctx.return_value.Pipe.return_value = ch, Mock()
            worker = ctx.return_value.Process.return_value
            worker.is_alive.side_effect = [True, False]
            with self.assertRaises(KeyboardInterrupt):
                trial._run(Path(d) / "r", trial.design("a" * 32)["runs"][1])
            worker.terminate.assert_called_once()
            worker.close.assert_called_once()
