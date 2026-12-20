"""B14.4B CLI and timing sidecar validation."""

from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clock_observer.capture import encode, sha
from verification import phase_study as study
from .test_capture_phase import changing


class Archive(unittest.TestCase):
    def test_matching_timelines_and_forged_receipts(self):
        row = changing(3)[0]
        t = row.tag
        req = dict(
            sequence=1,
            qpc_request_before=t.lo,
            qpc_request_completed=row.completed,
            controller_receipt_qpc=row.controller,
        )
        sched = dict(
            sequence=1,
            qpc_request_before=t.lo,
            qpc_request_completed=row.completed,
            report_raw_qpc=t.hi,
            report_received_qpc=row.receipt,
            processing_finished_qpc=row.processed,
        )
        self.assertEqual(study.bind(t, req, sched, row.receipt, row.delay), row)
        for bad in (
            dict(req, sequence=True),
            dict(req, controller_receipt_qpc=row.delay + 1),
            dict(req, qpc_request_before=t.lo + 1),
        ):
            with self.assertRaises(ValueError):
                study.bind(t, bad, sched, row.receipt, row.delay)
        for k in (
            "report_received_qpc",
            "report_raw_qpc",
            "processing_finished_qpc",
            "sequence",
        ):
            with self.assertRaises(ValueError):
                study.bind(t, req, dict(sched, **{k: 0}), row.receipt, row.delay)
        with self.assertRaises(ValueError):
            study.bind(
                replace(t, ready=t.ready + 1), req, sched, row.receipt, row.delay
            )

    def test_sidecar_rehash(self):
        with TemporaryDirectory() as d:
            f = Path(d) / "beacons.jsonl"
            data = encode(dict(qpc_before=10, qpc_after=12, ap_tsf_us=77))
            f.write_bytes(data)
            expected = {f.name: sha(data)}
            self.assertEqual(
                study.sidecar(f.parent, expected, f.name), [json.loads(data)]
            )
            f.write_bytes(data + b" ")
            with self.assertRaises(ValueError):
                study.sidecar(f.parent, expected, f.name)

    def test_beacons_must_have_serial_returns(self):
        rows = [
            dict(qpc_before=10, qpc_after=12, ap_tsf_us=77),
            dict(qpc_before=14, qpc_after=15, ap_tsf_us=80),
        ]
        self.assertEqual(study.cache(rows), [(12, 77), (15, 80)])
        for field, value in (
            ("qpc_before", 11),
            ("ap_tsf_us", False),
            ("qpc_after", 13),
        ):
            with self.assertRaises(ValueError):
                study.cache([rows[0], dict(rows[1], **{field: value})])

    def test_controls_collision_and_invalid_options(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "output.json"
            cmd = ["test", "--simulate", "--output", str(p)]
            with patch.object(sys, "argv", cmd):
                self.assertEqual(study.main(), 0)
                raw = p.read_bytes()
                doc = json.loads(raw)
                self.assertFalse(doc["phase_identified"])
                self.assertIsNone(doc["utc_error_ns"])
                self.assertTrue(doc["controls"]["matched_quarter"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)
                self.assertEqual(raw, p.read_bytes())
            with (
                patch.object(sys, "argv", cmd + ["--wht", tmp]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(study.main(), 2)
            with (
                patch.object(sys, "argv", cmd),
                patch.object(study, "controls", side_effect=ArithmeticError()),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(study.main(), 1)

    def test_duplicate_or_missing_sessions(self):
        for paths in ([], [Path(".")] * 5):
            with self.assertRaises(ValueError):
                study.historical(Path("."), paths)
