"""Order experiment geometry, disjoint reads, thresholds and CPU ties."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer.model import SCALE
from clock_observer.order_evidence import project
from clock_observer.read_order import prediction_fields, latency, limits
from tests.test_transitions_series import synthetic


class Numerics(unittest.TestCase):
    def test_all_positions_and_no_reuse(self):
        rows = synthetic(3).record.rows
        raw = [
            replace(a, reads=(*a.reads, (a.begin - 10, a.begin - 9, 1))) for a in rows
        ]
        for pos in range(1, 9):
            v = project(raw, [[0, pos]] * 2)
            self.assertEqual(v[0].reads, raw[0].reads[:7])
            self.assertEqual(
                v[4].reads, tuple(x for j, x in enumerate(raw[4].reads, 1) if j != pos)
            )
            self.assertTrue(set(v[4].reads).isdisjoint(v[5].reads))
        with self.assertRaises(ValueError):
            project(raw, [[1, 8]] * 2)

    def test_half_separation_and_strict_transfer(self):
        for delta, limit, remaining in (
            (0, None, None),
            (F(1, 2), 0, None),
            (10, 4, None),
            (F(21, 2), 5, 0),
            (12, 5, 0),
            (F(12000001, 10**6), 6, 1),
        ):
            a, b = limits(F(delta))
            self.assertEqual((a, b), (limit, remaining))
        with self.assertRaises(ValueError):
            limits(F(-1))

    def test_one_shared_target_and_outward_rounding(self):
        v = prediction_fields(F(0), F(11), F(7), F(3, 2))
        self.assertEqual(v["resolved"], "unresolved")
        self.assertEqual(v["transfer_ns"], 0)
        self.assertEqual(v["interval_fs"]["intersection"], [-5500000, -2500000])
        self.assertEqual(prediction_fields(F(0), F(11), F(7), F(1))["resolved"], "win")
        self.assertEqual(prediction_fields(F(0), F(0), F(7), F(1))["resolved"], "equal")
        z = prediction_fields(F(1, 3), F(2, 3), F(1), F(1, 3))
        self.assertEqual(z["interval_fs"]["single"], [SCALE // 3, SCALE])

    def test_lagged_cpu_quartiles_use_distinct_slots(self):
        data = [
            dict(
                run=1,
                k=i,
                latency=dict(
                    widths_ns=[1000 + i] + [100] * 7,
                    gaps_ns=[2] * 7,
                    span_ns=2200,
                    late_ns=i,
                    cpu_permille=None if i == 8 else 10,
                ),
            )
            for i in range(9)
        ]
        stats = latency(data[::-1])
        self.assertEqual(stats["cpu_low"]["count"], 2)
        self.assertEqual(stats["cpu_low"]["first_p95_ns"], 1001)
        self.assertEqual(stats["cpu_high"]["first_p95_ns"], 1007)
        self.assertEqual(stats["cpu_missing"], 1)
        self.assertEqual(stats["paired_excess_median_ns"], 904)
