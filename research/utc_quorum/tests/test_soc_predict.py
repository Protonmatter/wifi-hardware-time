"""Matched point predictions and event widths remain separate."""

from dataclasses import replace
import unittest

from clock_observer import soc_clock as sc, soc_predict as sp, soc_replay as sr
from .test_soc_clock import series


class Rates(unittest.TestCase):
    def test_constant_rate_and_common_warmup(self):
        rows = series(101)
        results = sp.compare(rows)
        for seconds, expected in ((1, 70), (5, 66), (60, 11), (120, 0)):
            h = results["tsf"][str(seconds)]
            self.assertEqual(h["scored"], expected)
            for m in sp.NAMES:
                self.assertEqual(h["methods"][m]["p95_ns"], 0 if expected else None)
        self.assertEqual(results["qpc"]["scored"], 70)
        for m in sp.NAMES:
            self.assertEqual(results["qpc"]["near"][m]["max_ns"], 0)
            self.assertGreater(results["qpc"]["far"][m]["max_ns"], 100_000)

    def test_target_mutation_and_future_changes(self):
        rows = series(85)
        base = sp.rates(rows, False)
        rows[45:] = [replace(r, tsf=r.tsf + 1000) for r in rows[45:]]
        self.assertEqual(sp.rates(rows, False)[:45], base[:45])
        for m in sp.NAMES:
            self.assertEqual(
                sp.error(rows[44], rows[45], base[44][m], False)[0], 10**15
            )

    def test_piecewise_agreement_and_disagreement(self):
        rows = series(40)
        for i in range(21, 40):
            rows[i] = replace(rows[i], tsf=rows[i].tsf + 10 * (i - 20))
        d = sp.rates(rows, False)
        self.assertEqual(d[30]["piecewise"], 10_000_000)
        self.assertNotEqual(d[30]["piecewise"], d[30]["rolling"])
        rows[31] = replace(rows[31], tsf=rows[31].tsf - 70)
        d = sp.rates(rows, False)
        self.assertEqual(d[31]["piecewise"], d[31]["rolling"])

    def test_reset_short_history_no_fallback(self):
        rows = series(60)
        rows.pop(29)
        result = sp.compare(rows)
        self.assertEqual(result["qpc"]["scored"], 0)
        self.assertIsNone(result["tsf"]["1"]["methods"]["rolling"]["median_ns"])


class Settlement(unittest.TestCase):
    def test_convergence_cannot_bridge_split_between_grid_points(self):
        rows = []
        for i in range(301):
            q = sc.HZ + i * (sc.HZ // 4)
            rows.append(sc.Tag(i + 1, q, q + 400, q + 450, q + 5, q // 10, q // 10))
        result = sr.grid_report(rows, [r.window for r in rows], 0, cuts=[122])
        self.assertEqual(result["boundary"], 0)
        self.assertIsNone(result["convergence_s"])

    def test_refuse_malformed_enclosure(self):
        rows = series(80)
        spans = [r.window for r in rows]
        with self.assertRaises(ValueError):
            sr.grid_report(rows, [list(spans[0]), *spans[1:]], 0)

    def test_precise_and_phase_sensitive(self):
        rows = series(350, width=400)
        low = sr.grid_report(rows, [r.window for r in rows], 0)
        high = sr.grid_report(rows, [r.window for r in rows], sc.HZ // 2)
        self.assertTrue(low["meets_thresholds"])
        self.assertFalse(high["meets_thresholds"])
        self.assertGreater(high["median_ns"], 100_000)
        self.assertEqual(low["planned"], low["settled"])
        self.assertIsNotNone(low["convergence_s"])

    def test_prefix_recovery_and_gap(self):
        rows = series(220)
        rows.pop(73)
        result = sr.evaluate(rows)
        earlier = result["grids"]["prefix"]["aligned"]
        strict = result["grids"]["reset"]["aligned"]
        self.assertLess(strict["settled"], earlier["settled"])
        self.assertGreater(strict["boundary"], 0)
        self.assertEqual(
            strict["planned"],
            sum(strict[k] for k in ("settled", "boundary", "inconsistent", "training")),
        )

    def test_quantized_and_strict_boundary(self):
        self.assertEqual(sr.width_stats([9_999_999, 10_000_000])["under_100"], 1)
        self.assertEqual(sr.width_stats([9_999_999, 10_000_000])["median_ns"], 100_000)
        with self.assertRaises(ValueError):
            sr.grid_report(series(3), [(1, 2)], 0)
        with self.assertRaises(ValueError):
            sr.grid_report(series(3), [(1, 2)] * 3, 0)

    def test_late_history_rejected_and_invalid_model(self):
        rows = series(81)
        rows[44] = replace(rows[44], soc=rows[44].soc - 1000)
        with self.assertRaises(sc.Incompatible):
            sr.evaluate(rows)
        with self.assertRaises(ValueError):
            sr.evaluate([replace(rows[0], ready=rows[1].lo), *rows[1:]])

    def test_age_exact_and_stale(self):
        rows = series(10, ppm=0)
        self.assertEqual(len(sc.segments([rows[0], replace(rows[3], seq=2)])), 1)
        self.assertEqual(
            len(sc.segments([rows[0], replace(rows[3], seq=2, lo=rows[3].lo + 1)])), 2
        )
