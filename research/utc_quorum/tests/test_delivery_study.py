"""Binding and refusal controls for B14.6B."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import station_delivery as d
from verification import delivery_study as study


def group(at=200):
    live = [
        dict(kind=k, raw_timestamp=at + j, received_qpc=at + 460 + j)
        for j, k in enumerate(("report", "soc_timer", "delay"))
    ]
    raw = [{k: v for k, v in r.items() if k != "received_qpc"} for r in live]
    return raw, live


def slot():
    return dict(
        report_received_qpc=660,
        report_raw_qpc=200,
        report_wait_started_qpc=500,
        report_wait_finished_qpc=850,
        processing_finished_qpc=900,
        qpc_request_before=100,
        qpc_request_completed=300,
        skipped_slots=0,
        sequence=1,
        etw_flushes=[
            dict(
                started_qpc=520,
                finished_qpc=550,
                status=0,
                events_lost=0,
                realtime_buffers_lost=0,
            )
        ],
    )


def request():
    return dict(
        sequence=1,
        qpc_request_before=100,
        qpc_request_completed=300,
        controller_receipt_qpc=400,
    )


class Binding(unittest.TestCase):
    def test_unrelated_groups_never_shift_join(self):
        a, b = group(50)
        c, e = group()
        groups = study.groups(a + c, b + e)
        x = study.bind(1, request(), slot(), groups, True)
        self.assertEqual((x.logged, x.delay, x.received), (202, 662, 660))
        self.assertEqual(d.joins(x)["pair"], 662)

    def test_bad_group(self):
        raw, live = group()
        for a, b in (
            (raw, live[:-1]),
            (raw, live[::-1]),
            (raw * 2, live * 2),
            (raw, live + [live[-1]]),
            ([], []),
        ):
            with self.assertRaises(ValueError):
                study.groups(a, b)
        for key, value in (
            ("raw_timestamp", True),
            ("raw_timestamp", 400),
            ("kind", "report"),
            ("received_qpc", 0),
        ):
            bad = copy.deepcopy(live)
            bad[1][key] = value
            with self.assertRaises(ValueError):
                study.groups(raw, bad)

    def test_log_times_must_be_ordered(self):
        raw, live = group()
        raw[2]["raw_timestamp"] = live[2]["raw_timestamp"] = 199
        with self.assertRaises(ValueError):
            study.groups(raw, live)

    def test_flush_integrity(self):
        for key, value in (
            ("status", 1),
            ("events_lost", 1),
            ("realtime_buffers_lost", True),
            ("started_qpc", 499),
            ("finished_qpc", 851),
        ):
            s = slot()
            s["etw_flushes"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                study.bind(1, request(), s, study.groups(*group()), True)

    def test_no_fabricated_or_changed_receipts(self):
        for k, v in (
            ("sequence", True),
            ("qpc_request_completed", 280),
            ("report_received_qpc", 661),
            ("report_raw_qpc", 199),
            ("skipped_slots", True),
            ("etw_flushes", None),
            ("report_wait_started_qpc", 399),
            ("report_wait_finished_qpc", 630),
        ):
            with self.subTest(k=k), self.assertRaises(ValueError):
                study.bind(
                    1, request(), dict(slot(), **{k: v}), study.groups(*group()), True
                )

    def test_missing_loss_evidence_is_refused(self):
        s = slot()
        del s["etw_flushes"][0]["events_lost"]
        with self.assertRaises((ValueError, KeyError)):
            study.bind(1, request(), s, study.groups(*group()), True)

    def test_no_matching_report(self):
        with self.assertRaises(ValueError):
            study.bind(1, request(), slot(), study.groups(*group(100)), True)

    def test_late_is_counted_but_not_restored(self):
        x = study.bind(1, request(), slot(), study.groups(*group()), False)
        self.assertFalse(x.ok)
        self.assertEqual(d.play([x], "flushed", True, True)["retained"], 0)


class Interface(unittest.TestCase):
    def test_positive_and_negative_controls(self):
        trial = study.report(None, None)
        self.assertFalse(
            trial["qualified"]
            or trial["acquisition_authorized"]
            or trial["publishable"]
        )
        self.assertIsNone(trial["utc_error_ns"])
        self.assertIsNone(trial["historical"])
        self.assertEqual(
            trial["synthetic"]["accounting"]["deadline"]["misses"],
            dict(raw_floor=1, pair=2, flushed=3, analysis=4),
        )
        self.assertEqual(trial, study.report(None, None))

    def test_partial_inputs(self):
        for repo, folders in (
            (Path("."), None),
            (None, []),
            (Path("."), [Path(".")] * 5),
        ):
            with self.assertRaises(ValueError):
                study.report(repo, folders)

    def test_cli_exclusive_and_invalid_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "control.json"

            def execute(*args):
                return subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-W",
                        "error",
                        "-m",
                        "verification.delivery_study",
                        *args,
                        "--output",
                        str(file),
                    ],
                    cwd=Path(__file__).resolve().parents[1],
                    capture_output=True,
                    timeout=30,
                ).returncode

            for args in ((), ("--wht", "."), ("--simulate", "--wht", ".")):
                self.assertEqual(execute(*args), 2)
                self.assertFalse(file.exists())
            self.assertEqual(execute("--simulate"), 0)
            blob = file.read_bytes()
            self.assertEqual(json.loads(blob)["schema"], "wht/delivery-study-v1")
            self.assertEqual(execute("--simulate"), 2)
            self.assertEqual(blob, file.read_bytes())

    def test_arithmetic_failure_never_emits_output(self):
        with (
            patch.object(sys, "argv", ["delivery", "--simulate", "--output", "unused"]),
            patch.object(study, "report", side_effect=ArithmeticError()),
            patch.object(study, "write_once") as writer,
            self.assertLogs(level="ERROR"),
        ):
            self.assertEqual(study.main(), 1)
            writer.assert_not_called()
