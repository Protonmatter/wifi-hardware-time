"""Causality and coverage tests with no acquisition."""

from dataclasses import replace
import unittest

from clock_observer import residual_series as rs
from clock_observer.model import Model
from clock_observer.station import Tsf
from tests.test_clock_observer import row


def stream(rows, labels=None, arrivals=None):
    m = Model()
    epochs = []
    for v in rows:
        p = m.push(v)
        epochs.append(p.epoch if p.state != "invalid" else 0)
    return rs.windows(
        rows, epochs if labels is None else labels, 4, 301, 4, arrivals=arrivals
    )


def radio(offset=0):
    return [
        Tsf(
            i + 1,
            (i + 1) * 1_000_000 + i * offset,
            (i + 1) * 10_000_000,
            (i + 1) * 10_000_000 + 10,
            (i + 1) * 10_000_000 + 1000,
        )
        for i in range(180)
    ]


class Series(unittest.TestCase):
    def setUp(self):
        self.rows = [row(i, i * 1000) for i in range(301)]

    def test_future_mutation_leaves_cut_unchanged(self):
        series = stream(self.rows)
        old = rs.prepare(series)
        self.assertEqual(old[124].fit.rolling, 4_000_000)
        for i in (124, 125, 144, 200):
            changed = list(self.rows)
            changed[i] = row(i, 10_000_000, nominal=10_000_999)
            self.assertEqual(rs.prepare(stream(changed))[124], old[124])
        cut = self.rows[124]
        change = list(self.rows)
        change[124] = replace(
            cut, available=cut.available + 123_000, nominal=10_001_000
        )
        new = stream(change)
        self.assertEqual(rs.prepare(new)[124], old[124])
        self.assertNotEqual(series.span(124, 144).signal, new.span(124, 144).signal)
        self.assertEqual(series.span(124, 144).raw, new.span(124, 144).raw)
        self.assertEqual(old, rs.prepare(stream(self.rows)))

    def test_reacquire_after_step_miss_power_or_query_failure(self):
        for bad in ("step", "miss", "power", "query", "tag"):
            rows = list(self.rows)
            labels = None
            if bad == "step":
                rows[145] = row(145, 8_000_000)
            elif bad == "miss":
                del rows[145]
            elif bad == "query":
                rows[145] = replace(rows[145], disabled=True)
            elif bad == "power":
                rows[145] = replace(rows[145], power="battery")
            else:
                labels = [1 if i < 145 else 2 for i in range(301)]
            s = stream(rows, labels)
            f = rs.prepare(s)
            self.assertIn(144, f)
            self.assertNotIn(148, f)
            self.assertIn(280, f)
            self.assertFalse(s.supports(144, 164))

    def test_future_query_does_not_correct_its_own_wall(self):
        a = stream(self.rows)
        b = list(self.rows)
        b[144] = replace(b[144], nominal=10_005_000)
        self.assertEqual(a.span(124, 144), stream(b).span(124, 144))

    def test_shared_grid_and_late_receipt(self):
        a = stream(self.rows)
        decisions = rs.prepare(a)
        self.assertNotIn(120, decisions)
        self.assertIn(124, decisions)
        arrivals = [w.available for w in self.rows]
        arrivals[123] = self.rows[124].reads[0][0]
        self.assertNotIn(124, rs.prepare(stream(self.rows, arrivals=arrivals)))
        report = rs.run(a)
        self.assertEqual(report["forecasts"], 45)
        self.assertEqual(report["cuts"], {"history_unavailable": 31, "ready": 45})
        for entry in report["horizons"]:
            self.assertEqual(entry["planned"], 76)
            self.assertEqual(sum(entry["disposition"].values()), 76)
            self.assertEqual(entry["open"]["n"], entry["assisted"]["n"])
        self.assertEqual(report["horizons"][0]["assisted"]["n"], 40)
        self.assertEqual(report["horizons"][-1]["open"]["n"], 0)

    def test_station_support_uses_sequence_and_actual_arrival(self):
        records = radio(-40)
        a = rs.station(records, 10**7, 180)
        f = rs.prepare(a)
        self.assertEqual(f[31].fit.adaptive, -40_000_000)
        self.assertEqual(a.span(31, 36).signal.score(f[31].fit.adaptive).point, 0)
        records[29] = replace(records[29], available_qpc=records[31].lower_qpc)
        self.assertNotIn(31, rs.prepare(rs.station(records, 10**7, 180)))
        del records[65]
        b = rs.station(records, 10**7, 180)
        self.assertFalse(b.supports(60, 70))
        self.assertNotIn(70, rs.prepare(b))
        self.assertIn(105, rs.prepare(b))
        with self.assertRaises(ValueError):
            rs.station(records + records[-1:], 10**7, 180)

    def test_long_gap_with_contiguous_sequence_requires_fresh_history(self):
        samples = radio()
        samples[40:] = [
            replace(
                v,
                lower_qpc=v.lower_qpc + 10**8,
                upper_qpc=v.upper_qpc + 10**8,
                available_qpc=v.available_qpc + 10**8,
                tsf_us=v.tsf_us + 10**7,
            )
            for v in samples[40:]
        ]
        series = rs.station(samples, 10**7, 180)
        self.assertFalse(series.supports(38, 43))
        forecasts = rs.prepare(series)
        self.assertFalse(any(i in forecasts for i in range(40, 71)))
        self.assertIn(71, forecasts)
        self.assertEqual(rs.run(series)["segments"], 2)

    def test_late_delivery_skips_cut_but_preserves_frozen_rate(self):
        samples = radio()
        samples = [
            replace(v, tsf_us=v.tsf_us + 10 * max(0, i - 32))
            for i, v in enumerate(samples)
        ]
        samples[39] = replace(samples[39], available_qpc=samples[40].lower_qpc)
        forecasts = rs.prepare(rs.station(samples, 10**7, 180))
        self.assertNotIn(40, forecasts)
        self.assertNotEqual(forecasts[41].fit.rolling, 0)
        self.assertEqual(forecasts[41].fit.frozen, forecasts[39].fit.frozen)

    def test_worker_and_endpoint_denominators(self):
        records = {
            v.slot: rs.Release(
                v.best[0], "stale" if v.slot < 130 else "expired", None, None
            )
            for v in self.rows
        }
        records[124] = replace(
            records[124], status="ok", guard=140000, expiry=records[124].event + 1000
        )
        s = rs.windows(
            self.rows, [1] * 301, 4, 301, 4, workers=[False] * 301, releases=records
        )
        out = rs.run(s)
        cell = out["horizons"][0]
        self.assertEqual(cell["synthetic_releases"]["end_expired"], 40)
        self.assertEqual(cell["synthetic_releases"]["original_expired_at_end"], 1)
        for lane in ("open", "assisted"):
            self.assertEqual(cell["by_worker"]["worker"][lane]["n"], 0)
            self.assertEqual(cell["by_worker"]["other"][lane]["n"], 40)
        self.assertEqual(
            out["illustrative_last_valid_ns"]["median2"] + 2,
            out["illustrative_first_invalid_ns"]["median2"],
        )

    def test_frozen_resets_on_boundary(self):
        rows = [row(i, i * 1000 if i < 145 else -i * 2000) for i in range(301)]
        f = rs.prepare(stream(rows, [1 if i < 145 else 2 for i in range(301)]))
        self.assertEqual(f[124].fit.frozen, 4_000_000)
        self.assertEqual(f[280].fit.frozen, -8_000_000)
