"""Exercise the actual B14.24A generated transaction sink, including two workers."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest

from clock_observer import intent24 as ref
from verification import intent24 as study, intent_native24 as native
from tests.test_intent24 import change


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class NativeTransactions(unittest.TestCase):
    exe: Path
    results: dict

    @classmethod
    def setUpClass(cls) -> None:
        cls.exe = cls.enterClassContext(native.build())
        cls.results = study.controls(cls.exe)

    def test_all_phases(self) -> None:
        for phase, result in enumerate(
            ("pending", "rollback", "rollback", "committed", "committed"), 1
        ):
            on = self.results[f"phase-{phase}-on"]
            off = self.results[f"phase-{phase}-off"]
            self.assertEqual(on["forced"][0]["result"], result)
            self.assertEqual(off["forced"][0]["result"], "committed")
            self.assertEqual(off["pending_retained"], int(phase <= 3))
            self.assertEqual(on["pending_retained"], 0)
            self.assertEqual(on["signal_advances"], 1)
            self.assertEqual(on["applied"], 1)
            self.assertEqual(on["trace"][4], "pending" if phase <= 3 else "duplicate")
            self.assertEqual(
                on["trace"][-1], "authority" if phase <= 3 else "duplicate"
            )
            self.assertEqual(on["final"]["value"], 0 if phase <= 3 else 42)

    def test_combined_signal_and_expiry(self) -> None:
        for gap in (-200, -100, 0, 100):
            case = self.results[f"combined-{gap}"]
            self.assertEqual(
                case["forced"][0]["result"], "rollback" if gap == -200 else "both"
            )
            self.assertEqual(case["final"]["value"], 0)
        self.assertEqual(self.results["closing"]["outcomes"], dict(crossed=1))
        self.assertEqual(
            self.results["boundary"]["outcomes"],
            dict(committed=3, duplicate=1, expired=4, margin=1, crossed=1),
        )
        self.assertEqual(self.results["boundary"]["reply_at_or_after"], 1)
        self.assertEqual(
            self.results["expiry"]["outcomes"], dict(committed=1, expired=3)
        )

    def test_recovery_and_silent_loss(self) -> None:
        self.assertEqual(self.results["missing"]["after_hidden"], 1)
        self.assertEqual(
            self.results["loss"]["outcomes"],
            dict(committed=2, authority=1, incarnation=2),
        )
        stale = self.results["out-of-order"]
        self.assertEqual(stale["final"], dict(owner=2, grant=2, count=1, value=42))
        self.assertEqual(stale["trace"].count("foreign"), 2)
        self.assertEqual(stale["trace"].count("ignored"), 3)
        self.assertEqual(stale["signal_advances"], 1)
        self.assertEqual(stale["applied"], 1)
        self.assertEqual(
            self.results["grants"]["outcomes"],
            dict(authority=3, committed=1, replaced=2),
        )

    def test_intent_corruption(self) -> None:
        for phase in range(1, 6):
            job = study.fixtures()[f"phase-{phase}-on"]
            raw = native.invoke(self.exe, job.request())
            r = ref.parse(job, raw, False)[3]
            for key, value in (
                ("tail", r.tail + 1),
                ("publication", r.head),
                ("pub_start", r.pub_start + 1),
                ("result", "expired"),
                ("total", 99),
            ):
                with (
                    self.subTest(phase=phase, key=key),
                    self.assertRaises((ValueError, ArithmeticError)),
                ):
                    ref.audit(job, change(raw, 4, key, value))

    def test_short_generated_workers(self) -> None:
        for kind in study.ORDER:
            for guard in (False, True):
                job = study.timed(kind, guard, 16)
                raw = native.invoke(self.exe, job.request())
                result = ref.audit(job, raw)
                self.assertEqual(sum(result["outcomes"].values()), 16)
                self.assertEqual(sum(result["queued"].values()), 16)
                self.assertEqual(
                    result["workers"]["0" if kind == "solo" else "1"]["completed"], 32
                )
                if kind in ("consumer", "notifier"):
                    self.assertEqual(result["workers"]["2"]["completed"], 16)
                if kind == "blocked":
                    self.assertEqual(result["notifications"][0]["blocked"], 1)
                    self.assertNotEqual(
                        result["forced"][0]["result"],
                        "committed" if guard else "rollback",
                    )
                    with self.assertRaises(ValueError):
                        ref.audit(job, change(raw, len(job.operations), "blocked", 0))

    def test_failed_enqueue_is_terminal(self) -> None:
        job = ref.Job(
            "sim-on",
            (
                ref.Op(0, 0, "frame", 1, 6000),
                ref.Op(0, 100, "put", 1, 1, 200),
                ref.Op(0, 300, "notice", 1, 2),
                ref.Op(0, 400, "put", 2, 1, 5000),
                ref.Op(0, 500, "take", 2),
            ),
        )
        summary = ref.audit(job, native.invoke(self.exe, job.request()))
        self.assertEqual(summary["queued"], dict(authority=1, duplicate=1))
        self.assertEqual(summary["outcomes"], dict(absent=1))

    def test_reject_noncanonical_or_unbounded_script(self) -> None:
        good = "sim-on 1\n0 0 notice 1 2 0 0\n"
        for bad in (
            good + "\n",
            good[:-1],
            good.replace(" 2 ", " 02 "),
            good.replace(" 2 ", " -1 "),
            good.replace(" 2 ", " 1 "),
            good.replace("notice", "success"),
            good.replace("notice", "seal"),
            good.replace("sim-on", "blocked"),
            "sim-on 1\n0 0 fence 1 6 0 0\n",
            "timed-on 1\n1 0 fence 1 0 0 0\n",
            "sim-on 1\n0 0 put 1 2 0 0\n",
            "sim-on 1\n0 0 take 4097 0 0 0\n",
            "timed-on 1\n1 0 unsafe 1 0 0 0\n",
            "sim-on 1\n0 0 hold 0 0 0 99999999\n",
            "sim-on 2\n0 2 stop 0 0 0 0\n0 1 stop 0 0 0 0\n",
            "sim-on 1\n0 0 frame 1 0 0 0\n",
            "sim-on 0\n",
            "sim-on 10001\n",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                native.invoke(self.exe, bad)
