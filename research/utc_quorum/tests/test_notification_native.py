"""Native queue parity and notification controls, with no device operations."""

from __future__ import annotations

from contextlib import ExitStack
import os
import unittest

from clock_observer import station_handoff as h, notification as n
from verification import (
    handoff_controls as cases,
    native_handoff as old,
    native_notification as native,
)


@unittest.skipUnless(old.compiler(), "requires a C++17 compiler")
class QueueTests(unittest.TestCase):
    worker: native.Worker

    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        cls.worker = stack.enter_context(native.build())

    def test_parity_and_only_supported_modes(self):
        self.assertEqual(cases.controls(self.worker)["traces"], 4312)
        self.assertEqual(native.arms(), n.ARMS if os.name == "nt" else n.ARMS[:2])

    def test_mixed_tickets(self):
        a = cases.sample()
        reject = (a[0], h.Event(h.CANCEL, 1100, 11, 1))
        trials = [
            a,
            a[:1],
            a[:5],
            reject,
            (*reject, a[1]),
            a * 3,
            cases.sample(True),
        ] * 130
        for archive in (True, False):
            self.worker.verify(
                trials, [h.decide(t, archive=archive) for t in trials], archive
            )

    def test_disagreement(self):
        with self.assertRaises(ArithmeticError):
            self.worker.verify([cases.sample()], [h.Result("late", False)], False)

    def test_refuse_wire_errors(self):
        for msg in [
            b"",
            b"1\n33",
            b"1\n1 999 0 1 1 1 1 1 1\n",
            b"1\n" + old.serialize(cases.sample()) + b"1\n",
        ]:
            with self.assertRaises(ValueError):
                self.worker.invoke("synthetic", msg)
        with self.assertRaises(ValueError):
            self.worker.invoke("live", b"")

    def test_smoke(self):
        if os.name == "nt":
            rows, hz = self.worker.measure(smoke=True)
            self.assertGreater(hz, 0)
            self.assertEqual(len(rows), 288)
            n.analyze(rows, smoke=True)
        else:
            with self.assertRaises(OSError):
                self.worker.measure(smoke=True)
