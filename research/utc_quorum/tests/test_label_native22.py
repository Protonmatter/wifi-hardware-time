"""Offline native wire and queue checks, no historical inputs or timed batches."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from verification import native22 as native


class Pins(unittest.TestCase):
    def test_sources(self) -> None:
        pins = native.pins()
        for name, data in native.sources().items():
            self.assertEqual(pins[name], native.sha(data))
        with (
            patch.object(native.native19, "KERNEL", "0" * 64),
            self.assertRaises(ValueError),
        ):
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

    def transcript(self, request: str) -> list[str]:
        return native.invoke(self.exe, request).splitlines()

    def test_serialized_reset_boundary(self):
        for prefix, n in [("", 2), ("10 1 3 8 1\n", 3), ("30 0 0 0 0\n", 3)]:
            for x in (38, 50, 51):
                wire = (
                    f"L22 0 200 {n} 40 0 500 3 2\n"
                    + prefix
                    + f"50 0 0 0 0\n70 {x} {x} 1001 1\n41\n51\n"
                )
                if x <= 50:
                    with self.assertRaises(ValueError):
                        self.transcript(wire)
                else:
                    self.assertIn("E 1 41 unsupported 0 0", self.transcript(wire))

    def test_release_before_admit_and_restart(self) -> None:
        lines = self.transcript(
            "L22 0 100 3 10 0 500 2 7\n"
            "4 1 1 0 1\n21 0 0 0 0\n23 22 22 1 1\n"
            "1\n1\n1\n11\n22\n90\n91\n"
        )
        self.assertEqual(
            lines[-8:],
            [
                "R 3 1",
                "E 1 1 ok -25000000 26000000",
                "E 2 1 ok -25000000 26000000",
                "E 4 11 unsupported 0 0",
                "E 5 22 ok -24000000 27000000",
                "E 6 90 tail 0 0",
                "E 7 91 tail 0 0",
                "S 6 1 2",
            ],
        )

    def test_no_future_support_before_receipt(self) -> None:
        lines = self.transcript("L22 0 12 1 0 1 500 1 3\n5 2 3 0 1\n4\n6\n7\n")
        self.assertIn("P 3 7 unverified 0 0 0 0 0 0 0 0", lines)
        self.assertEqual(
            lines[-4:],
            [
                "E 1 4 unsupported 0 0",
                "E 2 6 unverified 0 0",
                "E 3 7 ok -24600080 26500100",
                "S 3 0 1",
            ],
        )

    def test_high_words_and_strict_boundary(self) -> None:
        word = 2**64 - 1
        x = 23_700_000
        lines = self.transcript(
            f"L22 0 30000002 1 0 0 500 1 4\n1 0 0 {word} 1\n"
            f"{x-1}\n{x}\n29999999\n30000000\n"
        )
        lower = (word - 25) * 1_000_000 + (x - 1) * 99980
        upper = (word + 26) * 1_000_000 + (x - 1) * 100020
        self.assertEqual(
            lines[-5:],
            [
                f"E 1 {x-1} ok {lower} {upper}",
                f"E 2 {x} wide 0 0",
                "E 3 29999999 wide 0 0",
                "E 4 30000000 unsupported 0 0",
                "S 4 0 1",
            ],
        )
        self.assertTrue(any(s.startswith(f"P {x} 30000000 wide ") for s in lines))

    def test_negative_ages_and_contradiction(self) -> None:
        # Only the second observation is inconsistent. Its evidence must
        # expire even if an earlier issue discovered a contradiction.
        lines = self.transcript(
            "L22 0 30000200 3 20 0 500 2 3\n"
            "1 1 1 0 1\n101 101 101 5000 1\n201 201 201 20 1\n"
            "82\n30000080\n30000081\n"
        )
        self.assertEqual(lines[-4].split()[3:], ["contradiction", "0", "0"])
        self.assertEqual(lines[-3].split()[3:], ["contradiction", "0", "0"])
        self.assertEqual(lines[-2].split()[3:], ["wide", "0", "0"])
        cell = next(row for row in lines if row.startswith("P 82 "))
        self.assertEqual(cell.split()[3:8], ["contradiction", "1", "2", "2", "1"])
        self.assertEqual(int(cell.split()[8]), 4975 * 1_000_000 - 19 * 100020)

    def test_malformed_and_unrepresentable(self) -> None:
        valid = "L22 0 100 1 10 0 500 1 2\n4 1 1 0 1\n1\n2\n"
        for bad in (
            valid[:-1],
            valid + "\x1a",
            valid + "\n",
            valid.replace("4 ", "4\x00 "),
            valid.replace("4 ", "04 "),
            valid.replace("10 ", "-1 "),
            valid.replace("L22", "Z22"),
            valid.replace("1\n2\n", "3\n2\n"),
            valid.replace("1 1 0 1", "1 1 0 0"),
            valid.replace("4 ", "0 "),
            valid.replace("500 ", "0 "),
            valid.replace("500 1", "500 0"),
            valid.replace("4 1 1 0", f"4 1 1 {2**64}"),
            valid.replace("100 ", f"{2**63-1} "),
            "L22 0 100 17 0 0 500 2 0\n"
            + "".join(f"{i} {i} {i} 1 1\n" for i in range(17)),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.transcript(bad)
