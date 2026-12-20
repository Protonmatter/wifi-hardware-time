"""Exercise the actual B14.23A generated transaction sink, including two workers."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import unittest

from clock_observer import commit23 as ref
from verification import commit23 as study, commit_native23 as native
from tests.test_commit23 import change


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

    def test_boundaries_rollback_and_timeout(self) -> None:
        data = self.results["boundary"]
        self.assertEqual(
            data["outcomes"],
            dict(committed=3, duplicate=1, expired=4, margin=1, crossed=1),
        )
        self.assertEqual(data["final"]["value"], 42 + 48 + 49)
        self.assertEqual(data["reply_at_or_after"], 1)
        self.assertEqual(data["release_at_or_after"], 0)
        self.assertEqual(data["ns"]["staged"]["max"], 300)
        self.assertEqual(data["ns"]["effect"]["max"], 0)
        self.assertEqual(
            self.results["expiry"]["outcomes"], dict(committed=1, expired=3)
        )

    def test_revoke_loss_replay_replacement_and_new_incarnation(self) -> None:
        unsafe = self.results["unsafe"]
        self.assertEqual((unsafe["unsafe"], unsafe["attempts"]), (1, 0))
        self.assertEqual(unsafe["final"]["value"], 42)
        loss = self.results["loss"]
        self.assertEqual(loss["after_hidden"], 1)
        self.assertEqual(
            loss["outcomes"], dict(committed=2, authority=1, incarnation=2)
        )
        self.assertEqual(loss["final"]["value"], 84)
        self.assertEqual(loss["trace"].count("foreign"), 2)
        grants = self.results["grants"]
        self.assertEqual(grants["outcomes"], dict(authority=3, committed=1, replaced=2))
        self.assertEqual(grants["trace"].count("ignored"), 3)

    def test_failed_enqueue_is_terminal(self) -> None:
        job = ref.Job(
            "sim",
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

    def test_joined_producer_with_and_without_invalidation(self) -> None:
        for invalidated in (True, False):
            ops = [
                ref.Op(0, 0, "frame", 1, 680000000),
                ref.Op(0, 0, "notice", 1, 2),
                ref.Op(0, 0, "put", 1, 1, 450000000),
            ]
            if invalidated:
                ops.append(ref.Op(0, 0, "invalidate"))
            ops.extend((ref.Op(0, 0, "stop"), ref.Op(1, 1000000, "take", 1)))
            job = ref.Job("timed", tuple(ops))
            data = ref.audit(job, native.invoke(self.exe, job.request()))
            self.assertEqual(data["final"]["stopped"], 1)
            if data["queued"].get("expired"):
                # A suspended host may resume after the real deadline.
                self.assertEqual(data["outcomes"], dict(absent=1))
            elif invalidated:
                self.assertEqual(data["outcomes"], dict(replaced=1))
            else:
                self.assertTrue(
                    set(data["outcomes"])
                    <= {"committed", "expired", "crossed", "margin"}
                )

    def test_contention_and_explicitly_blocked_notice(self) -> None:
        for kind in study.ORDER:
            job = study.timed(kind, 16)
            raw = native.invoke(self.exe, job.request())
            data = ref.audit(job, raw)
            self.assertEqual(sum(data["outcomes"].values()), 16)
            self.assertEqual(sum(data["queued"].values()), 16)
            self.assertEqual(
                data["outcomes"].get("committed", 0), data["final"]["count"]
            )
            if kind == "blocked":
                self.assertEqual(data["notifications"][0]["blocked"], 1)
                with self.assertRaises(ValueError):
                    ref.audit(job, change(raw, len(job.operations), "blocked", 0))
            if kind == "pressure":
                self.assertEqual(data["unsafe"], 0)

    def test_false_success_or_stale_token_fails_audit(self) -> None:
        for key, reason in (
            ("boundary", "crossed"),
            ("grants", "replaced"),
            ("loss", "incarnation"),
        ):
            job = study.fixtures()[key]
            raw = native.invoke(self.exe, job.request())
            i = self.results[key]["trace"].index(reason) + 1
            with self.assertRaises(ArithmeticError):
                ref.audit(job, change(raw, i, "result", "committed"))

    def test_reject_noncanonical_or_unbounded_script(self) -> None:
        good = "sim 1\n0 0 notice 1 2 0 0\n"
        for bad in (
            good + "\n",
            good[:-1],
            good.replace(" 2 ", " 02 "),
            good.replace(" 2 ", " -1 "),
            good.replace(" 2 ", " 1 "),
            good.replace("notice", "success"),
            good.replace("notice", "seal"),
            good.replace("sim", "blocked"),
            "sim 1\n0 0 put 1 2 0 0\n",
            "sim 1\n0 0 take 4097 0 0 0\n",
            "timed 1\n1 0 unsafe 1 0 0 0\n",
            "sim 1\n0 0 hold 0 0 0 99999999\n",
            "sim 2\n0 2 stop 0 0 0 0\n0 1 stop 0 0 0 0\n",
            "sim 1\n0 0 frame 1 0 0 0\n",
            "sim 0\n",
            "sim 10001\n",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                native.invoke(self.exe, bad)
