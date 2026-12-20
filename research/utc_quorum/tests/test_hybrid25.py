"""Focused B14.25B functional, boundary and corruption tests."""

import os
from dataclasses import replace
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import hybrid25 as h, pace24
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream
from verification import hybrid25 as v, ledger25, native25, study20
from verification import pace_native24 as old


class Controls(unittest.TestCase):
    def test_modes_and_injections(self):
        t = v.cases()["pressure"]
        for kwargs in (
            dict(mode=True),
            dict(radius=0),
            dict(radius=501),
            dict(stride=3, extra=10),
            dict(extra=3),
            dict(stride=2),
            dict(first=0),
            dict(count=1201),
        ):
            with self.assertRaises(ValueError):
                replace(t, **kwargs)

    def test_schedule_and_counters(self):
        s = Stream(0, 72000 * h.queue.GRID, (Event(100, None),))
        jobs = v.schedule(dict.fromkeys(study20.HOURS, s))
        self.assertEqual((len(jobs), sum(t.count for t in jobs.values())), (30, 10080))
        self.assertEqual(
            [j.mode for j in jobs.values()][:9], [0, 1, 2, 1, 2, 0, 2, 0, 1]
        )
        self.assertEqual(len({j.request().splitlines()[0] for j in jobs.values()}), 15)

    def test_no_output_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x"
            p.write_bytes(b"old")
            with (
                patch("sys.argv", ["test", "--output", str(p), "--simulate"]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(v.main(), 2)
            self.assertEqual(p.read_bytes(), b"old")

    @unittest.skipUnless(os.name == "nt", "Windows-only local drive policy")
    def test_evidence_roots_protected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            with self.assertRaises(ValueError):
                ledger25.locations(p / "x", p / "trace", None, (p,))
            with self.assertRaises(ValueError):
                ledger25.locations(p / "x", p / "x", None)


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = cls.enterClassContext(native25.build("hybrid25"))

    def test_generated_controls(self):
        z = v.controls(self.exe)
        self.assertEqual(z["budget_before"]["hybrid"]["improved"], 1)
        self.assertEqual(z["budget_after"]["hybrid"]["credited"], 0)
        self.assertEqual(z["reset_at"]["hybrid"]["dispositions"], {"unsupported": 1})
        self.assertEqual(z["hidden"]["hybrid"]["hidden"], [2])
        self.assertEqual(z["tie_nominal"]["hybrid"]["refined"], 0)
        self.assertEqual(z["budget_at"]["hybrid"]["refined"], 1)

    def test_old_policies_match_unchanged_inputs(self):
        with old.build() as kernel:
            for name in (
                "pressure",
                "sink_tie",
                "tail",
                "just_ready",
                "reset_before",
                "future",
            ):
                t = v.cases()[name]
                for mode in (h.WAIT, h.READY):
                    t = replace(t, mode=mode, radius=500)
                    u = replace(t.base(), policy=mode)
                    prior = pace24.audit(u, old.invoke(kernel, u.request()))
                    now = v.examine(self.exe, t)
                    for key in (
                        "credited_ids",
                        "disposition",
                        "dropped",
                        "peak_waiting",
                        "peak_pending",
                    ):
                        self.assertEqual(
                            prior[key],
                            now["dispositions" if key == "disposition" else key],
                        )

    def test_holes_and_unavailable_payload(self):
        s = Stream(
            0,
            10000000,
            (
                Event(4600000, Point(10, 11, 1, 1)),
                Event(4700000, Point(100, 101, 10, 2)),
            ),
        )
        t = h.Trial(s, first=2, count=1, stride=2, extra=3000000)
        wire = native25.invoke(self.exe, t.request())
        self.assertEqual(wire.splitlines()[-2].split()[19], "2")
        self.assertEqual(h.audit(t, wire)["credited"], 1)
        changed = replace(
            t,
            stream=replace(
                s, events=(Event(4600000, Point(10, 11, 2**64 - 1, 1)), s.events[1])
            ),
        )
        self.assertEqual(native25.invoke(self.exe, changed.request()), wire)
        self.assertEqual(h.audit(changed, wire)["credited"], 0)

    def test_mutations_rejected(self):
        t = v.cases()["budget_at"]
        wire = native25.invoke(self.exe, t.request())
        for field in (
            1,
            2,
            4,
            5,
            6,
            7,
            8,
            9,
            10,
            11,
            13,
            14,
            15,
            16,
            17,
            18,
            19,
            20,
            22,
            23,
            24,
        ):
            rows = wire.splitlines()
            line = rows[-2].split()
            line[field] = str(int(line[field]) + 1)
            rows[-2] = " ".join(line)
            with self.subTest(field=field), self.assertRaises(ArithmeticError):
                h.audit(t, "\n".join(rows) + "\n")
        with self.assertRaises(ArithmeticError):
            h.audit(t, wire.replace("P25", "P24"))
        with self.assertRaises(ArithmeticError):
            h.audit(t, wire.replace("Q 2 ", "Q 3 "))

    def test_virtual_sweep_and_late_control(self):
        t = replace(v.cases()["pressure"], stride=1, extra=3000000, mode=h.WAIT)
        row = v.examine(self.exe, t)
        self.assertGreater(row["dispositions"]["late"], 0)
        self.assertEqual(sum(row["dispositions"].values()), 120)

    def test_paced_audit_requires_original_request(self):
        t = v.cases()["just_ready"]
        wire = native25.invoke(self.exe, t.request())
        paced = replace(t, real=True)
        with self.assertRaises(ArithmeticError):
            h.audit(paced, wire)
        with self.assertRaises(ArithmeticError):
            h.audit(paced, wire, request=t.request())

    def test_late_reset_is_invisible_to_a_buffered_label(self):
        # A positive sampled after x narrows a previously wide interval.
        # The worker knows receipt order, not a later reset's effective time.
        t = v.cases()["just_ready"]
        x = t.base().targets[0]
        e = t.stream.events[-1]
        newer = replace(e, p=Point(x + 899999, x + 900000, 140000, 2))
        history = (t.stream.events[0], newer)

        def score(events):
            return v.examine(
                self.exe, replace(t, stream=replace(t.stream, events=events))
            )

        without = score(history[:1])
        original = score(history)
        self.assertEqual(without["credited"], 0)
        self.assertEqual(original["credited"], 1)
        self.assertEqual(score(history + (Event(x + h.LENGTH + 1, None),)), original)
        self.assertEqual(score(history + (Event(x + h.LENGTH, None),))["credited"], 0)

    @unittest.skipUnless(os.name == "nt", "P25 paced Windows frequency")
    def test_recovery_requires_an_executed_stall(self):
        t = replace(v.cases()["pressure"], first=2, count=6, stall_id=5)
        paced = replace(t, real=True)
        lines = native25.invoke(self.exe, t.request()).splitlines()
        # Delay the reader until the fifth push has been rejected. Drain all
        # four queued records together and deliver the final ID on time.
        events = [s.split() for s in lines if s.startswith("E ")]
        stamp = events[4][10]
        for i, row in enumerate(events[:4]):
            row[9], row[11] = str(i + 1), str(i + 1)
            row[15:18] = [str(6 + i), stamp, stamp]
        events[4][9], events[4][11] = "5", "4"
        events[4][15:18] = ["0"] * 3
        last = events[5]
        last[9], last[11] = "10", "1"
        last[15:18] = ["11", last[10], last[10]]
        lines[-7:-1] = [" ".join(e) for e in events]
        lines[-1] = lines[-1].rsplit(" ", 1)[0] + " 4"
        wire = "\n".join(lines) + "\n"
        result = h.audit(paced, wire, request=paced.request())
        self.assertEqual(result["dropped"], [6])
        self.assertEqual(result["credited_ids"], [7])
        self.assertIsNone(result["next_after_stall"])
        served = v.examine(self.exe, v.cases()["pressure"])
        self.assertEqual(served["next_after_stall"], 53)

    def test_invalid_native_request(self):
        t = v.cases()["tail"]
        for wire in (
            t.request() + "0\n",
            t.request().replace("0 229 ", "0 0 ", 1),
            t.request().replace("0 0 2 0 0\n", "0 0 3 0 0\n", 1),
        ):
            with self.assertRaises(ValueError):
                native25.invoke(self.exe, wire)

    @unittest.skipUnless(os.name == "nt", "Windows evidence directory")
    def test_ledger_and_extra_file(self):
        t = v.cases()["budget_at"]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ledger"

            def collect(digest, recheck=lambda: None):
                return ledger25.collect(
                    self.exe,
                    path,
                    digest,
                    {"test": 1},
                    {"a": t.request()},
                    lambda k, w, req: h.audit(t, w, request=req),
                    recheck,
                )

            z = collect(None)
            with patch.object(native25, "invoke", side_effect=AssertionError):
                self.assertEqual(collect(z["manifest"]), z)
                with self.assertRaises(ValueError):
                    collect("0" * 64)
                (path / "other").write_bytes(b"extra")
                with self.assertRaises(ValueError):
                    collect(z["manifest"])
                (path / "other").unlink()
                calls = []

                def drift():
                    if calls:
                        (path / "a.txt").write_bytes(b"changed")
                    calls.append(1)

                with self.assertRaises(ValueError):
                    collect(z["manifest"], drift)
                self.assertEqual(len(calls), 2)
                with self.assertRaises(ValueError):
                    collect(z["manifest"])
