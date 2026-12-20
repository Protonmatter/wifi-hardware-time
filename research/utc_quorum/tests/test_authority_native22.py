"""B14.22A. Exercise both authority adapters and the bounded local notice script."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from verification import authority_native22 as native

HEADER = (3, 0, 200000, 1, 3, 2000000, 0, 5000000, 333333, 2, 3, 0, 1, 6)
ROWS = "10400 10000 10200 10000 50000 1\n30400 0 0 0 0 0\n60400 60000 60200 15000 55000 2\n"
PACKETS = "0 2\n5000000 3\n5000000 3\n5000000 2\n8000000 4\n9000000 3\n"


def request(
    header: tuple[int, ...] = HEADER, rows: str = ROWS, packets: str = PACKETS
) -> str:
    return " ".join(map(str, header)) + "\n" + rows + packets


class Pins(unittest.TestCase):
    def test_pinned_inputs(self) -> None:
        pins = native.pins()
        self.assertEqual(pins["native21.py"], native.BUILDER)
        self.assertEqual(pins["stream21.cpp"], native.PRIOR)
        self.assertEqual(pins["EXPERIMENT-B14.22.md"], native.PLAN)
        for name, data in native.sources().items():
            self.assertEqual(pins[name], native.sha(data))
        for key in ("PLAN", "BUILDER", "PRIOR"):
            with (
                self.subTest(key=key),
                patch.object(native, key, "0" * 64),
                self.assertRaises(ValueError),
            ):
                native.pins()


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class AuthorityNative(unittest.TestCase):
    exe: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.exe = cls.enterClassContext(native.build())

    def test_incarnation_replacement_replay_and_effect_races(self) -> None:
        self.assertEqual(native.invoke(self.exe, "SELFTEST\n"), "OK\n")

    def test_notifier_outlives_clock_loop(self) -> None:
        for board in (0, 1):
            for guarded in (0, 1):
                header = (*HEADER[:6], board, *HEADER[7:12], guarded, HEADER[13])
                with self.subTest(board=board, guarded=guarded):
                    wire = native.invoke(self.exe, request(header))
                    lines = [line.split() for line in wire.splitlines()]
                    self.assertEqual(lines[0][:2], ["P", "1"])
                    self.assertEqual(lines[1][:3], ["X", "2", "3"])
                    self.assertEqual(lines[1][4:6], ["0", "0"])
                    self.assertGreaterEqual(int(lines[1][6]), int(lines[1][3]))
                    # Independent of scheduler speed, the notification worker
                    # must deliver the entire script, including equal due times.
                    previous = 0
                    for i, (packet, result) in enumerate(
                        zip(PACKETS.splitlines(), (2, 3, 3, 3, 4, 4), strict=True), 1
                    ):
                        n = lines[i + 1]
                        self.assertEqual(n[:2], ["N", str(i)])
                        due, wake, before, after, token, value = map(int, n[2:])
                        self.assertEqual(f"{due} {token}", packet)
                        self.assertTrue(max(due, previous) <= wake <= before <= after)
                        self.assertEqual(value, result)
                        previous = after
                    counts = [0, 0, 0]
                    for a in lines[8:-3]:
                        self.assertEqual((a[0], len(a)), ("A", 20))
                        counts[int(a[1])] += 1
                        first, last, candidate = map(int, a[17:])
                        self.assertIn(candidate, (0, 1))
                        self.assertTrue(0 <= first <= last <= 4)
                        if not candidate:
                            self.assertEqual((first, last), (0, 0))
                        if a[10] == "ok":
                            self.assertEqual((candidate, a[11]), (1, "1"))
                            if guarded:
                                self.assertEqual((first, last), (2, 2))
                        else:
                            self.assertEqual(a[11:17], ["0"] * 6)
                        if a[10] == "authority":
                            self.assertTrue(
                                guarded and candidate and (first, last) != (2, 2)
                            )
                    for i, footer in enumerate(lines[-3:]):
                        self.assertEqual(footer[:3], ["F", str(i), str(counts[i])])

    def test_no_grant_and_no_producer_fault(self) -> None:
        wire = native.invoke(
            self.exe, request((*HEADER[:9], 0, 0, 0, 1, 0), packets="")
        )
        lines = [s.split() for s in wire.splitlines()]
        self.assertEqual(
            [v[8:] for v in lines[:3]], [["1", "ok"], ["0", "revoked"], ["2", "ok"]]
        )
        for a in lines[3:-3]:
            self.assertEqual(a[0], "A")
            self.assertNotEqual(a[10], "ok")
            self.assertEqual(a[11:19], ["0"] * 8)
            if int(a[19]):
                self.assertEqual(a[10], "authority")

    def test_malformed_script_including_unpublished_suffix(self) -> None:
        for wire in (
            "SELFTEST",
            "SELFTEST\n\n",
            request()[:-1],
            request() + "0 2\n",
            request((*HEADER[:12], 2, 6)),
            request((*HEADER[:13], 10001)),
            request((*HEADER[:13], 5)),
            request((*HEADER[:13], 7)),
            request(rows=ROWS.replace("50000 1", "50000 0")),
            request(rows=ROWS.replace("30400 0 0 0 0 0", "30400 0 0 0 0 1")),
            request(rows=ROWS.replace("55000 2", "55000 1")),
            request(rows=ROWS.replace("55000 2", "55000 -1")),
            *(
                request(packets=PACKETS.replace("9000000 3", bad))
                for bad in (
                    "0 3",
                    "20000000 3",
                    "9000000 1",
                    "9000000 6",
                    "1 -1",
                    "0 02",
                    "9000000 18446744073709551616",
                )
            ),
        ):
            with self.subTest(wire=wire[-60:]), self.assertRaises(ValueError):
                native.invoke(self.exe, wire)
