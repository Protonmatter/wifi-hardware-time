"""Offline B4 schedule, worker safety and accounting checks."""

from __future__ import annotations

from collections import Counter
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from clock_observer.polling import Schedule, MARGIN, MS, POLICIES
from verification import cost_trial as trial


class PolicyTests(unittest.TestCase):
    def test_balanced_orders_and_carryover(self):
        blocks = trial.design()["blocks"]
        self.assertEqual([b["label"] for b in blocks], ["idle", "loaded"] * 6)
        for label in ("idle", "loaded"):
            orders = [b["order"] for b in blocks if b["label"] == label]
            for col in zip(*orders, strict=True):
                self.assertEqual(Counter(col), Counter(POLICIES))
            adjacent = Counter(edge for order in orders for edge in zip(order, order[1:]))
            self.assertEqual(len(adjacent), 30)
            self.assertEqual(set(adjacent.values()), {1})
        for i in range(0, 12, 2):
            self.assertEqual(blocks[i]["order"], list(reversed(blocks[i + 1]["order"])))

    def test_fixed_policies_yield_to_wall_and_never_catch_up(self):
        for name, ms in (("ms5", 5), ("ms10", 10), ("ms20", 20), ("ms50", 50)):
            p = Schedule(name)
            p.observe(10, 1, 1)
            self.assertEqual(p.due, 10 + ms * MS)
            self.assertEqual(p.target(p.due + MARGIN), p.due + MARGIN)
            self.assertEqual(p.target(p.due + MARGIN + 1), p.due)
            p.observe(500 * MS, 1, 1)
            self.assertEqual(p.due, (500 + ms) * MS)
        p = Schedule("base")
        p.observe(20, 3, 4)
        self.assertIsNone(p.due)
        self.assertEqual(p.target(1234), 1234)

    def test_burst_open_close_expiry_and_fresh_start(self):
        p = Schedule("adaptive")
        p.observe(0, 1, 1)
        self.assertEqual(p.due, 50 * MS)
        p.observe(MS, 2, 1)
        for k in range(1, 5):
            center = MS + k * 1000 * MS
            for d, nxt in ((-120, -80), (-80, -75), (40, 45), (41, 91)):
                p.observe(center + d * MS, 2, 1)
                self.assertEqual(p.due, center + nxt * MS)
        self.assertIsNone(p.origin)
        p.observe(5000 * MS, 5, 1)
        p.observe(5001 * MS, 0, 0, False)
        p.observe(5002 * MS, 2, 1)
        self.assertIsNone(p.origin)
        self.assertEqual(p.due, 5052 * MS)

    def test_exact_ratio_and_reset_on_later_change(self):
        p = Schedule("adaptive")
        p.observe(0, 2**54, 2**54)
        p.observe(10, 1, 1)
        self.assertIsNone(p.origin)
        p.observe(20, 2**54 + 1, 2**54)
        self.assertEqual(p.origin, 20)
        p.observe(950 * MS, 3, 4)
        self.assertEqual(p.due, 1000 * MS)
        with self.assertRaises(ValueError):
            p.observe(1, 3, 4)
        with self.assertRaises(ValueError):
            Schedule("unlisted")

    def test_no_implicit_collection_or_reuse(self):
        with (
            patch("sys.argv", ["trial", "--output", "no"]),
            patch.object(trial, "collect") as called,
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            trial.main()
        called.assert_not_called()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(trial.b2, "OnAC") as clock,
            patch.object(trial, "Cycles"),
        ):
            clock.return_value.power.return_value = "battery"
            with self.assertRaises(trial.b2.Hold):
                trial.collect(Path(tmp) / "refused")
            clock.return_value.power.return_value = "ac"
            with self.assertRaises(FileExistsError):
                trial.collect(Path(tmp))

    def test_interrupted_block_reaps_only_owned_child(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(trial.b2, "OnAC"),
            patch.object(trial.mp, "get_context") as context,
            patch.object(trial, "WARM", 0),
            patch.object(trial, "_arm", side_effect=KeyboardInterrupt),
        ):
            ctx = context.return_value
            trial.b2.OnAC.return_value.now.return_value = 1234
            conn = Mock()
            conn.recv.return_value = "ready"
            ctx.Pipe.return_value = (conn, Mock())
            worker = ctx.Process.return_value
            worker.is_alive.side_effect = [True, False]
            with self.assertRaises(KeyboardInterrupt):
                trial._block(Path(tmp) / "block", trial.design()["blocks"][1])
            worker.terminate.assert_called_once()
            worker.close.assert_called_once()
            conn.close.assert_called_once()
