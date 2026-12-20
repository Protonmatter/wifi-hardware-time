"""Strict B13.2 evidence boundaries, stratification and recovery exclusions."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clock_observer.model import NS
from clock_observer.stability import Trace, local_scale
from tests.test_stability import row
from verification import stability_study as study


class Study(unittest.TestCase):
    def test_known_rate_change_and_denominators(self):
        rows = [row(i, i % 2) for i in range(10)]
        labels = [1] * 5 + [2] * 5
        line = Trace(rows, labels)
        data = local_scale(line, NS, len(rows), 1000)
        self.assertEqual(
            (
                data["planned"],
                data["n"],
                data["missing_or_no_prior"],
                data["crossed_or_invalid"],
            ),
            (9, 6, 1, 2),
        )
        self.assertEqual(data["adjacent_change_ppt"]["n"], 4)

    def test_short_gap_never_becomes_recovery(self):
        rows = [row(i) for i in range(12)]
        workers = [(3 * NS, 6 * NS), (6 * NS + 140000000, 9 * NS)]
        labels = [study.phase(r.reads[0][0], r.available, workers) for r in rows]
        line = Trace(rows, [x + 1 if x is not None else 0 for x in labels])
        self.assertIsNone(study.phase(6 * NS - 1, 6 * NS, workers))
        self.assertIsNone(study.phase(6 * NS, 6 * NS + 150000000, workers))
        recovery = study.recovery(line, workers, stride=1)
        self.assertEqual(recovery[0]["early"]["n"], 0)
        self.assertEqual(recovery[0]["late"]["n"], 0)
        self.assertGreater(recovery[1]["early"]["n"], 0)

    def test_horizons_change_worker_composition(self):
        line = Trace([row(i) for i in range(12)], [1] * 4 + [2] * 8)
        active = [True] * 4 + [False] * 8
        short = local_scale(line, NS, 12, 1000, active)
        long = local_scale(line, NS, 12, 4000, active)
        self.assertEqual(short["worker_on"]["n"], 2)
        self.assertEqual(long["worker_on"]["n"], 0)
        self.assertEqual(long["worker_off"]["n"], long["n"])

    def test_wrong_source_rejected_before_use(self):
        with (
            TemporaryDirectory() as folder,
            patch.object(study.capture, "read") as parser,
        ):
            p = Path(folder)
            (p / "complete.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                study.b1_record(p, "idle")
            parser.assert_not_called()

    def test_roster_requires_five_unique_directories(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                study.stations(Path(folder), [Path(folder)] * 5)
