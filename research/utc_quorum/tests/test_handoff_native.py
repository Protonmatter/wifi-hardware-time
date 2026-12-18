"""Real native thread and compiler with artificial events only."""

from __future__ import annotations

from contextlib import ExitStack
import unittest

from clock_observer import station_handoff as h
from verification import handoff_controls as cases, native_handoff as native


@unittest.skipUnless(native.compiler(), "C++17 compiler unavailable")
class NativeHandoff(unittest.TestCase):
    worker: native.Worker

    @classmethod
    def setUpClass(cls):
        context = ExitStack()
        cls.addClassCleanup(context.close)
        cls.worker = context.enter_context(native.build())

    def test_differential(self):
        stats = cases.controls(self.worker)
        self.assertGreater(stats["traces"], 4200)
        self.assertEqual(stats["archive_injection_successes"], 0)
        self.assertEqual(stats["categories"]["permutation"], 120)

    def test_pressure_then_new_isolated_case(self):
        full = cases.sample()
        traces = [full * 3, full, full[:1], full[:2], full] * 40
        self.worker.verify(traces, [h.decide(v) for v in traces], False)

    def test_trailing_fault_precedes_archive_denial(self):
        items = cases.sample()
        batch = [
            items + (h.Event(k, 2500, 11, 1),)
            for k in (h.LOSS, h.CANCEL, h.RESET, h.READ)
        ]
        self.worker.verify(
            batch,
            [h.Result(k, False) for k in ("loss", "cancel", "reset", "order")],
            True,
        )

    def test_wire_errors(self):
        valid = b"1\n" + native.serialize(cases.sample())
        for v in (
            b"",
            b"0\n",
            b"1\n33",
            b"1\n1 999 0 1 1 1 1 1 1\n",
            valid[:-5],
            valid + b"1\n",
            valid.replace(b"55000", b"99999999999999999999999"),
        ):
            with self.assertRaises(ValueError):
                self.worker.invoke("synthetic", v)

    def test_mismatch_fails(self):
        with self.assertRaises(ArithmeticError):
            self.worker.verify([cases.sample()], [h.Result("late", False)], False)

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            self.worker.invoke("live", b"")

    def test_benchmark_requires_a_successful_trace(self):
        with self.assertRaises(ArithmeticError):
            self.worker.benchmark(cases.sample()[:1], cases.sample())
