"""The B1 preflight only inspects evidence. No test needs an administrator or a radio."""

from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clock_observer import preflight
from clock_observer.capture import encode
from tests.test_clock_observer import row


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.marker = self.artifacts / "qualcomm-campaign-active-or-quarantined.json"

    def report(self, admin=True, **changes):
        sample = row(0, **changes)
        with (
            patch.object(preflight, "Windows") as windows,
            patch.object(preflight, "upstream", return_value=nullcontext()),
            patch.object(preflight, "administrator", return_value=admin),
        ):
            windows.return_value.hz = 10_000_000
            windows.return_value.sample.return_value = sample
            return preflight.check(self.root, self.root)

    def test_authoritative_marker_present_preserved_and_sanitized(self):
        content = b'{"state":"quarantined","path":"personal-data","reason":"sensitive-value"}'
        self.marker.write_bytes(content)
        lock = self.artifacts / "passive-observation-active.json"
        lock.write_bytes(b"private-content")
        (self.artifacts / "bound-campaign-in-progress-private-identity.json").touch()
        (self.artifacts / "bound-campaign-quarantine.json").touch()
        info = self.report(admin=False)
        self.assertEqual(info["acquisition"]["campaign"], "quarantined")
        self.assertTrue(info["acquisition"]["passive_marker"])
        self.assertTrue(info["acquisition"]["bound_marker"])
        self.assertTrue(info["acquisition"]["unfinished_bound"])
        self.assertIn("administrator_required", info["blockers"])
        self.assertFalse(info["live_authorized"])
        self.assertFalse(info["campaign_pass"])
        for word in ("personal-data", "sensitive-value", "private-", str(self.root)):
            self.assertNotIn(word.encode(), encode(info))
        self.assertEqual(self.marker.read_bytes(), content)
        self.assertEqual(lock.read_bytes(), b"private-content")

    def test_empty_directory_is_no_clearance(self):
        report = self.report()
        self.assertEqual(report["acquisition"]["campaign"], "absent")
        self.assertEqual(report["local_state"], "anchor")
        self.assertFalse(report["live_authorized"])
        self.assertIn("disposition_unverified", report["blockers"])
        self.artifacts.rmdir()
        self.assertEqual(self.report()["acquisition"]["campaign"], "unknown")
        self.assertFalse(self.artifacts.exists())

    def test_malformed_or_unrecognized_marker_is_held(self):
        for content in (
            b"{",
            b"[]",
            b'{"state":"cleared"}',
            b'{"state":"active","state":"quarantined"}',
            b" " * 100_000,
            b'{"state":[]}',
        ):
            self.marker.write_bytes(content)
            report = self.report()
            self.assertEqual(report["acquisition"]["campaign"], "unknown")
            self.assertFalse(report["live_authorized"])
        self.marker.write_text(json.dumps({"state": "active"}))
        self.assertEqual(self.report()["acquisition"]["campaign"], "active")

    def test_missing_power_and_disabled_adjustment(self):
        info = self.report(power="unknown", disabled=True)
        self.assertIn("ac_required", info["blockers"])
        self.assertIn("clock_unavailable", info["blockers"])
        self.assertEqual(info["local_state"], "invalid")

    def test_no_execute_argument_and_safe_failure(self):
        import contextlib
        import io

        with patch("sys.argv", ["preflight", "--execute"]), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as raised:
                preflight.main()
            self.assertEqual(raised.exception.code, 2)
        with (
            patch("sys.argv", ["preflight", "--state-root", ".", "--wht", "."]),
            patch.object(preflight, "upstream", side_effect=ValueError("private-source")),
            self.assertLogs(level="ERROR") as logs,
        ):
            self.assertEqual(preflight.main(), 2)
            self.assertNotIn("private-source", "".join(logs.output))
