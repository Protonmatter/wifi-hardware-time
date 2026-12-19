"""Schedule, explicit collection boundary and dispatch integration."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from verification import compact as c, consumer_trial as trial
from clock_observer.capture import encode


class Trial(unittest.TestCase):
    def test_design(self):
        spec = trial.design("1" * 32, {})
        self.assertLess(len(encode(spec)), 64000)
        self.assertEqual(len(spec["runs"]), 6)
        self.assertEqual(spec, trial.design("1" * 32, {}))
        expected = [[p, v] for p in c.PATHS for v in c.VARIANTS]
        for run in spec["runs"]:
            self.assertEqual(len(run["targets"]), 96)
            self.assertEqual(len(run["warmups"]), 12)
            self.assertEqual(run["loops"], ["none", "one", "one", "none"])
            for group in (run["targets"], run["warmups"]):
                for i in range(0, len(group), 6):
                    self.assertCountEqual(group[i : i + 6], expected)
        with self.assertRaises(ValueError):
            trial.design("0", {})

    def test_no_output_on_unknown_power(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(trial.b2, "OnAC") as ac,
        ):
            folder = Path(root) / "trial"
            ac.return_value.power.return_value = "unknown"
            with self.assertRaises(trial.b2.Hold):
                trial.collect(folder)
            self.assertFalse(folder.exists())

    @unittest.skipUnless(
        os.name == "nt" and os.environ.get("WIFI_TIME_NATIVE_CC"),
        "matching Windows MSVC required",
    )
    def test_archived_reads_match_every_arm(self):
        with tempfile.TemporaryDirectory() as tmp:
            native, _ = c.build(Path(tmp) / "native")
            try:
                clock = trial.ConsumerClock(trial.targets(1), native)
                with patch.object(clock, "power", return_value="ac"):
                    for i in range(6):
                        row = clock.sample(i * 5 + 4, 8)
                        call = clock.bursts[-1]
                        self.assertEqual(
                            row.reads[:7],
                            tuple(c.expand(call["raw"], len(call["raw"]) - 7)[-7:]),
                        )
                        self.assertLessEqual(call["audit"], row.reads[7][0])
                        self.assertLessEqual(clock.extra[-1].available, call["begin"])
            finally:
                native.close()
