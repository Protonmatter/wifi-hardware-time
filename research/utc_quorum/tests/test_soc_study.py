"""B14.3 input binding, synthetic controls and CLI behavior."""

from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import soc_study as study
from clock_observer import station
from clock_observer.capture import encode, sha
from .test_soc_clock import series


def records(rows):
    groups = []
    for r in rows:
        groups.extend(
            [
                dict(kind="command", action=4, raw_timestamp=r.command, vdev=1),
                dict(kind="report", raw_timestamp=r.hi, tsf_raw=r.tsf, vdev=1),
                dict(
                    kind="soc_timer",
                    raw_timestamp=r.hi + 1,
                    soc_timer_raw=r.soc,
                    g_tsf_raw=0,
                ),
                dict(
                    kind="delay",
                    raw_timestamp=r.hi + 2,
                    tsf_delay_raw=(r.tsf - r.soc) & 0xFFFFFFFF,
                    vdev=1,
                ),
            ]
        )
    return groups


class Intake(unittest.TestCase):
    def test_owned_group_and_digest(self):
        rows = series(4)
        recs = records(rows)
        raw = b"".join(map(encode, recs))
        tags = tuple(station.Tsf(r.seq, r.tsf, r.lo, r.hi, r.ready) for r in rows)
        t = station.Station(
            10**7, 0, 10**9, "fixture", tags, {}, {"raw-timing.jsonl": sha(raw)}
        )
        self.assertEqual(study.extract(t, raw), (rows, 4))
        with self.assertRaises(ValueError):
            study.extract(t, raw + b" ")
        for index, key, value in [
            (0, "action", 3),
            (1, "vdev", 2),
            (1, "tsf_raw", 9999),
            (2, "soc_timer_raw", False),
            (3, "tsf_delay_raw", 42),
        ]:
            bad = recs.copy()
            bad[index] = {**bad[index], key: value}
            changed = b"".join(map(encode, bad))
            with self.assertRaises(ValueError):
                study.extract(
                    replace(t, digests={"raw-timing.jsonl": sha(changed)}), changed
                )

    def test_duplicate_and_short_roster(self):
        with self.assertRaises(ValueError):
            study.historical(Path("."), [Path(".")] * 5)
        with self.assertRaises(ValueError):
            study.historical(Path("."), [])

    def test_cli_controls_and_collision(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "control.json"
            with patch.object(sys, "argv", ["test", "--simulate", "--output", str(p)]):
                self.assertEqual(study.main(), 0)
                data = p.read_bytes()
                result = json.loads(data)
                self.assertFalse(result["physical_bound_proven"])
                self.assertTrue(result["controls"]["contradiction_rejected"])
                self.assertTrue(result["controls"]["narrow_pass"])
                self.assertIsNone(result["utc_error_ns"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)
                self.assertEqual(p.read_bytes(), data)

    def test_invalid_options_and_arithmetic_exits(self):
        with TemporaryDirectory() as d:
            p = Path(d) / "out.json"
            for options, code in [
                ([], 2),
                (["--simulate", "--wht", "."], 2),
                (["--simulate"], 1),
            ]:
                with (
                    patch.object(sys, "argv", ["test", *options, "--output", str(p)]),
                    patch.object(study, "controls", side_effect=ArithmeticError()),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(study.main(), code)
                    self.assertFalse(p.exists())
