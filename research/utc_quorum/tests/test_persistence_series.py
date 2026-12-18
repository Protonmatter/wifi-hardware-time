"""Forecast cuts precede scoring. No system or hardware calls."""

from dataclasses import replace
import unittest
from clock_observer import (
    persistence as p,
    persistence_series as ps,
    residual_series as rs,
)
from clock_observer.model import Model
from tests.test_clock_observer import row


def series(rows):
    clock = Model()
    points = [clock.push(v) for v in rows]
    return rs.windows(
        rows, [q.epoch if q.state != "invalid" else 0 for q in points], 4, 481, 4
    )


class WindowsOnly(unittest.TestCase):
    def setUp(self):
        self.rows = [row(i, 400 * i) for i in range(481)]

    def test_adaptive_selection_has_no_target_or_cut_read(self):
        frozen = ps.prepare(series(self.rows))
        for n in (124, 125, 145, 300):
            edited = list(self.rows)
            edited[n] = row(n, 8_000_000, nominal=10_000_555)
            other = ps.prepare(series(edited))
            self.assertEqual(frozen[124], other[124])
        self.assertNotIn(120, frozen)
        self.assertTrue(frozen[124].confirmed)
        self.assertEqual(frozen[124].laws["robust"].slow, 1_600_000)

    def test_matched_targets_worker_reset_and_event_gaps(self):
        s = series(self.rows)
        full = ps.run(s)
        self.assertEqual(full["ready"], 90)
        for x, n in zip(full["horizons"], (85, 60, 30, 0, 0, 0), strict=True):
            self.assertEqual(x["n"], n)
            self.assertEqual(sum(x["disposition"].values()), 121)
            self.assertEqual(sum(x["persistence"].values()), n)
            for lane in ("open", "assisted"):
                for name in p.METHODS:
                    a = x[lane][name]
                    self.assertEqual(a["point_ns"]["n"], n)
                    self.assertEqual(sum(a["paired"].values()), n)
        rows = list(self.rows)
        del rows[145]
        broken = series(rows)
        self.assertNotIn(180, ps.prepare(broken))
        self.assertIn(272, ps.prepare(broken))
        group = rs.windows(
            self.rows,
            [1 if v.slot < 200 else 2 for v in self.rows],
            4,
            481,
            4,
            workers=[v.slot < 200 for v in self.rows],
        )
        self.assertNotIn(240, ps.prepare(group))
        self.assertFalse(group.supports(180, 204))

    def test_two_block_confirmation_positive_and_reversal_cases(self):
        report = ps.run(series(self.rows))
        h = report["horizons"][0]
        self.assertEqual((h["confirmed"], h["persistence"]["same"]), (85, 85))
        self.assertEqual(ps.persistence(-1, 1), "reverse")
        self.assertEqual(ps.persistence(-1, 0), "future_unresolved")
        self.assertEqual(ps.persistence(0, 1), "past_unresolved")
        with self.assertRaises(ValueError):
            ps.run(series(self.rows), "0" * 64)

    def test_confirmation_fallback_retains_denominator(self):
        s = series([row(i) for i in range(481)])
        x = ps.run(s)["horizons"][0]
        self.assertEqual(x["confirmed"], 0)
        self.assertEqual(x["persistence"]["past_unresolved"], 85)
        self.assertEqual(x["open"]["confirmed"]["paired"]["ties"], 85)
        self.assertEqual(
            x["open"]["confirmed"]["point_ns"], x["open"]["baseline"]["point_ns"]
        )

    def test_forecast_without_incoming_updates(self):
        a = series(self.rows)
        updates = self.rows.copy()
        updates[124] = replace(self.rows[124], nominal=10_000_500)
        b = series(updates)
        self.assertEqual(ps.prepare(a)[124], ps.prepare(b)[124])
        self.assertEqual(a.span(124, 144).raw, b.span(124, 144).raw)
        self.assertNotEqual(a.span(124, 144).signal, b.span(124, 144).signal)

    def test_no_radio_inputs(self):
        with self.assertRaises(ValueError):
            ps.prepare(replace(series(self.rows), wall=False))

    def test_selection_requires_consistent_paired_advantage(self):
        def cell(point, upper, maximum, wins, losses):
            return dict(
                point_ns=dict(abs_p95=point, abs_max=maximum, n=20),
                upper_ns=dict(abs_p95=upper),
                paired=dict(wins=wins, losses=losses),
            )

        base = cell(10, 13, 15, 0, 0)
        self.assertTrue(ps.beats(cell(9, 13, 15, 3, 2), base))
        for bad in (
            cell(10, 13, 15, 3, 2),
            cell(9, 14, 15, 3, 2),
            cell(9, 13, 16, 3, 2),
            cell(9, 13, 15, 3, 3),
        ):
            self.assertFalse(ps.beats(bad, base))
        with self.assertRaises(ValueError):
            ps.beats(dict(base, point_ns=dict(n=19)), base)
