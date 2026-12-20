"""Downstream permission and ordering controls for B14.25A."""

from itertools import combinations_with_replacement
import os
import shutil
import unittest
from unittest.mock import patch
from clock_observer import receiver25 as r
from verification import (
    ledger25,
    native25 as native,
    orders25 as orders,
    receiver25 as study,
)


class ReducedModel(unittest.TestCase):
    def test_independent_insertion(self):
        cases = set()
        for i, p, a in combinations_with_replacement(range(15), 3):
            if 0 < a < 6 or 7 < a < 13:
                continue
            seq = list("LHWFKURlhwfkur")
            for j, ch in ((a, "A"), (p, "P"), (i, "I")):
                seq.insert(j, ch)
            for x in range(18):
                cases.add("".join(seq[:x] + ["E"] + seq[x:]))
        rows = list(orders.histories())
        self.assertEqual(cases, set(rows))
        self.assertEqual(len(cases), len(rows))

    def test_action_boundary_is_not_return(self):
        d = orders.study()
        self.assertEqual(d["counts"]["obsolete_guarded"], 0)
        self.assertGreater(d["counts"]["obsolete_control"], 0)
        self.assertGreater(d["counts"]["late_notice_before_visibility"], 0)
        for name, s in d["witness"].items():
            self.assertTrue(orders.result(s, False)[1])
            self.assertEqual(orders.result(s, True)[1], name == "notice_after_final")

    def test_inputs(self):
        for job in [
            r.Job(1, True),
            r.Job(False, 0),
            r.Job(True, True, 97),
            r.Job(False, True, -1),
        ]:
            with self.assertRaises(ValueError):
                job.request()

    def test_order(self):
        jobs = study.schedule()
        self.assertEqual([j.guard for j in jobs.values()], [False, True, True, False])
        self.assertEqual({j.repeats for j in jobs.values()}, {64})

    def test_dependencies_are_pinned(self):
        sources = study.pins()["sources"]
        for part in ("labels22", "capture", "clock_closure", "station_handoff"):
            self.assertIn(f"clock_observer/{part}.py", sources)

    def test_recording_compatibility_is_scoped(self):
        binding = {"sources": study.pins(), "image": "image", "controls": "controls"}
        old = ledger25.recording(binding, ledger25.RECEIVER)
        for k in ("image", "controls"):
            self.assertEqual(old[k], binding[k])
        self.assertEqual(old["sources"]["native"], binding["sources"]["native"])
        self.assertIs(ledger25.recording(binding, None), binding)
        self.assertIs(ledger25.recording(binding, "0" * 64), binding)
        with self.assertRaises(ValueError):
            ledger25.recording(binding, ledger25.HYBRID)
        for path in ledger25.SUPPLEMENT:
            with patch.dict(binding["sources"]["sources"], {path: "changed"}):
                with self.assertRaises(ValueError):
                    ledger25.recording(binding, ledger25.RECEIVER)


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 compiler required"
)
class NativeReceiver(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = cls.enterClassContext(native.build("receiver25"))
        cls.both = study.controls(cls.exe)

    def test_rejects_damaged_payload_and_later_deadline(self):
        for run in self.both.values():
            for name in ("damaged", "renewed"):
                self.assertEqual(run["cases"][name], {"binding": 1})
            self.assertEqual(run["cases"]["width"], {"wide": 1})

    def test_prior_owner_not_authority(self):
        for name in (
            "source",
            "era",
            "frame",
            "receiver",
            "before",
            "loss",
            "during",
            "stale",
        ):
            self.assertEqual(self.both["control"]["cases"][name], {"committed": 1})
            self.assertNotIn("committed", self.both["guarded"]["cases"][name])
        self.assertEqual(self.both["guarded"]["cases"]["hidden"], {"committed": 1})

    def test_final_observation_and_tick_guard(self):
        d = self.both["guarded"]["cases"]
        for case in ("after", "early", "fresh"):
            self.assertEqual(d[case], {"committed": 1})
        for case in ("margin", "equality", "over", "crossing"):
            self.assertEqual(d[case], {"rollback": 1})
        self.assertEqual(d["timeout"], {"expired": 1})
        self.assertEqual(d["unavailable"], {"unavailable": 1})

    def test_duplicate_and_receiver_restart(self):
        for case in ("duplicate", "restart_replay"):
            self.assertEqual(
                self.both["guarded"]["cases"][case], {"duplicate": 1, "committed": 1}
            )

    def test_bad_wire_rejected(self):
        job = r.Job(False, True)
        raw = native.invoke(self.exe, job.request())
        for index in (1, 2, 3, 6, 8, 13, 17, 18):
            row = raw.splitlines()
            words = row[2].split(" ")
            words[index] = str(int(words[index]) + 1)
            row[2] = " ".join(words)
            with self.assertRaises(ArithmeticError):
                r.audit(job, "\n".join(row) + "\n")
        for damaged in [
            raw + "junk\n",
            raw[:-1],
            raw.replace("committed", "rollback", 1),
        ]:
            with self.assertRaises(ArithmeticError):
                r.audit(job, damaged)

    def test_header_limit(self):
        for wire in ["1 1 97\n", "1 2 1\n", "0 0 0\n", "1 1 1\n0\n"]:
            with self.assertRaises(ValueError):
                native.invoke(self.exe, wire)

    def test_refusal_cannot_bypass_virtual_time(self):
        job = r.Job(False, True)
        raw = native.invoke(self.exe, job.request()).splitlines()
        for i in (0, 15, 17, 18, 19, 20):
            due = 420000000 if i < 17 else 2000000
            start = next(k for k, s in enumerate(raw) if s.startswith(f"B 0 {i} "))
            rows = raw.copy()
            rows[start : start + 3] = [
                f"B 0 {i} 1 {due} 0 0 0 0 0 0",
                f"R 1 1 {due} 0 {due} 0 " + "0 " * 12 + "sender_expired",
                "T" + " 0" * 15,
            ]
            with self.subTest(case=i), self.assertRaises(ArithmeticError):
                r.audit(job, "\n".join(rows) + "\n")
        idx = next(k for k, s in enumerate(raw) if s.startswith("B 0 1 ")) + 1
        parts = raw[idx].split()
        parts[16] = "1"
        raw[idx] = " ".join(parts)
        with self.assertRaises(ArithmeticError):
            r.audit(job, "\n".join(raw) + "\n")

    def test_producer_worker_and_full_queue(self):
        # Synthetic marks on a generated single-repeat schedule. No timed input.
        job = r.Job(True, True)
        lines = native.invoke(self.exe, r.Job(False, True).request()).splitlines()
        lines[0] = "S25 " + job.request().strip()
        rows = [lines[0]]
        for line in lines[1:]:
            if line.startswith("B "):
                keep = r.CASES[int(line.split()[2])] not in r.VIRTUAL
            if keep:
                rows.append(line)

        def apply(i, changes):
            copy = rows.copy()
            base = next(k for k, s in enumerate(rows) if s.startswith(f"B 0 {i} "))
            for offset, fields in changes.items():
                if isinstance(fields, str):
                    copy[base + offset] = fields
                else:
                    parts = copy[base + offset].split()
                    for index, val in fields.items():
                        parts[index] = str(val)
                    copy[base + offset] = " ".join(parts)
            return r.audit(job, "\n".join(copy) + "\n")

        apply(0, {})
        with self.assertRaises(ArithmeticError):
            apply(0, {0: {4: 100}, 1: {5: 100}})
        change = {
            0: {4: 200},
            1: {5: 100, **dict.fromkeys((7, 9, 10, 11, 12, 14, 15, 16), 300)},
            3: {4: 100, 5: 200, 7: 300, 9: 300, 15: 300, 16: 300},
        }
        apply(8, change)
        for bad in ({7: 200}, {4: 0}):
            with self.assertRaises(ArithmeticError):
                apply(8, {**change, 3: change[3] | bad})
        with self.assertRaises(ArithmeticError):
            apply(
                1,
                {
                    0: "B 0 1 1 420000000 0 5 0 0 0 5",
                    1: "R 1 1 420000000 0 420000000 0 " + "0 " * 12 + "sender_expired",
                    2: "T" + " 0" * 15,
                },
            )
        for ack in (419999800, 420000000, 420000100):
            # The sixth offer can observe a full FIFO before its final ack crosses.
            late = ack >= 420000000
            edits = {0: {4: ack}, 11: {5: ack}}
            for slot in range(4):
                edits[1 + 2 * slot] = dict.fromkeys((7, 9, 10, 11, 12, 14, 15, 16), ack)
                if late:
                    edits[1 + 2 * slot].update(
                        {
                            8: 4 * (slot + 1),
                            10: 0,
                            11: 0,
                            12: 0,
                            13: 0,
                            14: 0,
                            17: 0,
                            18: 0,
                            19: "expired",
                        }
                    )
            if late:
                edits[0].update({8: 0, 9: 0, 10: 16})
            apply(9, edits)
            if late:
                with self.assertRaises(ArithmeticError):
                    apply(9, {**edits, 9: {5: ack}})

    def test_all_native_ticket_limits(self):
        # A separate test executable exercises the exact measured Ticket definition.
        source = native.sources("receiver25")
        source["receiver25.cpp"] = (
            b"#define main original_main\n"
            + source["receiver25.cpp"]
            + b"""
#undef main
int main() {
    using namespace receiver25;
    Ticket t{};
    t.q = 2 * ms;
    for (U cutoff : {501 * ms, 502 * ms, 503 * ms}) {
        for (U deadline : {500 * ms, 502 * ms, 504 * ms}) {
            t.cutoff = cutoff;
            t.deadline = deadline;
            std::cout << t.limit() << '\\n';
        }
    }
    return 0;
}
"""
        )
        with (
            patch.object(native, "sources", return_value=source),
            native.build("receiver25") as exe,
        ):
            actual = list(map(int, native.invoke(exe, "\n").splitlines()))
        self.assertEqual(
            actual,
            [min(502, c, d) * r.MS for c in (501, 502, 503) for d in (500, 502, 504)],
        )

    def test_wire_tamper_rejected_at_both_owners(self):
        job = r.Job(False, True)
        raw = native.invoke(self.exe, job.request())
        for j in range(1, 16):
            lines = raw.splitlines()
            parts = lines[3].split()
            parts[j] = str(int(parts[j]) + 1)
            lines[3] = " ".join(parts)
            with self.assertRaises(ArithmeticError):
                r.audit(job, "\n".join(lines) + "\n")

    def test_short_real_workload(self):
        job = r.Job(True, True)
        report = r.audit(job, native.invoke(self.exe, job.request()))
        self.assertEqual(report["totals"]["obsolete"], 0)
        self.assertEqual(report["repeats"], 1)
