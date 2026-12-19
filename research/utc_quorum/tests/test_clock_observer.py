"""Offline tests for the local observer. Never invoke a live sampler."""

from __future__ import annotations
from dataclasses import replace
from fractions import Fraction as F
import itertools
import unittest
from clock_observer.model import Observation, Policy, Model, NS, SCALE, summary

P = Policy()
BASE = 1_800_000_000 * NS


def row(i: int, drift: int = 0, **values) -> Observation:
    q = NS + i * 250_000_000
    w = BASE + q + drift
    return replace(
        Observation(
            i, ((q - 100, q + 100, w),), q + 200, q + 400, 10_000_000, 10_000_000, False, "ac", q, 0, 0
        ),
        **values,
    )


class ClockModel(unittest.TestCase):
    def test_previous_value_only(self):
        m = Model(P)
        self.assertEqual(m.push(row(0, adjusted=10_001_000)).state, "anchor")
        a = m.push(row(1, -25_000, adjusted=9_999_000))
        self.assertEqual(a.state, "tracking")
        self.assertLessEqual(abs(a.predicted_fs - F(-250_000_000 * SCALE, 10001)), 1)
        b = m.push(row(2))
        self.assertLessEqual(abs(b.predicted_fs - F(500_000_000 * SCALE, 99999999)), 2)
        self.assertEqual(b.epoch, 1)

    def test_bracket_bounds_cover_every_corner(self):
        cases = [row(0, adjusted=10_001_000), row(1, adjusted=9_999_000), row(2, adjusted=10_000_030), row(3)]
        model = Model(P)
        results = [model.push(r) for r in cases]
        for j in range(1, len(cases)):
            residuals = []
            for times in itertools.product(*(s.best[:2] for s in cases[: j + 1])):
                pred = sum(
                    F((times[i + 1] - times[i]) * cases[i].nominal, cases[i].adjusted) for i in range(j)
                )
                residuals.append((cases[j].best[2] - cases[0].best[2] - pred) * SCALE)
            r = results[j]
            self.assertLessEqual(r.low_fs, min(residuals))
            self.assertGreaterEqual(r.high_fs, max(residuals))
            self.assertLess(min(residuals) - r.low_fs, 10)
            self.assertLess(r.high_fs - max(residuals), 10)

    def test_bad_interval_is_not_bridged(self):
        for r, reason in [
            (row(1, disabled=True), "adjustment_disabled"),
            (row(1, adjusted=0), "frequency_invalid"),
            (row(1, error=5), "adjustment_error"),
            (row(1, available=3 * NS), "availability_late"),
            (row(1, reads=((1, 2_000_000, BASE),)), "read_stall"),
        ]:
            with self.subTest(reason=reason):
                m = Model(P)
                m.push(row(0))
                bad = m.push(r)
                self.assertEqual((bad.reason, bad.predicted_fs), (reason, None))
                self.assertIsNone(m.predict(2 * NS))
                self.assertEqual(m.push(row(2)).state, "anchor")

    def test_predict_when_known_and_fresh(self):
        m = Model(P)
        r = row(0)
        m.push(r)
        self.assertIsNone(m.predict(r.available - 1))
        self.assertIsNotNone(m.predict(r.available))
        self.assertIsNone(m.predict(r.best[0] + P.stale_ns + 1))

    def test_gaps_steps_and_power(self):
        for r, reason in [
            (row(1, 6_000_000), "wall_step"),
            (row(1, -NS), "wall_reversed"),
            (row(1, power="battery"), "power_change"),
            (row(6), "stale"),
            (row(2), "missed_slot"),
            (row(1, unbiased=NS + 1), "suspend_gap"),
        ]:
            with self.subTest(reason=reason):
                m = Model(P)
                m.push(row(0))
                a = m.push(r)
                self.assertEqual((a.epoch, a.reason, a.state), (2, reason, "anchor"))
                self.assertEqual(a.predicted_fs, 0)
                if reason == "wall_step":
                    self.assertGreater(a.break_ns, 5_000_000)

    def test_threshold_includes_read_uncertainty(self):
        m = Model(P)
        m.push(row(0))
        self.assertEqual(m.push(row(1, 5_000_100)).state, "tracking")

    def test_previous_availability_must_precede_new_bracket(self):
        m = Model(P)
        m.push(row(0, available=NS + 250_000_000))
        self.assertEqual(m.push(row(1)).reason, "availability_overlap")

    def test_reversed_counter_and_whole_run_stats(self):
        m = Model(P)
        a = m.push(row(0))
        b = m.push(replace(row(0), slot=1))
        self.assertEqual(b.reason, "counter_reversed")
        self.assertEqual(b.epoch, 2)
        self.assertEqual(summary([a, b])["tracked"], 0)

    def test_reject_reversed_brackets_and_out_of_order_slots(self):
        with self.assertRaises(ValueError):
            Model(P).push(row(0, reads=((999, 1, BASE),)))
        m = Model(P)
        m.push(row(1))
        with self.assertRaises(ValueError):
            m.push(row(1))


class Recording(unittest.TestCase):
    def test_roundtrip_and_damaged_log(self):
        from clock_observer.capture import capture, read
        from pathlib import Path
        import tempfile

        class Fake:
            hz = 10_000_000

            def __init__(self):
                self.t = NS - 100

            def now(self):
                return self.t

            def sleep(self, n):
                self.t += n

            def sample(self, slot, k):
                r = row(slot)
                self.t = r.available
                return r

        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "test"
            self.assertEqual(capture(folder, Fake(), seconds=1, reads=1)["tracked"], 4)
            self.assertEqual(len(read(folder).rows), 5)
            with self.assertRaises(FileExistsError):
                capture(folder, Fake(), seconds=1, reads=1)
            with (folder / "observations.jsonl").open("ab") as stream:
                stream.write(b" ")
            with self.assertRaises(ValueError):
                read(folder)


class Adversarial(unittest.TestCase):
    def test_randomized_replay_matches_each_exact_endpoint(self):
        import random

        rng = random.Random(170317)
        for trial in range(200):
            m = Model(P)
            series = []
            for i in range(4):
                center = NS + 250_000_000 * i
                obs = row(
                    i,
                    reads=(
                        (
                            center - rng.randrange(10_000),
                            center + rng.randrange(10_000),
                            BASE + center + rng.randrange(50_000),
                        ),
                    ),
                    begin=center + 20_000,
                    available=center + 30_000,
                    adjusted=rng.randint(9_999_000, 10_001_000),
                )
                series.append(obs)
                point = m.push(obs)
            limits = []
            for tick in itertools.product(*(s.best[:2] for s in series)):
                model = sum((tick[i + 1] - tick[i]) * s.ratio for i, s in enumerate(series[:-1]))
                limits.append((series[-1].best[2] - series[0].best[2] - model) * SCALE)
            with self.subTest(trial=trial):
                self.assertLessEqual(point.low_fs, min(limits))
                self.assertGreaterEqual(point.high_fs, max(limits))
                self.assertLess(max(min(limits) - point.low_fs, point.high_fs - max(limits)), 8)

    def test_late_adjacent_interval_does_not_reuse_old_slope(self):
        model = Model(P)
        model.push(row(0, adjusted=10_000_500))
        model.push(row(1, disabled=True))
        model.push(row(2))
        result = model.push(row(3))
        self.assertEqual((result.predicted_fs, result.residual_fs, result.epoch), (0, 0, 2))

    def test_multiple_reads_and_availability_are_not_interchangeable(self):
        valid = row(0)
        m = Model(P)
        tight = (NS - 10, NS + 10, BASE + NS)
        broad = (NS - 1000, NS - 100, BASE + NS - 1000)
        s = replace(valid, reads=(broad, tight))
        self.assertEqual(s.best, tight)
        self.assertEqual(m.push(s).q2, 2 * NS)
        with self.assertRaises(ValueError):
            Model(P).push(replace(s, begin=NS - 5))

    def test_scheduling_overrun_keeps_the_missing_slots(self):
        import tempfile
        from pathlib import Path
        from clock_observer.capture import capture, read

        class Delayed:
            hz = 10_000_000
            t = NS - 100

            def now(self):
                return self.t

            def sleep(self, n):
                self.t += n
                if self.t < NS + 500_000_000:
                    self.t += 500_000_000

            def sample(self, i, k):
                self.t = row(i).available
                return row(i)

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "observer"
            stats = capture(path, Delayed(), seconds=1, reads=1)
            self.assertEqual((stats["scheduled"], stats["missed"], stats["tracked"]), (5, 2, 1))
            self.assertEqual([s.slot for s in read(path).rows], [0, 3, 4])
            self.assertEqual(stats["breaks"], {"missed_slot": 1})
