"""No adapters, sockets, registry access or driver loading."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from verification import udp_evidence as u


class AuditTests(unittest.TestCase):
    def test_inf(self):
        rows = u.inf_rows(
            '[AddReg]\nHKR, Ndi\\Params\\*SoftwareTimestamp,foo ; *PtpHardwareTimestamp\n[Strings.en-US]\na="test;*SoftwareTimestamp"\n; *PtpHardwareTimestamp\n'
        )
        self.assertEqual(rows["*softwaretimestamp"], [1, 1, 0])
        self.assertEqual(rows["*ptphardwaretimestamp"], [0, 0, 2])
        self.assertEqual(
            u.inf_rows("[Test]\n; No clock")["*softwaretimestamp"], [0, 0, 0]
        )
        with self.assertRaises(ValueError):
            u.inf_rows('[foo]\nkey="unterminated')

    def test_scope_and_pins(self):
        pins = u.pins()
        self.assertIn("udp_control.cpp", pins)
        self.assertIn("udp_timestamp.hpp", pins)
        with patch.object(u, "CONTROL", "0" * 64), self.assertRaises(ValueError):
            u.pins()

    def test_unrelated_unbalanced_row(self):
        bad = []
        results = u.inf_rows('[Strings]\nlabel="open\nkey=*SoftwareTimestamp', bad)
        self.assertEqual(bad, [2])
        self.assertEqual(results["*softwaretimestamp"], [0, 1, 0])
        for text in ['["unknown', 'label="*ptphardwaretimestamp']:
            with self.assertRaises(ValueError):
                u.inf_rows(text, [])

    def test_fresh(self):
        with TemporaryDirectory() as d:
            target = Path(d) / "out.json"

            def call():
                with patch(
                    "sys.argv",
                    [
                        "test",
                        "--driver",
                        d,
                        "--sdk",
                        d,
                        "--catalog-copy",
                        d,
                        "--private-control",
                        d,
                        "--output",
                        str(target),
                    ],
                ):
                    return u.main()

            with self.assertLogs(level="ERROR"):
                self.assertEqual(call(), 2)
            self.assertFalse(target.exists())
            target.write_bytes(b"old")
            with self.assertLogs(level="ERROR"):
                self.assertEqual(call(), 2)
            self.assertEqual(target.read_bytes(), b"old")

    def test_bad_digest(self):
        with self.assertRaises(ValueError):
            u.unpack(b"{}", "0" * 64)
        self.assertEqual(u.unpack(b"{}", u.sha(b"{}")), json.loads("{}"))

    def test_terminal(self):
        rows = [
            dict(
                op="send",
                id=1,
                before=1,
                after=4,
                status="sent",
                bytes=12,
                control=24,
                error=0,
                raw=0,
                tries=0,
                deadline=800,
            ),
            dict(
                op="tx",
                id=1,
                before=10,
                after=11,
                status="pending",
                bytes=0,
                control=0,
                error=10035,
                raw=0,
                tries=1,
                deadline=800,
            ),
            dict(
                op="tx",
                id=1,
                before=35,
                after=40,
                status="zero",
                bytes=8,
                control=0,
                error=0,
                raw=0,
                tries=2,
                deadline=800,
            ),
        ]
        self.assertEqual(u.zero_lookup(rows), [9, 39])
        for k, v in (
            ("id", 2),
            ("after", 800),
            ("raw", True),
            ("raw", 1),
            ("status", "raw"),
            ("bytes", 4),
            ("error", 10035),
            ("before", 1),
        ):
            with self.subTest(k=k), self.assertRaises(ValueError):
                u.zero_lookup([*rows[:2], {**rows[2], k: v}])
