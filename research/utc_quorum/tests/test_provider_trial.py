"""Exercise complete scheduling and stop conditions without waiting or loading hardware."""

from types import SimpleNamespace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from verification import provider_trial as trial
from clock_observer.model import NS


class Lane:
    def __init__(self, clock, delay=0):
        self.clock = clock
        self.delay = delay
        self.state = Mock()

    def read(self, slot, event):
        self.clock.t += self.delay
        self.delay = 0
        return SimpleNamespace(row=SimpleNamespace(power="ac"), slot=slot, entry=event)

    def audit(self, result, ready):
        self.clock.t += 100
        return dict(
            slot=result.slot, entry=result.entry, ready=ready, audit=self.clock.t
        )


class Timer:
    t = NS

    def now(self):
        return self.t

    def sleep(self, delay):
        self.t += delay


class Recorder(unittest.TestCase):
    def test_entire_duration_and_skips(self):
        clock = Timer()
        lanes = {p: Lane(clock) for p in ("compact", "reference")}
        start, end, rows = trial.series(lanes, "compact")
        self.assertEqual((end - start, len(rows)), (200 * NS, 1600))
        self.assertEqual(rows[-1]["slot"], 799)
        self.assertTrue(all(r["audit"] - r["ready"] == 100 for r in rows))
        lanes["reference"].delay = 2 * trial.STEP
        _, _, rows = trial.series(lanes, "reference")
        self.assertEqual(len(rows), 1599)
        self.assertEqual(rows[0]["ready"] - rows[0]["entry"], 2 * trial.STEP)
        self.assertEqual(rows[1]["slot"], 1)

    def test_unknown_power_refuses_before_creating_outputs(self):
        with TemporaryDirectory() as tmp, patch.object(trial.b2, "OnAC") as source:
            source.return_value.power.return_value = "unknown"
            path = Path(tmp) / "out"
            with self.assertRaises(trial.b2.Hold):
                trial.collect(path)
            self.assertFalse(path.exists())

    def test_deadline_parent_and_line(self):
        for gone, ac, deadline, reason in (
            (True, "ac", False, None),
            (False, "battery", False, "power"),
            (False, "ac", True, "deadline"),
            (False, "ac", False, "finished"),
        ):
            channel = Mock()
            channel.recv.return_value = "stop"
            channel.poll.return_value = True
            with (
                patch("utc_quorum.conditions.power_source", side_effect=["ac", ac]),
                patch.object(trial.mp, "parent_process") as parent,
                patch.object(
                    trial.time, "monotonic", side_effect=[0, 226 if deadline else 1]
                ),
            ):
                parent.return_value.is_alive.return_value = not gone
                trial._worker(channel)
            channel.close.assert_called_once()
            if reason is None:
                channel.send.assert_called_once_with("ready")
            else:
                self.assertEqual(channel.send.call_args.args[0]["reason"], reason)

    def test_worker_failure_cleanup(self):
        with TemporaryDirectory() as tmp, patch.object(trial.mp, "get_context") as ctx:
            parent, child = Mock(), Mock()
            ctx.return_value.Pipe.return_value = parent, child
            parent.poll.return_value = False
            proc = ctx.return_value.Process.return_value
            proc.is_alive.side_effect = [True, False]
            with self.assertRaises(trial.b2.Hold):
                trial._run(Path(tmp) / "run", {"label": "loaded"}, Mock())
            proc.terminate.assert_called_once()
            proc.close.assert_called_once()
            child.close.assert_called_once()
            parent.close.assert_called_once()
