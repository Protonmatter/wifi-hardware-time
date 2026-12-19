"""Admission tests for deterministic local notification evidence."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import notification as n
from verification import notification_study as study
from .test_notification import fixture


class NotificationStudy(unittest.TestCase):
    def test_smoke_replay_and_corruption(self):
        example = study.bundle(
            fixture(),
            10_000_000,
            {
                "source_sha256": study.pins()["station_notification.cpp"],
                "image_sha256": "0" * 64,
                "owner_sha256": study.native.PIN,
                "compiler_sha256": "1" * 64,
                "architecture": "win-arm64",
                "toolchain": "msvc",
            },
            True,
        )
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "trial.json"
            p.write_bytes(study.encode(example))
            self.assertEqual(study.verify(p), example)
            for key, value in (
                ("kind", "measurement"),
                ("publishable", True),
                ("qualified", True),
                ("summary", {}),
                ("rows", example["rows"][:-1]),
                ("qpc_hz", 1.0),
                ("extra", 0),
            ):
                p.write_bytes(study.encode(dict(example, **{key: value})))
                with self.subTest(key=key), self.assertRaises(ValueError):
                    study.verify(p)
            p.write_bytes(b'{"kind":"a","kind":"b"}')
            with self.assertRaises(ValueError):
                study.verify(p)

    def test_resealed_bad_stats(self):
        v = study.bundle(
            fixture(),
            10_000_000,
            {
                "source_sha256": study.pins()["station_notification.cpp"],
                "image_sha256": "0" * 64,
                "owner_sha256": study.native.PIN,
                "compiler_sha256": "1" * 64,
                "architecture": "win-arm64",
                "toolchain": "msvc",
            },
            True,
        )
        v["summary"]["quiet"]["event"]["metrics"]["return"]["p95"] = 1
        v.pop("sha256")
        v["sha256"] = study.sha(study.encode(v))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "example"
            p.write_bytes(study.encode(v))
            with self.assertRaises(ValueError):
                study.verify(p)

    def test_full_gates(self):
        example = study.report(None, None, False)
        self.assertEqual(example["arms"], [])
        self.assertEqual(example["controls"]["archive_injection_successes"], 0)
        self.assertFalse(any(example[k] for k in study.FALSE_FLAGS))
        self.assertIsNone(example["utc_error_ns"])
        self.assertIsNone(example["historical"])
        self.assertEqual(len(n.COLUMNS), 13)

    def call(self, path, *args):
        with patch.object(sys, "argv", ["notify", *args, "--output", str(path)]):
            return study.main()

    def test_exclusive(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "control"
            self.assertEqual(self.call(p, "--simulate"), 0)
            original = p.read_bytes()
            with self.assertLogs(level="ERROR"):
                self.assertEqual(self.call(p, "--simulate"), 2)
            self.assertEqual(original, p.read_bytes())
            self.assertEqual(json.loads(original)["kind"], "control")

    def test_partial_arguments_and_missing_toolchain(self):
        with (
            tempfile.TemporaryDirectory() as t,
            patch.object(study.native.old, "compiler", return_value=None),
            self.assertLogs(level="ERROR"),
        ):
            for args in (
                ("--simulate", "--native"),
                ("--measure",),
                ("--wht", "."),
                ("--simulate", "--station", *["."] * 5),
                ("--measure", "--native"),
            ):
                p = Path(t) / "control"
                self.assertEqual(self.call(p, *args), 2)
                self.assertFalse(p.exists())

    def test_refuse_alias(self):
        with self.assertRaises(ValueError):
            study.report(Path("."), [Path(".")] * 5, False)

    def test_no_output_on_mismatch(self):
        with (
            tempfile.TemporaryDirectory() as t,
            patch.object(study, "report", side_effect=ArithmeticError()),
            self.assertLogs(level="ERROR"),
        ):
            p = Path(t) / "out"
            self.assertEqual(self.call(p, "--simulate"), 1)
            self.assertFalse(p.exists())
