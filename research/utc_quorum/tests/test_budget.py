"""Exact B5 geometry and scheduling, without Windows collection."""

import contextlib
from dataclasses import replace
from fractions import Fraction as F
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from clock_observer.budget import Budget, placement, MIN_NS
from clock_observer.model import NS
from clock_observer.transition_evidence import post
from verification.transition_trial import Query
from verification import budget_trial as trial
from tests.test_clock_observer import row


def q(at, ppm=0, latency=100):
    return Query(at - latency, at, 10**6, 10**6 + ppm, False, 0)


def anchor(b, slot=0, change=0):
    x = row(slot, nominal=10**6 + change, adjusted=10**6)
    b.observe(replace(q(x.best[0] - 500, change), guard=x.slot))
    b.observe(post(x), x)
    return x


class BudgetTests(unittest.TestCase):
    def test_shared_wall_interval_shrinks_and_refuses_empty(self):
        a = row(0)
        w = a.best[2]
        b = replace(
            a,
            reads=tuple(
                (NS + 300 * i - 100, NS + 300 * i + 100, w + 300 * i + 25 * i)
                for i in range(7)
            ),
            begin=NS + 2500,
            available=NS + 3000,
        )
        self.assertEqual(placement(b, 0, single=True), (-100, 100))
        self.assertEqual(placement(b, 0), (50, 100))
        self.assertEqual(placement(b, 100), (-50, 200))
        c = replace(b, reads=(*b.reads[:-1], (NS + 1700, NS + 1900, w + 2500)))
        self.assertIsNone(placement(c))
        self.assertIsNone(placement(replace(b, disabled=True)))
        with self.assertRaises(ValueError):
            placement(a, True)

    def test_odd_ticks_and_nonintegral_slope(self):
        a = row(0, nominal=10_000_003)
        lo, hi, w = a.best
        b = replace(a, reads=((lo, hi + 1, w),))
        expected = F(201 * 10_000_003, 2 * 10**7)
        self.assertEqual(placement(b, 0), (-expected, expected))

    def test_rate_query_never_erases_incurred_uncertainty(self):
        b = Budget()
        a = anchor(b)
        self.assertEqual(b.used, 200)
        self.assertEqual(b.until, a.begin + 48_000_000)
        self.assertEqual(b.due, a.begin + 47_000_000)
        step = b.observe(q(a.available + 30_000_000, 50))
        self.assertEqual(step.supported, 30_000_000)
        self.assertEqual(b.used, 1701)  # 50 ppm x 30,000,200 ns, rounded up
        b.observe(q(a.available + 31_000_000, 50))
        self.assertEqual(b.used, 1701)
        b.observe(q(a.available + 34_000_000, -30))
        self.assertEqual(b.used, 1942)
        anchor(b, 1, -30)
        self.assertLess(b.used, 205)

    def test_return_deadline_and_scheduling_reserve_are_distinct(self):
        for late in (-1, 0, 1, 123456):
            b = Budget()
            anchor(b)
            step = b.observe(q(b.until + late))
            self.assertEqual(step.unavailable, 0)
            self.assertEqual(step.elapsed - step.supported, max(0, late))
        b = Budget(200, 100)
        a = anchor(b)
        self.assertTrue(b.clipped)
        self.assertEqual(b.due, a.available + MIN_NS)
        self.assertEqual(b.observe(q(a.available + MIN_NS)).supported, 0)

    def test_breach_and_bad_read_require_fresh_native_anchor(self):
        for cause in (
            dict(nominal=1_000_101),
            dict(adjusted=0),
            dict(nominal=0),
            dict(disabled=True),
            dict(error=5),
            dict(begin=NS + 1000),
        ):
            b = Budget()
            anchor(b)
            v = b.observe(replace(q(NS + 8_000_000), **cause))
            self.assertEqual(v.supported, 0)
            self.assertEqual(v.unavailable, v.elapsed)
            self.assertIsNone(b.used)
            b.observe(q(NS + 15_000_000))
            self.assertIsNone(b.used)
            anchor(b, 1)
            self.assertIsNotNone(b.used)

    def test_exact_ppm_threshold_and_hidden_excursion(self):
        b = Budget()
        anchor(b)
        self.assertFalse(b.observe(q(NS + 5_000_000, 100)).breached)
        self.assertTrue(b.observe(q(NS + 10_000_000, -1)).breached)
        # Equal endpoint reports cannot disprove a hidden rate excursion.
        b = Budget()
        anchor(b)
        b.observe(q(NS + 40_000_000, 0))
        self.assertEqual(b.used, 200)
        self.assertGreater(40_000_000 * 200 // 10**6, b.limit)

    def test_clock_reversal_and_mismatched_guard(self):
        b = Budget()
        a = anchor(b)
        with self.assertRaises(ValueError):
            b.observe(q(a.available - 10))
        z = row(1)
        b.observe(replace(q(z.best[0] - 1000, 10), guard=z.slot))
        b.observe(post(z), z)
        self.assertIsNone(b.used)
        with self.assertRaises(ValueError):
            b.observe(q(2 * NS), z)

    def test_stale_rate_cannot_be_revived_by_an_extra_query(self):
        b = Budget()
        a = anchor(b)
        late = b.observe(q(a.available + NS + 1))
        self.assertLess(late.supported, late.elapsed)
        self.assertIsNone(b.used)
        self.assertEqual(b.observe(q(a.available + NS + MIN_NS)).supported, 0)
        anchor(b, 5)
        self.assertIsNotNone(b.used)

    def test_phase_cap_and_missing_opportunity(self):
        b = Budget()
        anchor(b)
        b.observe(q(NS + 10_000_000, 1))
        for k in range(1, 4):
            anchor(b, k, 1)
        b.observe(q(NS + 950_000_000, 1))
        self.assertEqual(b.due, NS + 955_000_000)

    def test_schedule_is_balanced_and_opt_in(self):
        spec = trial.design()
        for label in ("idle", "loaded"):
            self.assertEqual(
                len(
                    {
                        (r["mode"], r["position"])
                        for r in spec["runs"]
                        if r["label"] == label
                    }
                ),
                9,
            )
        with (
            patch("sys.argv", ["trial", "--output", "x"]),
            patch.object(trial, "collect") as collect,
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            trial.main()
        collect.assert_not_called()

    def test_interruption_joins_owned_worker(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(trial.mp, "get_context") as getctx,
            patch.object(trial, "_measure", side_effect=KeyboardInterrupt),
        ):
            parent = Mock()
            parent.recv.return_value = "ready"
            getctx.return_value.Pipe.return_value = (parent, Mock())
            worker = getctx.return_value.Process.return_value
            worker.is_alive.side_effect = [True, False]
            with self.assertRaises(KeyboardInterrupt):
                trial._run(Path(tmp) / "run", dict(label="loaded"))
            worker.terminate.assert_called_once()
            worker.close.assert_called_once()
            parent.close.assert_called_once()
