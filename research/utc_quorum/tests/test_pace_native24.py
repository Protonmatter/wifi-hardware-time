"""B14.24B. Isolated policy and pacing checks on generated data only."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from tests.test_pace_native23 import wire as old_wire
from verification import pace_native23 as prior, pace_native24 as native

WARM = "1000 0 0 1110000 1"
RECENT = "5000000 5000000 5000000 1610000 1"


def wire(
    rows: tuple[str, ...] = (WARM,),
    *,
    policy: int = 1,
    extra: tuple[int, int] = (0, 0),
    first: int = 2,
    count: int = 1,
    end: int = 7_000_000,
    stall: tuple[int, int] = (0, 0),
    real: int = 0,
) -> str:
    base = old_wire(rows, first=first, count=count, end=end, stall=stall, real=real)
    return base.replace("\n", f" {policy} {extra[0]} {extra[1]}\n", 1)


class Pins(unittest.TestCase):
    def test_sources(self) -> None:
        pins = native.pins()
        for name, data in native.sources().items():
            self.assertEqual(pins[name], native.sha(data))
        for attr in ("PACE", "PLAN"):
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
            wire(policy=2),
            wire(first=0),
            wire(count=0),
            wire(first=14, count=2),
            wire(count=1201, end=610_000_000),
            wire(stall=(1, 0)),
            wire(stall=(2, 10)),
            wire(stall=(1, 6_000_001)),
            wire(extra=(0, 1)),
            wire(extra=(1, 1)),  # Warm history is fixed.
            wire(extra=(2, 1)),
            wire((RECENT,), extra=(1, 0)),
            wire((RECENT,), extra=(1, 6_000_001)),
            wire(("5300001 0 0 1 1",), extra=(1, 1)),
            wire(("5000000 0 0 0 0",), extra=(1, 1)),
            wire(("30300000 0 0 1 1",), first=52, end=32_000_000, extra=(1, 1)),
            base.replace("0 2 ", "00 2 "),
            base.replace("L22", "B22"),
            base.replace(" 16 14", " 15 14"),
            base.replace(" 500 16", " 100 16"),
            base.replace(" 250000 ", " 249999 "),
            base.replace(" 4800000 ", " 5000000 "),
            base.replace("\n500000\n", "\n499999\n"),
            base[:-1],
            base + "\n",
        ):
            with self.subTest(bad=bad[:80]), self.assertRaises(ValueError):
                native.invoke(self.exe, bad)

    def test_omitted_validation_overflow(self) -> None:
        limit = 2**63 - 1
        start, end = limit - 37_000_000, limit - 5_000_000
        lo, q = limit - 30_000_000, limit - 5_900_000
        grid = range(start, end, 500_000)
        for policy in (0, 1):
            request = (
                f"0 54 1 0 0 {policy} 1 6000000\n"
                f"L22 {start} {end} 1 4800000 250000 500 16 {len(grid)}\n"
                f"{q} {lo} {lo} 1 1\n" + "".join(f"{x}\n" for x in grid)
            )
            with self.assertRaises(ValueError):
                native.invoke(self.exe, request)
            self.assertEqual(
                self.read(request.replace(" 6000000\n", " 1\n"))[-2][12], "unverified"
            )

    def test_wait_virtual_matches_prior(self) -> None:
        with prior.build() as exe:
            for request in (
                old_wire(),
                old_wire((WARM, RECENT, "5300000 0 0 0 0")),
                old_wire((WARM, "5050000 5000000 5000000 1 1")),
                old_wire((WARM, "5049999 5000000 5000000 1 1")),
                old_wire(first=1, count=40, end=20_000_000, stall=(2, 6_000_000)),
            ):
                expected = prior.invoke(exe, request).splitlines()
                rows = self.read(request.replace("\n", " 0 0 0\n", 1))
                self.assertEqual(rows[0][-1], "0")
                rows[0] = ["P23", *rows[0][1:-1]]
                actual = [" ".join(r[:18] if r[0] == "E" else r) for r in rows]
                self.assertEqual(actual, expected)

    def test_strict_modeled_completion_and_deadline(self) -> None:
        # R + 25 ms + 5 ms = C. A positive cannot act at equality.
        for offset in (-1, 0, 1):
            ready = self.read(wire((WARM, RECENT), extra=(2, 50_000 + offset)))[-2]
            self.assertEqual(ready[18:], ["3" if offset < 0 else "1", "5300000"])
            self.assertEqual(ready[7], ready[19])
            wait = self.read(
                wire((WARM, RECENT), policy=0, extra=(2, 249_999 + offset))
            )[-2]
            self.assertEqual(wait[18:], ["3", "5300000"])
            self.assertEqual(wait[12], "ok")
            self.assertEqual(
                [int(wait[k]) for k in (6, 7, 17)], [5_500_000 + offset] * 3
            )

    def test_hole_conflict_and_serialized_backlog(self) -> None:
        # A delayed contradictory middle word must not mask a newer ready word.
        rows = (WARM, "4000000 4000000 4000000 1 1", RECENT, "5300001 0 0 0 0")
        ready, wait = (
            self.read(wire(rows, policy=p, count=2, extra=(2, 3_000_000)))
            for p in (1, 0)
        )
        self.assertEqual(ready[-3][18], "5")
        self.assertEqual(ready[-3][12:15], self.read(wire((WARM, RECENT)))[-2][12:15])
        self.assertEqual(wait[-3][18], "7")
        self.assertEqual(wait[-3][12], "contradiction")
        self.assertEqual(wait[-3][6:8], ["7250001", "7250001"])
        self.assertEqual(wait[-4], ["Q", "4", "7250001"])
        self.assertEqual(wait[-2][4], "7250001")
        self.assertEqual(ready[-4], ["Q", "4", "5300001"])
        for trial in (ready, wait):
            self.assertEqual(trial[-2][12], "unsupported")
            self.assertEqual(trial[-2][18], "0")

    def test_epoch_expiry_reset_and_tail(self) -> None:
        for p in (0, 1):
            for q in (5_299_999, 5_300_000, 5_300_001):
                row = self.read(wire((WARM, f"{q} 0 0 0 0"), policy=p))[-2]
                self.assertEqual(row[12], "ok" if q > 5_300_000 else "unsupported")
            for low in (300_000, 300_001):
                row = self.read(
                    wire(
                        (f"400000 {low} {low} 1 1",), first=52, end=32_000_000, policy=p
                    )
                )[-2]
                self.assertEqual(row[12], "wide" if low > 300_000 else "unsupported")
            reset = ("500000 0 0 0 0", "600000 500001 500001 1 1")
            self.assertEqual(self.read(wire(reset, policy=p))[-2][12], "unsupported")
            tail = self.read(wire(policy=p, end=5_500_000))[-2]
            self.assertEqual((tail[12], tail[6], tail[18]), ("tail", "0", "0"))
        pending = self.read(wire(("5000000 0 0 1 1",), extra=(1, 50_000)))[-2]
        self.assertEqual(pending[12], "unverified")

    def test_pressure_recovery_and_long_range(self) -> None:
        for p in (0, 1):
            trial = self.read(
                wire(
                    first=1, count=1200, end=610_000_000, stall=(2, 6_000_000), policy=p
                )
            )
            self.assertEqual(trial[-1], ["S", "10", "4"])
            rows = [r for r in trial if r[0] == "E"]
            self.assertEqual(len(rows), 1200)
            self.assertEqual(
                [int(r[1]) for r in rows if r[15] == "0"], list(range(7, 14))
            )
            for row in rows[6:13]:
                self.assertEqual(row[15:18], ["0", "0", "0"])
            self.assertEqual(rows[13][17], rows[13][4])

    def test_short_paced_control(self) -> None:
        # Check ordering and selection only. Host dispatch may itself be late.
        for p in (0, 1):
            trial = self.read(wire((WARM, RECENT), count=3, real=1, policy=p))
            hz = "10000000" if os.name == "nt" else "1000000000"
            self.assertEqual(trial[0], ["P24", hz, "2", "3", "1", str(p)])
            self.assertEqual(trial[1][:2], ["Q", "2"])
            due = int(trial[1][2]) + 250_000
            self.assertEqual(len(trial), 6)
            for row in trial[2:-1]:
                marks = [int(row[k]) for k in (2, 3, 4, 19, 7, 8, 10, 16, 17)]
                self.assertEqual(marks, sorted(marks))
                cut = marks[0] + 4_800_000
                self.assertGreaterEqual(marks[2], cut)
                self.assertGreaterEqual(int(row[7]), int(row[6]))
                self.assertEqual(row[18], "3" if p == 0 or due < cut else "1")
                self.assertEqual(row[12], "ok")
