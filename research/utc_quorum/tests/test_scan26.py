"""B14.26B single-scan native, oracle and evidence controls."""

from dataclasses import replace
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import hybrid25 as old, pace23, recovery26, scan26 as ref
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream
from verification import hybrid25 as previous, ledger26, native25, native26
from verification import scan26 as trial


class PureSchedule(unittest.TestCase):
    def test_ideal_queue_ties_and_service_durations(self):
        cases = recovery26.ideal_controls()["cases"]
        self.assertEqual(len(cases), 18)
        for row in cases:
            if row["signed_margin"] > 0:
                self.assertTrue(row["free"])
            if row["signed_margin"] < 0:
                self.assertFalse(row["free"])
        equal = [r for r in cases if r["signed_margin"] == 0]
        self.assertEqual([r["free"] for r in equal], [False, True])

    def test_complete_matched_roster(self):
        source = Stream(0, 36_000_000_000, (Event(100, Point(1, 2, 3, 4)),))
        loaded = Stream(0, 36_000_000_000, (Event(200, Point(1, 2, 4, 5)),))
        work = trial.schedule({"idle-3589": source, "load-3585": loaded})
        self.assertEqual((len(work), sum(t.count for t in work.values())), (36, 8640))
        self.assertEqual(
            [name.rsplit("-", 1)[-1] for name in work][:4],
            ["ready", "dispatch", "dispatch", "ready"],
        )
        self.assertEqual(len(set(t.request() for t in work.values())), 20)

    def test_request_bounds(self):
        t = trial.cases()["just_ready"]
        for kwargs in (
            dict(mode=2), dict(radius=0), dict(radius=501),
            dict(real=True, scan_lag=1), dict(scan_lag=300001),
            dict(first=0), dict(count=1201),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                replace(t, **kwargs)


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 compiler required"
)
class NativeScan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = cls.enterClassContext(native26.build())

    def test_generated_controls(self):
        data = trial.controls(self.exe)
        self.assertEqual(data["budget_at"]["ready"]["credited"], 0)
        self.assertEqual(data["budget_at"]["dispatch"]["credited"], 1)
        self.assertEqual(data["budget_after"]["dispatch"]["credited"], 0)
        self.assertEqual(data["hidden"]["dispatch"]["raw_early"], 1)
        self.assertEqual(data["hidden"]["dispatch"]["credited"], 0)

    def test_ready_matches_old_worker_on_unchanged_inputs(self):
        with native25.build("hybrid25") as old_exe:
            for name in ("just_ready", "tie_nominal", "future", "hidden",
                         "pressure", "sink_tie", "tail", "reset_at"):
                t = replace(trial.cases()[name], mode=ref.READY)
                prior = old.Trial(
                    t.stream, mode=old.READY, first=t.first, count=t.count,
                    radius=t.radius, stride=t.stride, extra=t.extra,
                    stall_id=t.stall_id, stall_ticks=t.stall_ticks,
                )
                old_result = previous.examine(old_exe, prior)
                new_result = trial.examine(self.exe, t)
                for key in ("credited_ids", "dispositions", "dropped", "widths",
                            "peak_pending", "peak_waiting"):
                    with self.subTest(name=name, key=key):
                        self.assertEqual(old_result[key], new_result[key])

    def test_strict_scan_and_horizon(self):
        t = trial.cases()["budget_at"]
        self.assertEqual(trial.examine(self.exe, t)["credited"], 1)
        later = replace(t, scan_lag=300000)
        overslept = trial.examine(self.exe, later)
        self.assertEqual((overslept["eligible"], overslept["credited"]), (1, 0))
        after = replace(trial.cases()["budget_after"], scan_lag=300000)
        self.assertEqual(trial.examine(self.exe, after)["credited"], 0)
        original = native26.invoke(self.exe, t.request())
        for damaged in (original.replace("P26 ", "P25 ", 1),
                        original.replace("P26 10000000 0", "P26 10000000 1", 1)):
            with self.assertRaises(ArithmeticError):
                ref.audit(t, damaged, request=t.request())
        lines = original.splitlines()
        lines[-2] += " 0 0 0 ok"
        with self.assertRaises(ArithmeticError):
            ref.audit(t, "\n".join(lines) + "\n", request=t.request())
        for field in (9, 10, 15, 16, 18, 19):
            lines = original.splitlines()
            parts = lines[-2].split()
            parts[field] = str(int(parts[field]) + 1)
            lines[-2] = " ".join(parts)
            with self.subTest(field=field), self.assertRaises(ArithmeticError):
                ref.audit(t, "\n".join(lines) + "\n", request=t.request())

    def test_no_pending_payload_and_deadline_ties(self):
        self.assertEqual(
            trial.examine(self.exe, trial.cases()["future"]),
            trial.examine(self.exe, trial.cases()["future_changed"]),
        )
        self.assertEqual(trial.examine(self.exe, trial.cases()["sink_tie"])
                         ["dispositions"].get("tie"), 1)
        self.assertEqual(trial.examine(self.exe, trial.cases()["reset_at"])
                         ["credited"], 0)

    def test_virtual_first_free_slot_decomposition(self):
        t = trial.cases()["pressure"]
        wire = native26.invoke(self.exe, t.request())
        audited = ref.audit(t, wire, request=t.request())
        rows = [pace23._row(" ".join(line.split(" ")[:18]))
                for line in wire.splitlines() if line.startswith("E ")]
        result = recovery26.inspect(rows, set(audited["credited_ids"]))
        self.assertTrue(result["intended_history"])
        self.assertTrue(result["stall_served"])
        self.assertEqual(result["first_acceptance_after_overflow"], 53)
        terms = result["terms"]
        self.assertIsNotNone(terms)
        assert terms is not None
        self.assertEqual(
            terms["push_minus_pop42"],
            terms["push_minus_cutoff"] - terms["pop41_minus_cutoff"]
            - terms["service_excess"] - terms["pop42_minus_done41"],
        )

    @unittest.skipUnless(os.name == "nt", "Windows local ledger policy")
    def test_write_once_and_post_audit_drift(self):
        t = trial.cases()["budget_at"]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ledger"

            def collect(digest, recheck=lambda: None):
                return ledger26.collect(
                    self.exe, path, digest, {"control": 1}, {"a": t.request()},
                    lambda _k, wire, request: ref.audit(t, wire, request=request),
                    recheck,
                )

            original = collect(None)
            with patch.object(native26, "invoke", side_effect=AssertionError):
                self.assertEqual(collect(original["manifest"]), original)
                calls = []

                def drift():
                    if calls:
                        (path / "a.txt").write_bytes(b"drift")
                    calls.append(1)

                with self.assertRaises(ValueError):
                    collect(original["manifest"], drift)
            self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
