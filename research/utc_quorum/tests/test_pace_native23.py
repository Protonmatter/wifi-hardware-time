"""B14.23B isolated worker controls. No archive or live source."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from verification import pace_native23 as native


def wire(
    rows: tuple[str, ...] = ("1000 0 0 1110000 1",),
    *,
    first: int = 2,
    count: int = 1,
    end: int = 7_000_000,
    lag: int = 4_800_000,
    stall: tuple[int, int] = (0, 0),
    real: int = 0,
) -> str:
    targets = range(0, end, 500_000)
    return (
        "\n".join(
            [
                f"{real} {first} {count} {stall[0]} {stall[1]}",
                f"L22 0 {end} {len(rows)} {lag} 250000 500 16 {len(targets)}",
                *rows,
                *map(str, targets),
            ]
        )
        + "\n"
    )


class Pins(unittest.TestCase):
    def test_sources(self) -> None:
        pins = native.pins()
        for name, data in native.sources().items():
            self.assertEqual(pins[name], native.sha(data))
        for attr in ("LABEL", "PLAN"):
            with patch.object(native, attr, "0" * 64), self.assertRaises(ValueError):
                native.pins()


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class Native(unittest.TestCase):
    exe: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.exe = cls.enterClassContext(native.build())

    def read(self, request: str) -> list[list[str]]:
        return [r.split() for r in native.invoke(self.exe, request).splitlines()]

    def test_malformed(self) -> None:
        base = wire()
        for bad in (
            wire(real=2),
            wire(count=0),
            wire(first=0),
            wire(first=14, count=2),
            wire(count=121, end=70_000_000),
            wire(lag=4_900_000),
            wire(stall=(1, 0)),
            wire(stall=(2, 10)),
            wire(stall=(0, 1)),
            wire(stall=(1, 6_000_001)),
            base.replace("0 2 ", "00 2 "),
            base.replace("0 2 ", "0 -2 "),
            base.replace("0 2 ", "0\x00 2 "),
            base.replace("L22", "B22"),
            base.replace(" 16 14", " 15 14"),
            base.replace(" 500 16", " 100 16"),
            base.replace(" 250000 ", " 249999 "),
            base.replace("\n500000\n", "\n499999\n"),
            base.replace("7000000", "7000001"),
            base[:-1],
            base + "\n",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                native.invoke(self.exe, bad)

    def test_reset_frontier_and_no_future_word(self) -> None:
        prior = "1000 0 0 1110000 1"
        cut = 5_300_000
        for q in (cut - 1, cut, cut + 1, 5_500_000):
            t = self.read(wire((prior, f"{q} 0 0 0 0")))
            self.assertEqual(t[0], ["P23", "10000000", "2", "1", "1"])
            self.assertEqual(t[-2][4], str(cut))
            if q <= cut:
                self.assertEqual(t[1], ["Q", "2", str(q)])
                self.assertEqual(t[-2][5:7], ["2", "0"])
                self.assertEqual(t[-2][12:15], ["unsupported", "0", "0"])
            else:
                self.assertEqual(t, self.read(wire()))
                self.assertEqual(t[-2][12], "ok")
        at_d = wire((prior, "5500000 0 0 0 0"), lag=5_000_000)
        self.assertEqual(self.read(at_d)[-2][12], "unsupported")
        for q in (cut - 250_000, cut + 1):
            changed = [
                self.read(wire((prior, f"{q} 5000000 5000000 {word} 1")))
                for word in (1, 1_610_000)
            ]
            self.assertEqual(changed[0], changed[1])
            self.assertEqual(changed[0][-2][12], "ok")
            self.assertEqual(changed[0][-2][6], "251001")
        eligible = wire((prior, "5049999 5000000 5000000 1 1"))
        self.assertEqual(self.read(eligible)[-2][12], "contradiction")
        self.assertEqual(self.read(eligible)[-2][6], str(cut))

    def test_epoch_expiry_boundaries_and_hard_tail(self) -> None:
        unseen = self.read(wire(("5300001 0 0 1 1",)))
        self.assertEqual(unseen[-2][12], "unsupported")
        unready = self.read(wire(("5050000 0 0 1 1",)))
        self.assertEqual(unready[-2][12], "unverified")
        for low in (0, 1):
            t = self.read(
                wire(
                    (f"1000 {low} {low} 1 1",), first=51, lag=5_000_000, end=32_000_000
                )
            )
            self.assertEqual(t[-2][12], "wide" if low else "unsupported")
        for end in (5_500_001, 5_500_000, 5_499_999, 5_100_000):
            row = self.read(wire(end=end))[-2]
            self.assertEqual(row[12], "ok" if end > 5_500_000 else "tail")
            self.assertEqual(int(row[4]), min(end, 5_300_000))
            if row[12] == "tail":
                self.assertEqual(row[6], "0")

    def test_deterministic_stall_and_recovery(self) -> None:
        run = self.read(wire(first=1, count=25, end=20_000_000, stall=(2, 6_000_000)))
        clean = self.read(wire(first=1, count=25, end=20_000_000))
        self.assertEqual(run[-1], ["S", "10", "4"])
        self.assertEqual(clean[-1], ["S", "10", "1"])
        rows = [r for r in run if r[0] == "E"]
        self.assertEqual([int(r[1]) for r in rows if r[15] == "0"], list(range(7, 14)))
        self.assertEqual(
            [r[12:15] for r in rows], [r[12:15] for r in clean if r[0] == "E"]
        )
        self.assertEqual(int(rows[1][17]) - int(rows[1][16]), 6_000_000)
        self.assertEqual(rows[13][17], rows[13][4])
        for r in rows[6:13]:
            self.assertEqual(r[15:], ["0", "0", "0"])

    def test_short_paced_control(self) -> None:
        # Do not assert host-specific service rates, jitter or loss.
        rows = ("1000 0 0 1110000 1", "4999999 4500000 4500000 1560000 1")
        run = self.read(
            wire(rows, first=1, count=3, lag=4_950_000, real=1, stall=(1, 100_000))
        )
        self.assertEqual(run[0][1], "10000000" if os.name == "nt" else "1000000000")
        self.assertEqual([int(r[1]) for r in run if r[0] == "Q"], [1, 2])
        self.assertEqual([int(r[1]) for r in run if r[0] == "E"], [1, 2, 3])
        for r in run:
            if r[0] != "E":
                continue
            marks = [int(r[k]) for k in (2, 3, 4, 7, 8, 10, 16, 17)]
            self.assertEqual(marks, sorted(marks))
            self.assertGreaterEqual(int(r[4]), int(r[2]) + 4_950_000)
            self.assertGreaterEqual(int(r[7]), int(r[6]))
            self.assertEqual(r[12], "ok")
        self.assertGreaterEqual(int(run[-4][17]) - int(run[-4][16]), 100_000)
