"""Offline B13 timing schedule and caller controls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from tests.test_application import DOMAIN, X, trained
from clock_observer import application as app
from verification import application_trial as ref, native_application_trial as trial


class Trial(unittest.TestCase):
    def test_order_orthogonal_to_wall_read(self):
        for index in range(1, 5):
            for phase in ref.PHASES:
                for side in ("application", "windows"):
                    scheduled = [
                        trial.order(index, j, phase)[0]
                        for j in range(ref.CYCLES)
                        if ref.first(index, j, phase) == side
                    ]
                    self.assertEqual(sorted(scheduled), ["native"] * 6 + ["python"] * 6)

    def test_validation_cost_and_first_invalid_return(self):
        board = app.Board(DOMAIN)
        state = trained().current
        board.publish(state, lambda: X)
        ticks = iter([X, X + 1, state.expiry])
        a = trial.timed(board, DOMAIN, X, lambda: next(ticks))
        self.assertEqual(a[3], "expired")
        self.assertEqual(a[2], state.expiry)

    def test_no_build_on_power_hold(self):
        with (
            TemporaryDirectory() as d,
            patch.object(trial.b2, "OnAC") as ac,
            patch.object(trial.native, "build") as build,
        ):
            ac.return_value.power.return_value = "unknown"
            with self.assertRaises(trial.b2.Hold):
                trial.collect(Path(d) / "private")
            build.assert_not_called()

    def test_common_event(self):
        board = app.Board(DOMAIN)
        board.publish(trained().current, lambda: X)
        for wall in ("application", "windows"):
            for lanes in (("native", "python"), ("python", "native")):
                clock = Mock()
                clock.now.side_effect = range(X, X + 24)
                clock.wall.return_value = 10**18
                d = trial.pair(
                    {"python": board, "native": board}, DOMAIN, clock, wall, lanes
                )
                self.assertEqual(d["event"], X)
                self.assertEqual([x["lane"] for x in d["readers"]], list(lanes))
                self.assertEqual(d["readers"][0]["utc"], d["readers"][1]["utc"])
                self.assertEqual(
                    d["readers"][1]["validated"] - d["readers"][1]["begin"], 2
                )
                clock.wall.assert_called_once()
