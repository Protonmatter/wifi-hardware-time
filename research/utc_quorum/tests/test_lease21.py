"""Scheduled reader expiry. All records are generated in memory."""

from __future__ import annotations

from dataclasses import replace
import unittest

from clock_observer import lease21 as audit
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.progression import Law
from clock_observer.validation18 import Stream


def case(stage: int = 3, lease: int = 5000000, early: bool = True) -> audit.Trial:
    s = Stream(
        0,
        12000000,
        (
            Event(500, Point(1, 50, 1001, 1005)),
            Event(2500500 if early else 5000500, None),
        ),
    )
    return audit.Trial(s, 1, 500000000, 0, 0, lease, 0, 2, stage, 0)


def payload(
    job: audit.Trial, when: int = 300000000, after: int | None = None
) -> list[str]:
    law = Law(200, 25, "simultaneous")
    assert law.advance(Point(1, 50, 1001, 1005))
    band = law.bound(job.tick(when + 300))
    e = job.stream.events[1]
    q = job.due(e.q)
    end = when + 400 if after is None else after
    marks = f"{q+100} {q+200}" if job.stage == 4 else "0 0"
    return [
        "P 1 50000 51000 51500 52000 53000 54000 1 ok",
        f"X 2 {job.stage} {q} {marks} {q+300}",
        f"A 0 0 0 {when} {when+100} {when+200} {when+300} {end} {end+100} ok 1 1 0 12000000 {band.lo} {band.hi}",
        "F 0 1 1200000000",
        "F 1 0 1200000000",
        "F 2 0 1200000000",
    ]


def report(job: audit.Trial, b: list[str]) -> dict:
    return audit.evaluate(job, "\n".join(b) + "\n")


class Lease(unittest.TestCase):
    def test_hidden_revocation(self):
        job = case()
        result = report(job, payload(job))
        self.assertEqual(
            (result["unseen"], result["post_lease"], result["credited"]), (1, 0, 0)
        )
        self.assertEqual(result["max_unseen_age_ticks"], 499504)
        self.assertEqual(result["attempted"], 1)
        self.assertEqual(result["scheduled"], 8)

    def test_deadline_is_exclusive(self):
        trial = case()
        limit = (5000500 - 1) * 100
        report(trial, payload(trial, after=limit - 100))
        with self.assertRaises(ArithmeticError):
            report(trial, payload(trial, after=limit))
        old = case(lease=0)
        self.assertEqual(report(old, payload(old, after=limit))["post_lease"], 1)

    def test_exit_after_invalidation(self):
        trial = case(stage=4)
        with self.assertRaises(ArithmeticError):
            report(trial, payload(trial))
        self.assertEqual(report(trial, payload(trial, when=100000000))["credited"], 1)

    def test_hidden_event_is_not_a_known_invalidation(self):
        normal = case(early=False)
        self.assertEqual(report(normal, payload(normal))["credited"], 1)
        late = case()
        raw = payload(late)
        raw[2] = raw[2].partition(" ok ")[0] + " lease 0 0 0 0 0 0"
        with self.assertRaises(ValueError):
            report(replace(late, lease=0), raw)

    def test_input_and_record_rejection(self):
        trial = case()
        for field, bad in (
            ("stage", 5),
            ("fault", 0),
            ("lease", True),
            ("offset", trial.period),
            ("delay", 100),
            ("speed", 200),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                replace(trial, **{field: bad})
        raw = payload(trial)
        for i, idx, val in [
            (1, 1, "1"),
            (1, 2, "1"),
            (1, 4, "+0"),
            (1, 6, "1"),
            (2, 5, "300000101"),
            (2, 11, "2"),
            (2, 13, "1"),
            (2, 16, "0"),
            (3, 2, "2"),
        ]:
            b = raw[:]
            t = b[i].split()
            t[idx] = val
            b[i] = " ".join(t)
            with (
                self.subTest(i=i, idx=idx),
                self.assertRaises((ValueError, ArithmeticError)),
            ):
                report(trial, b)
        for b in (raw[1:], raw[:-1], raw + raw, raw[:1] + raw[2:]):
            with self.assertRaises(ValueError):
                report(trial, b)


class TrialSchedule(unittest.TestCase):
    def test_matched_order_and_duplicate_blocks(self):
        from verification import study21 as study

        hours = {k: case().stream for k in study.base.HOURS}
        jobs = study.jobs(hours)
        self.assertEqual(len(jobs), 48)
        for hour in hours:
            for phase in (0, 1):
                groups = [
                    [
                        key
                        for key in jobs
                        if key.startswith(f"{hour}-b{block}-p{phase}-")
                    ]
                    for block in (0, 1)
                ]
                first, second = groups
                self.assertEqual(
                    [jobs[k].policy for k in first],
                    [jobs[k].policy for k in reversed(second)],
                )
                self.assertEqual(
                    [jobs[k].request() for k in first],
                    [jobs[k].request() for k in reversed(second)],
                )
                self.assertEqual(
                    {jobs[k].offset for k in first + second}, {phase * 333333}
                )
        self.assertEqual(jobs["lost-pool-lease"].stream.events[1].p, None)
        self.assertEqual(len(jobs["miss-pool-lease"].stream.events), 3)

    def test_pairwise_ranking(self):
        from verification import study21 as study

        jobs = study.jobs({k: case().stream for k in study.base.HOURS})
        rows = {
            k: dict(
                scheduled=10,
                credited=10,
                gap_ns=100,
                offset_ns=j.offset,
                ns={"finish": {"p95": 3 - j.policy}},
            )
            for k, j in jobs.items()
        }
        self.assertTrue(study.preference(rows)["pool"]["eligible"])
        one = rows["load-3585-b1-p0-pool"]
        one["gap_ns"] = 101
        self.assertFalse(study.preference(rows)["pool"]["eligible"])
        one["offset_ns"] = 1
        with self.assertRaises(ValueError):
            study.preference(rows)

    def test_auditor_is_bound(self):
        from verification import study21 as study
        from unittest.mock import patch
        import tempfile
        from pathlib import Path

        self.assertEqual(study.pins()["stream20.py"], study.READER_SHA)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "stream20.py"
            f.write_bytes(b"changed")
            with (
                patch.object(audit.old, "__file__", str(f)),
                self.assertRaises(ValueError),
            ):
                study.pins()

    def test_exclusive_original_binding(self):
        from verification import study21 as study

        src = study.pins()
        original = study.capture_identity(src, study.FIRST_LEDGER)
        self.assertNotIn("stream20.py", original)
        self.assertNotEqual(original["study21.py"], src["study21.py"])
        self.assertEqual(study.capture_identity(src, None), src)
        self.assertEqual(study.capture_identity(src, "e" * 64), src)
        with self.assertRaises(ValueError):
            study.capture_identity({**src, "stream20.py": "0" * 64}, study.FIRST_LEDGER)

    def test_source_and_visible_transition(self):
        j = case()
        result = report(j, payload(j))
        self.assertEqual(result["source_break"], 1)
        self.assertEqual(result["after_visible_break"], 0)

    def test_physical_one_tick_order(self):
        j = case(4)
        for end in (250050200, 250050300):
            result = report(j, payload(j, when=200000000, after=end))
            self.assertEqual(result["ambiguous"], 1)
        with self.assertRaises(ArithmeticError):
            report(j, payload(j, when=200000000, after=250050400))
