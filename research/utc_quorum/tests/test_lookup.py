"""B11 projection, publication, and replacement controls."""

import ctypes as ct
from dataclasses import replace
from fractions import Fraction
import os
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from clock_observer import lookup as l
from clock_observer.model import NS, Model, SCALE
from tests.test_clock_observer import row
from verification import native_lookup as n


class Publication(unittest.TestCase):
    def setUp(self):
        model = Model()
        model.push(row(0))
        self.r = row(1)
        self.point = model.push(self.r)
        self.e = self.r.available + 100
        self.board = l.Board("period")
        self.board.publish(self.r, self.point, lambda: self.e)

    def test_identity_and_lifetime(self):
        snap, why = self.board.acquire("period", 1, self.e)
        self.assertEqual(why, "ok")
        self.assertEqual(
            l.python_value(snap, self.e),
            (self.r.best[2] + self.e - self.r.q2 // 2) * SCALE,
        )
        self.assertEqual(self.board.acquire("period", 1, self.e - 1)[1], "unpublished")
        self.assertEqual(self.board.acquire("other", 1, self.e)[1], "generation")
        self.assertEqual(self.board.acquire("period", 2, self.e)[1], "generation")
        self.assertEqual(self.board.finish(snap, self.point.expiry_ns), "expired")
        self.board.revoke()
        self.assertEqual(self.board.finish(snap, self.e), "replaced")
        self.assertEqual(self.board.acquire("period", 1, self.e)[1], "unavailable")

    def test_stall_tombstone(self):
        with self.board.lock:
            self.assertEqual(self.board.acquire("period", 1, self.e)[1], "busy")
        self.board.publish(
            row(2), replace(self.point, slot=2, state="anchor"), lambda: 2 * NS
        )
        self.assertEqual(self.board.acquire("period", 2, 2 * NS)[1], "invalid")

    def test_prevent_old_writer(self):
        with self.assertRaises(ValueError):
            self.board.publish(self.r, self.point, lambda: self.e + 1)

    def test_invalidation_during_native_call(self):
        from unittest.mock import Mock

        def interrupted(*args):
            self.board.revoke()
            return 0

        helper = Mock()
        helper.project.side_effect = interrupted
        result = l.lookup(
            self.board, "period", 1, self.e, "native", helper, lambda: self.e
        )
        self.assertEqual(result["state"], "replaced")
        self.assertIsNone(result["wall_fs"])

    def test_expiry_during_return(self):
        stamps = iter([self.e, self.point.expiry_ns - 100, self.point.expiry_ns])
        result = l.lookup(
            self.board, "period", 1, self.e, "python", None, lambda: next(stamps)
        )
        self.assertEqual(result["state"], "expired")
        self.assertIsNone(result["wall_fs"])


@unittest.skipUnless(
    os.name == "nt" and os.environ.get("WIFI_TIME_NATIVE_CC"), "MSVC required"
)
class Native(unittest.TestCase):
    def test_arithmetic(self):
        with TemporaryDirectory() as d:
            native, _ = n.build(Path(d) / "native")
            try:
                rng = Random(61811)
                word = ct.c_uint64()
                for k in range(4096):
                    a = rng.randrange(10**14) * 100
                    b = a + 100 * rng.randrange(0, 40)
                    e = b + 100 * rng.randrange(0, 9_999_900)
                    nominal = 10_000_000
                    adjusted = nominal + rng.randrange(-20000, 20001)
                    self.assertTrue(
                        native.delta(e, a, b, nominal, adjusted, ct.byref(word))
                    )
                    self.assertEqual(
                        word.value,
                        round(
                            Fraction((2 * e - a - b) * nominal * SCALE, 2 * adjusted)
                        ),
                    )
                for e in (100, 300):
                    self.assertTrue(native.delta(e, 0, 0, 1, 8_000_000, ct.byref(word)))
                    self.assertEqual(word.value, round(Fraction(e, 8)))
                for v in [
                    (100, 0, 0, 1, 0),
                    (1, 0, 0, 1, 1),
                    (0, 100, 100, 1, 1),
                    (NS, 0, 0, 1, 1),
                    (NS - 100, 0, 0, 10**9, 1),
                    (100, 0, 0, 2**64 - 1, 10**7),
                ]:
                    self.assertFalse(native.delta(*v, ct.byref(word)))
                self.assertFalse(native.delta(100, 0, 0, 1, 1, None))
            finally:
                native.close()
