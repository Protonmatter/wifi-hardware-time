"""B14.18A native wire, arithmetic and admission tests. No clock publication."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest

from verification.application18 import build, invoke

MAX_TICK = 2**63 - 1
MAX_WORD = 2**64 - 1
TTL = 30_000_000


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 compiler unavailable"
)
class Native18(unittest.TestCase):
    image: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.image = cls.enterClassContext(build())

    def test_refuse_malformed_or_ambiguous_streams(self) -> None:
        header = "1 0 100 1 25\n"
        row = "10 0 5 1 1 0\n"
        good = header + row
        for wire in (
            "",
            header,
            row,
            "0 0 100 1 25\n",
            "10001 0 100 1 25\n" + row,
            "1 20 20 1 25\n" + row,
            "1 2 100 1 25\n" + row,
            "1 0 100 4 25\n" + row,
            "1 0 100 0 0\n" + row,
            "1 0 100 1 24\n" + row,
            "1 0 100 1 25 1\n" + row,
            header + "10 0 5 1 1\n",
            header + "10 0 5 1 1 0 0\n",
            header + "10 0 5 +1 1 0\n",
            header + "10 0 5 1 -1 0\n",
            header + "10 0 5 1 1 -2\n",
            header + "10 0 5 1 1 00\n",
            header + "10 0 5 1\x00 1 0\n",
            header + "9" * 400 + "\n",
            good + row,
            good + "\n",
            good + "\x1aignored\n",
            header + "10 6 5 1 1 0\n",
            header + "10 0 11 1 1 0\n",
            header + "100 0 5 1 1 0\n",
            "2 0 100 1 25\n" + row + "10 6 8 2 2 0\n",
            "2 0 100 1 25\n" + row + "20 5 8 2 2 0\n",
            "2 0 100 1 25\n" + row + "20 6 8 2 2 -1\n",
            "2 0 100 1 25\n" + row + "20 6 8 2 1 0\n",
            "2 0 100 1 25\n" + row + "20 6 8 8000 2 0\n",
        ):
            with self.subTest(wire=wire), self.assertRaises(ValueError):
                invoke(self.image, wire)

    def test_checked_word_and_time_limits(self) -> None:
        q = MAX_TICK - TTL
        header = f"1 0 {MAX_TICK} 1 25\n"
        good = f"{q} {q} {q} {MAX_WORD} {MAX_WORD} 0\n"
        output = invoke(self.image, header + good).splitlines()
        self.assertEqual(output[0], f"R 1 0 {q} 1")
        scale = 4_999_999_800 * 10**12
        self.assertEqual(
            list(map(int, output[1].split()[3:5])),
            [(MAX_WORD - 25) * scale, (MAX_WORD + 26) * scale],
        )
        for wire in (
            f"1 0 {MAX_TICK + 1} 1 25\n" + good,
            header + f"{q + 1} {q + 1} {q + 1} 1 1 0\n",
            header + f"{q} 0 0 0 0 {TTL + 1}\n",
            header + f"10 0 5 {MAX_WORD + 1} 1 0\n",
            header + f"10 0 5 1 {MAX_WORD + 1} 0\n",
            header + f"10 0 5 1 1 {MAX_WORD}\n",
        ):
            with self.subTest(wire=wire), self.assertRaises(ValueError):
                invoke(self.image, wire)

    def test_negative_endpoint_and_strict_equality(self) -> None:
        result = invoke(self.image, f"1 0 {TTL} 1 25\n0 0 0 0 1 0\n")
        piece = list(map(int, result.splitlines()[1].split()[1:]))
        self.assertLess(piece[2], 0)
        # The width is 51 us + 0.00004 us per tick. Exact ties fail.
        self.assertEqual(
            piece[-6:],
            [
                25_000 * (2 * cap - guard - 51)
                for cap in (100, 250, 500)
                for guard in (0, 1)
            ],
        )

    def test_capacity_without_silent_eviction(self) -> None:
        rows = [f"{10*i} {10*i} {10*i} {i} {i} 0\n" for i in range(1, 18)]
        ok = invoke(self.image, "16 0 200 1 25\n" + "".join(rows[:-1]))
        self.assertEqual(len(ok.splitlines()), 32)
        with self.assertRaises(ValueError):
            invoke(self.image, "17 0 200 1 25\n" + "".join(rows))

    def test_late_contradiction_cannot_poison_admitted_history(self) -> None:
        for delay in (10, 11):
            wire = (
                "3 0 100 1 25\n10 10 10 1 1 0\n"
                f"20 20 20 8000 2 {delay}\n30 30 30 3 3 0\n"
            )
            result = invoke(self.image, wire).splitlines()
            self.assertEqual(result[2], f"R 2 0 {20 + delay} 0")
            self.assertEqual(result[-1].split()[5:8], ["2", "1", "3"])

    def test_superseded_receipt_bridges_only_the_prefix_check(self) -> None:
        first = "0 0 0 100 100 0\n"
        bridge = "20000000 20000000 20000000 2000100 2000024 10000000\n"
        last = "30000000 30000000 30000000 3000100 2999986 0\n"
        header = "3 0 40000000 1 25\n"
        result = invoke(self.image, header + first + bridge + last)
        # The first anchor has expired and the second finishes exactly at Q.
        self.assertEqual(result.splitlines()[-1].split()[5:7], ["1", "3"])
        conflict = last.replace("3000100", "3500100")
        with self.assertRaises(ValueError):
            invoke(self.image, header + first + bridge + conflict)
        # Without a raw bridge, Q starts a new epoch and the conflict is gone.
        new_epoch = invoke(self.image, "2 0 40000000 1 25\n" + first + conflict)
        self.assertEqual(new_epoch.splitlines()[-1].split()[5:7], ["1", "2"])

    def test_serial_worker_charges_queue_even_on_revocation(self) -> None:
        wire = "3 0 10000 1 25\n1 1 1 1 1 -1\n2 0 0 0 0 -1\n3 3 3 1 1 -1\n"
        result = invoke(self.image, wire).splitlines()
        ready = 0
        for i in range(1, 4):
            label, idx, ns, mark, count = result[i - 1].split()
            self.assertEqual((label, int(idx)), ("R", i))
            self.assertGreaterEqual(int(ns), 0)
            ready = max(i, ready) + (int(ns) + 99) // 100 + 1
            self.assertEqual(int(mark), ready)
            self.assertEqual(int(count), int(i == 3 and ready < 10000))
