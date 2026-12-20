"""Offline B14.20A build, scheduling and publication controls."""

from __future__ import annotations
import os
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from verification import study20 as study


class Schedules(unittest.TestCase):
    def test_disturbance_is_not_a_different_clock(self):
        work = study.jobs({})
        self.assertEqual(
            list(work),
            ["steady-shared", "steady-pool", "disturbed-pool", "disturbed-shared"],
        )
        x, y = work["steady-shared"], work["disturbed-pool"]
        self.assertEqual((len(x.stream.events), len(y.stream.events)), (24, 17))
        self.assertEqual(y.stream.events[12].p, None)
        self.assertEqual([v.count(1) for v in work.values()], [2400] * 4)
        self.assertEqual(len({v.request() for v in work.values()}), 4)
        self.assertEqual(y.stream.events[-1], x.stream.events[-1])
        self.assertEqual(y.stall, 550000000)

    def test_no_winner_on_counts_alone(self):
        rows = {
            f"{k}-{p}": dict(
                scheduled=5,
                credited=4,
                gap_ns=99,
                ns={"scheduled_to_finish": {"p95": 50 + i}},
            )
            for k in study.PRIMARY
            for i, p in enumerate(study.POLICIES)
        }
        self.assertTrue(study.preference(rows)["shared"]["eligible"])
        rows["steady-shared"]["gap_ns"] = 100
        self.assertFalse(any(x["eligible"] for x in study.preference(rows).values()))
        rows["steady-pool"]["scheduled"] = 6
        with self.assertRaises(ValueError):
            study.preference(rows)

    def test_kernel_and_plan_in_identity(self):
        src = study.pins()
        for name in (
            "stream20.cpp",
            "EXPERIMENT-B14.20.md",
            "stream20.py",
            "ring20.hpp",
            "study20.py",
        ):
            self.assertEqual(len(src[name]), 64)
        with (
            patch.object(study.native.ingress19, "variant", return_value=b"unknown"),
            self.assertRaises(ValueError),
        ):
            study.pins()


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class Native(unittest.TestCase):
    exe: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.exe = cls.enterClassContext(study.native.build())

    def test_forced_publication_controls(self):
        self.assertTrue(study.controls(self.exe)["native"])

    def test_periodic_and_malformed(self):
        j = study.jobs({})["steady-shared"]
        for mode in (0, 1):
            s = study.Stream(0, 550000, j.stream.events[:1])
            job = study.audit.Job(s, 1, 2_000_000, mode, 0)
            raw = study.native.invoke(self.exe, job.request())
            result = study.audit.evaluate(job, raw)
            self.assertEqual(result["scheduled"], 83)
            self.assertEqual(result["attempted"] + result["missed"], 83)
        header, _, rows = job.request().partition("\n")
        for bad in (
            "SELFTEST",
            "SELFTEST\n\n",
            job.request() + rows,
            header + "\n",
            *(
                header.replace(field, mod, 1) + "\n" + rows
                for field, mod in (
                    (" 3 ", " 4 "),
                    (" 2000000 ", " -1 "),
                    (" 550000 ", " 99999999999999 "),
                    (" 1 0", " 2 0"),
                )
            ),
        ):
            with self.subTest(wire=bad[:45]), self.assertRaises(ValueError):
                study.native.invoke(self.exe, bad)
