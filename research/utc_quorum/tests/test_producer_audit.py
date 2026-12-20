"""Checks for the second, saved-file-only lexical pass."""

from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import unittest
from unittest.mock import patch

from verification import producer_audit as pa


class ProducerTests(unittest.TestCase):
    def test_row_counts(self):
        hits = pa.tally([b"a SOC_TIMER: Qtime", b"qTIME Qtime", b"nothing"])
        self.assertEqual(hits["qtime"], 2)
        self.assertEqual(hits["repeat_qtime"], 1)
        self.assertEqual(hits["soc_timer:"], 1)
        self.assertEqual(hits["soc_with_qtime"], 1)
        self.assertEqual(hits["repeat_soc_timer"], 0)

    def test_exact_markers(self):
        self.assertEqual(len(set(pa.NAMES)), 32)
        self.assertTrue(pa.pins())
        with patch.object(pa, "PLAN_SHA", "0" * 64), self.assertRaises(ValueError):
            pa.pins()

    def test_bad_counts(self):
        header = dict(
            clock_type=1, perf_frequency_hz=10000000, events_lost=425, buffers_lost=0
        )
        old = dict(
            header=header,
            buckets=[{"count": 5}],
            markers={
                "soc_timer:": 1,
                "tsf_delay=": 1,
                "qtimer": 0,
                "tsf_id": 0,
                "tsf_sync": 0,
            },
        )
        obj = dict(
            context=0,
            header=[1, 10000000, 425, 0],
            events=5,
            hits=pa.tally([b"soc_timer: tsf_delay="]),
        )
        self.assertEqual(pa.validate(obj, old), obj["hits"])
        for bad in (
            dict(context=1),
            dict(events=4),
            dict(header=[1, 10000000, 0, 0]),
            dict(hits={}),
            *(
                dict(hits={**obj["hits"], k: v})
                for k, v in (
                    ("soc_timer:", 0),
                    ("tsf_id", False),
                    ("time_sync", 6),
                    ("repeat_qtime", 1),
                    ("soc_with_qtime", 1),
                )
            ),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                pa.validate({**obj, **bad}, old)

    def test_no_output_on_refusal(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "out.json"
            args = [
                "test",
                "--output",
                str(path),
                "--driver",
                d,
                "--catalog-copy",
                d,
                "--roots",
                d,
                d,
                d,
                "--audit",
                d,
            ]
            with patch("sys.argv", args), self.assertLogs(level="ERROR"):
                self.assertEqual(pa.main(), 2)
            self.assertFalse(path.exists())
            path.write_bytes(b"unchanged")
            with patch("sys.argv", args), self.assertLogs(level="ERROR"):
                self.assertEqual(pa.main(), 2)
            self.assertEqual(path.read_bytes(), b"unchanged")

    @unittest.skipUnless(pa.ca.compiler(), "C++17 needed for native file reader")
    def test_native(self):
        with pa.build() as exe:
            proc = subprocess.run(
                [exe, "--self-test"], capture_output=True, check=True, timeout=15
            )
            self.assertEqual(json.loads(proc.stdout), list(pa.NAMES))
            bad = subprocess.run([exe, "not-a-trace"], capture_output=True, timeout=10)
            self.assertEqual((bad.returncode, bad.stdout), (2, b""))
