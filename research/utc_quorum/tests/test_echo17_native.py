"""Native B14.17B tests never execute the socket-owning client."""

import contextlib
import io
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from verification import echo17_native as native


class EchoNativeTests(unittest.TestCase):
    def test_plan_and_sources(self) -> None:
        self.assertEqual(native.pins()[native.PLAN.name], native.PLAN_SHA)
        with patch.object(native, "PLAN_SHA", "0" * 64), self.assertRaises(ValueError):
            native.pins()
        for name in native.SOURCES:
            with self.subTest(name=name), patch.dict(native.SOURCES, {name: "0" * 64}):
                with self.assertRaises(ValueError):
                    native.pins()

    def test_refuse_changed_or_empty_transcript(self) -> None:
        for bad in (b"", b"{}\r\n", b'{"op":"begin","injected":false}\r\n'):
            with self.assertRaises(native.Disagreement):
                native.ledger(bad)

    def test_no_live_option(self) -> None:
        with (
            patch.object(
                sys,
                "argv",
                ["test", "--simulate", "--output", "unused", "--approved-loopback"],
            ),
            contextlib.redirect_stderr(io.StringIO()),
            patch.object(native, "_build") as build,
            self.assertRaises(SystemExit) as refused,
        ):
            native.main()
        self.assertEqual(refused.exception.code, 2)
        build.assert_not_called()

    def test_no_overwrite(self) -> None:
        with TemporaryDirectory() as root, patch.object(native, "_build") as build:
            path = Path(root) / "existing"
            path.write_bytes(b"old")
            with self.assertRaises(ValueError):
                native.compile_client(Path(root))
            with (
                patch.object(
                    sys, "argv", ["test", "--simulate", "--output", str(path)]
                ),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(native.main(), 2)
            self.assertEqual(path.read_bytes(), b"old")
            build.assert_not_called()

    def test_missing_compiler(self) -> None:
        with (
            patch.object(native, "compiler", return_value=None),
            self.assertRaises(OSError),
        ):
            native.simulate()

    @unittest.skipUnless(native.compiler(), "needs Win64 MSVC developer shell")
    def test_injected_only(self) -> None:
        result = native.simulate()
        self.assertEqual(result["cases"], 33)
        self.assertFalse(result["live"] or result["qualified"])
        rows = result["ledger"]
        from clock_observer import echo_evidence

        twin, peer, roster = echo_evidence.generated()
        self.assertEqual(rows, twin)
        self.assertEqual(echo_evidence.audit(rows, peer, roster, True)["echoes"], 2)
        self.assertTrue(rows[0]["injected"])
        self.assertEqual(
            rows[-1],
            dict(op="end", send_calls=2, poll_calls=3, receive_calls=2, exit=3),
        )
        unsent = rows[6]
        self.assertEqual((unsent["error"], unsent["bytes"]), (10035, 0xCCCCCCCC))
        self.assertEqual(unsent["raw"], unsent["initial"])
        for i in (1, 2):
            payload = (
                b"B1417B01" + bytes(range(16)) + struct.pack("<II", i, i ^ 0xFFFFFFFF)
            )
            for op in ("send", "rx"):
                (row,) = [r for r in rows if r["op"] == op and r["id"] == i]
                self.assertEqual(row["sha256"], native.sha(payload))
        with TemporaryDirectory() as root:
            path = Path(root)
            info = native.compile_client(path)
            self.assertEqual(
                info["client_sha256"],
                native.sha((path / "echo17_client.exe").read_bytes()),
            )
            self.assertEqual(info["client_sha256"], result["client_sha256"])
