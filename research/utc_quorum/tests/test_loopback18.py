"""No endpoint or operating system network activation in the tests."""

import json
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from dataclasses import replace
from verification import loopback18 as b


class LocalTests(unittest.TestCase):
    def test_gate_before_client(self):
        a, z = 55000, 55111
        ok = b.e.begin(a, z, 8, 10000000, False)
        for k, v in (
            ("frequency", 10000001),
            ("frequency", 1e7),
            ("count", 8.0),
            ("injected", 0),
            ("peer_port", 55111.0),
            ("client_port", z),
            ("junk", 1),
        ):
            pipe = Mock()
            pipe.recv_bytes.return_value = b.encode({**ok, k: v})
            with (
                patch.object(
                    b.p.subprocess, "run", side_effect=AssertionError("launched")
                ),
                self.assertRaises(ValueError),
            ):
                b.p._records(
                    Mock(),
                    b.Gate(pipe, ok),
                    Path(__file__),
                    a,
                    z,
                    b.e.TEST_NONCE,
                    dict(peer=[]),
                )
        pipe = Mock()
        pipe.recv_bytes.side_effect = [b.encode(ok), b.encode({"op": "x"})]
        gate = b.Gate(pipe, ok)
        self.assertEqual(json.loads(gate.recv_bytes(4096)), ok)
        self.assertEqual(json.loads(gate.recv_bytes(4096)), {"op": "x"})

    def test_no_path_touch(self):
        with (
            patch.object(Path, "resolve", side_effect=AssertionError),
            patch.object(Path, "exists", side_effect=AssertionError),
            patch.object(Path, "lstat", side_effect=AssertionError),
        ):
            for x in (
                "//unresolved.invalid/test/a",
                "\\\\unresolved.invalid\\bad",
                "//?/UNC/a",
                "../bad",
            ):
                with self.assertRaises(ValueError):
                    b.fresh(Path(x))

    def test_gates(self):
        good = b.e.comparison()
        self.assertEqual(b.refusal(good, 100, 160, 210, 121, 2), "conditional")
        for k in good.__dataclass_fields__:
            bad = replace(good, **{k: False})
            self.assertEqual(b.refusal(bad, 100, 160, 210, 121, 2), "unproved")
        for stamp, err in [(160, 0), (120, 21), (159, 1), (204, 1)]:
            self.assertNotEqual(
                b.refusal(good, 100, 160, 210, stamp, err), "conditional"
            )

    def test_no_clock(self):
        with patch.object(b, "acquire", side_effect=AssertionError):
            d = b.simulate()
            self.assertFalse(d["qualified"])
            self.assertTrue(d["injected"])
            self.assertEqual(d["echoes"], 2)
            self.assertEqual(d["tx"], {"zero": 1, "opaque": 1})
            self.assertEqual(d["rx"], {"raw": 2})
            self.assertNotIn("client_port", json.dumps(d))
            with self.assertRaises(ValueError):
                b.replay(b.encode(d), b.sha(b.encode(d)))

    def test_invalid_modes(self):
        with (
            patch.object(b, "acquire", side_effect=AssertionError),
            patch.object(b.ca, "output_path", return_value=Path("x")),
            self.assertLogs(level="ERROR"),
        ):
            for args in (
                ["--approved-loopback", "folder", "--digest", "aa"],
                ["--replay", "f"],
                ["--simulate", "--digest", "aa"],
            ):
                with patch("sys.argv", ["study", *args, "--output", "out"]):
                    self.assertEqual(b.main(), 2)
