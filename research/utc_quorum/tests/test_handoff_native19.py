"""B14.19A native board checks. Only fabricated, process-local inputs."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest

from clock_observer import board19 as audit, validation18 as ref
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from verification.native19 import build, invoke


def generated(i: int) -> Event:
    lo = 10000 + i * 10000380
    return Event(
        lo + 400,
        Point(lo, lo + 200, 10000 + i * 1000038, 50000 + i * 1000000),
    )


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 compiler unavailable"
)
class NativeHandoff(unittest.TestCase):
    image: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.image = cls.enterClassContext(build())

    def replay(self, s: ref.Stream, mode: int = 0) -> list[audit.Attempt]:
        raw = invoke(self.image, audit.request(s, mode))
        attempts, pieces = audit.parse(s, raw)
        audit.validate(s, attempts, pieces)
        return attempts

    def test_cross_thread_replacement_expiry_and_identity(self) -> None:
        self.assertEqual(invoke(self.image, audit.SELFTEST), "OK\n")

    def test_native_reader_competes_for_same_lock(self) -> None:
        s = ref.Stream(0, 700000000, tuple(generated(i) for i in range(64)))
        attempts = self.replay(s, 1)
        self.assertEqual([a.gen for a in attempts], list(range(1, 65)))
        # A contention rate is not deterministic. The lock-held test above
        # independently requires both an actual busy lookup and busy validation.
        self.assertLessEqual({a.status for a in attempts}, {"ok", "busy", "expired"})

    def test_suffix_when_first_expiry_precedes_visibility(self) -> None:
        # Exactly one historical tick remains, so even zero elapsed time
        # loses the first anchor at the post-install ordering tick.
        s = ref.Stream(0, 60000000, (generated(0), Event(30009999, generated(2).p)))
        a, b = self.replay(s)
        self.assertEqual((a.status, b.status, b.suffix), ("ok", "ok", 1))
        self.assertLess(b.event, b.cutoff)

    def test_denials_preserve_roster_and_recovery_epoch(self) -> None:
        events = (
            generated(0),
            Event(5000000, None),
            Event(10020000, Point(10000000, 10020000, 500, 100)),
            Event(50000000, Point(20000000, 20000200, 20, 10)),
            generated(6),
        )
        attempts = self.replay(ref.Stream(0, 100000000, events))
        self.assertEqual(
            [a.status for a in attempts], ["ok", "revoked", "wide", "stale", "ok"]
        )
        self.assertEqual([a.epoch for a in attempts], [1, 0, 2, 0, 3])
        for a in attempts[1:-1]:
            self.assertEqual((a.suffix, a.lo, a.hi, a.cutoff), (0, 0, 0, 0))

    def test_paced_terminal_tie_and_full_width_words(self) -> None:
        word = 2**64 - 1
        e = Event(100, Point(10, 100, word, word))
        self.assertEqual(self.replay(ref.Stream(0, 101, (e,)), 2)[0].status, "ended")
        self.assertGreater(self.replay(ref.Stream(0, 50000000, (e,)))[0].hi, word)

    def test_malformed_or_contradictory_returns_no_partial_result(self) -> None:
        header = "1 0 50000000 0\n"
        row = "100 10 50 1 2\n"
        for raw in (
            "",
            header,
            header + row + row,
            header + row + "\x1a",
            header + "100 10 001 1 2\n",
            header + "100 10 50 1 -1\n",
            header + "100 10 50 1 18446744073709551616\n",
            header + "100 10 101 1 2\n",
            "1 0 50000000 4\n" + row,
            "1 0 50000000 3\n" + row,
            "101 0 50000000 2\n" + row,
            "2 0 50000000 0\n" + row + "100 0 0 0 0\n",
            "2 0 50000000 0\n" + row + "10000000 50 60 2 3\n",
            "2 0 50000000 0\n" + row + "10000000 9999900 10000000 2 3\n",
            f"1 0 {ref.LIMIT} 0\n" + f"{ref.LIMIT-1} {ref.LIMIT-1} {ref.LIMIT-1} 1 1\n",
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                invoke(self.image, raw)
