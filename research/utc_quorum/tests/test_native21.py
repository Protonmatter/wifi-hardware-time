"""Offline B14.21A. Deterministic lease checks and bounded native wire tests."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from verification import native21 as native

HEADER = (2, 0, 120000, 1, 3, 2000000, 0, 5000000, 1800000, 0, 0, 0)
ROWS = "10400 10000 10200 10000 50000\n30400 0 0 0 0\n"


def request(header: tuple[int, ...], rows: str = ROWS) -> str:
    return " ".join(map(str, header)) + "\n" + rows


class Pins(unittest.TestCase):
    def test_prior_board_and_protocol(self):
        identity = native.pins()
        self.assertEqual(identity["stream20.cpp"], native.PRIOR)
        self.assertEqual(identity["native20.py"], native.BUILDER)
        self.assertEqual(identity["EXPERIMENT-B14.21.md"], native.PLAN)
        for name, data in native.sources().items():
            self.assertEqual(identity[name], native.sha(data))
        with patch.object(native, "PRIOR", "0" * 64), self.assertRaises(ValueError):
            native.sources()
        with patch.object(native, "PLAN", "0" * 64), self.assertRaises(ValueError):
            native.pins()


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class Native(unittest.TestCase):
    exe: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.exe = cls.enterClassContext(native.build())

    def test_lease_boundaries_and_hidden_change_on_both_boards(self):
        self.assertEqual(native.invoke(self.exe, "SELFTEST\n"), "OK\n")

    def test_fault_records_and_rotated_slots(self):
        for stage, delay in enumerate((0, 650000000, 400000000, 0, 0)):
            with self.subTest(stage=stage):
                header = (
                    *HEADER[:6],
                    stage % 2,
                    *HEADER[7:9],
                    2 if stage else 0,
                    stage,
                    delay,
                )
                output = native.invoke(self.exe, request(header))
                lines = [line.split() for line in output.splitlines()]
                count = 2 if stage < 3 else 1
                self.assertEqual([v[0] for v in lines[:count]], ["P"] * count)
                self.assertEqual(lines[0][-1], "ok")
                if count == 2:
                    self.assertEqual(lines[1][-1], "revoked")
                if stage:
                    x = lines[count]
                    self.assertEqual(x[:3], ["X", "2", str(stage)])
                    wake, before, after, stop = map(int, x[3:])
                    self.assertGreaterEqual(wake, 3040000)
                    self.assertGreaterEqual(stop, wake)
                    if stage < 3:
                        self.assertEqual(x[3:6], lines[1][3:6])
                    if stage == 1:
                        self.assertGreaterEqual(stop - wake, delay)
                        self.assertLessEqual(stop, before)
                    if stage == 2:
                        self.assertGreaterEqual(stop - after, delay)
                        self.assertLessEqual(stop, int(lines[1][6]))
                    if stage == 3:
                        self.assertEqual((before, after), (0, 0))
                    if stage == 4:
                        self.assertTrue(wake <= before <= after <= stop)
                seen = [0, 0, 0]
                for a in lines[count + int(bool(stage)) : -3]:
                    self.assertEqual((a[0], len(a)), ("A", 17))
                    reader, slot, due = map(int, a[1:4])
                    phase = (header[8] + reader * header[5] // 3) % header[5]
                    self.assertEqual(due, phase + slot * header[5])
                    self.assertLess(due, header[2] * 100)
                    if a[10] != "ok":
                        self.assertEqual(a[11:], ["0"] * 6)
                    seen[reader] += 1
                for i, f in enumerate(lines[-3:]):
                    self.assertEqual(f[:3], ["F", str(i), str(seen[i])])

    def test_malformed_input_including_unreached_suffix(self):
        for invalid in (
            "SELFTEST",
            "SELFTEST\n\n",
            request(HEADER) + ROWS,
            request(HEADER)[:-1],
            request((*HEADER[:9], 2, 3, 0), ROWS.replace("30400", "10400")),
            *(
                request((*HEADER[:i], value, *HEADER[i + 1 :]))
                for i, value in (
                    (0, 10001),
                    (1, 120000),
                    (2, 500000000),
                    (3, 2),
                    (4, 4),
                    (5, -1),
                    (6, 2),
                    (7, 5000001),
                    (8, 2000000),
                    (9, 2),
                    (10, 1),
                    (11, 400000000),
                )
            ),
            *(
                request((*HEADER[:9], *fault))
                for fault in (
                    (1, 3, 0),
                    (3, 4, 0),
                    (2, 5, 0),
                    (2, 1, 0),
                    (2, 2, 400000001),
                    (2, 4, 650000000),
                )
            ),
            request((*HEADER[:3], 200, *HEADER[4:9], 2, 4, 0)),
        ):
            with self.subTest(wire=invalid[:64]), self.assertRaises(ValueError):
                native.invoke(self.exe, invalid)
