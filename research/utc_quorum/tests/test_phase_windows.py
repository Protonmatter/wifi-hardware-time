"""Exact bounds for withheld phase, cadence and two-clock histories."""

from dataclasses import replace
from fractions import Fraction as F
from itertools import product
import random
import unittest

from clock_observer import phase_windows as pw, soc_clock as sc
from .test_capture_phase import changing, sample


def brute(rows, q):
    # A lower bound from every endpoint placement, including a point in a window.
    candidates = []
    for choices in product((0, 1), repeat=len(rows)):
        low = []
        high = []
        for tag, index in zip(rows, choices):
            x = tag.window[index]
            d = q - x
            v = F(d, 10)
            jitter = abs(F(d, 50000))
            low.append(tag.tsf - 25 + v - jitter)
            high.append(tag.tsf + 26 + v + jitter)
        candidates.append((max(low), min(high)))
    gap = max(F(0), min(v for _, v in candidates) - max(v for v, _ in candidates))
    return gap * 50000


class Geometry(unittest.TestCase):
    def test_exhaustive_oracle(self):
        rng = random.Random(144)
        for _ in range(10):
            rows = [
                sample(i, rng.randrange(400, 4000), extra=rng.randrange(0, 1800)).tag
                for i in range(5)
            ]
            queries = [
                rows[0].lo,
                rows[1].command,
                rows[-1].hi + 1,
                rows[2].lo + 5_000_000,
            ]
            self.assertEqual(
                pw.common(rows, queries), [brute(rows, q) for q in queries]
            )

    def test_wide_phase_is_inconclusive_without_rate_link(self):
        rows = [r.tag for r in changing(22)]
        data = pw.floors(rows)
        self.assertEqual(data["aligned"]["eligible"], len(sc.grid(rows, 0)))
        self.assertEqual(data["shifted"]["median_lower_ns"], 0)
        data = pw.floors(rows, coupled_bound=True)
        self.assertGreater(
            data["shifted"]["median_lower_ns"], data["aligned"]["median_lower_ns"]
        )
        del rows[10]
        self.assertGreater(pw.floors(rows)["shifted"]["gaps"], 0)

    def test_coupled_lower_bound_against_all_pairs(self):
        rows = [r.tag for r in changing(10)]
        for q, v in zip(
            sc.grid(rows, sc.HZ // 2),
            pw.coupled(rows, sc.grid(rows, sc.HZ // 2)),
            strict=True,
        ):
            # Construct exact placements at a fixed delay from the first command,
            # advancing with the observed SoC steps at +38 ppm.
            h = [
                rows[0].command + 1000 + F((r.soc - rows[0].soc) * 1_000_038, 100_000)
                for r in rows
            ]
            self.assertTrue(all(r.lo <= t <= r.hi + 1 for t, r in zip(h, rows)))
            bound = min(
                (51 + a.tsf - b.tsf) * 10**6
                + 100_000 * (h[j] - h[i])
                + 20 * (abs(q - h[i]) + abs(q - h[j]))
                for i, a in enumerate(rows)
                for j, b in enumerate(rows)
            )
            self.assertGreater(v, 0)
            self.assertLessEqual(v, bound)

    def test_single_point_segments_stay_empty(self):
        tags = [replace(v.tag, seq=i * 2 + 1) for i, v in enumerate(changing(5))]
        for lane in pw.floors(tags, coupled_bound=True).values():
            self.assertIsNone(lane["median_lower_ns"])
            self.assertEqual(lane["planned"], lane["gaps"])

    def test_max_shift_and_ps_cut(self):
        rows = [sample(i, width=2300).tag for i in range(20)]
        # 2600 ticks from submission and 2300 from command, losing 5 us per side.
        self.assertEqual(pw.witness(rows, [], False)["translation_ps"], 250_000_000)
        self.assertEqual(pw.witness(rows, [], True)["translation_ps"], 220_000_000)
        exact = [sample(i, width=2100).tag for i in range(20)]
        self.assertEqual(pw.witness(exact, [], True)["sample_above_100"], 0)
        self.assertFalse(
            pw.witness([sample(i, width=50).tag for i in range(10)], [], True)[
                "feasible"
            ]
        )

    def test_beacon_is_a_separate_test(self):
        rows = [r.tag for r in changing(30)]
        at = rows[4].hi + 1
        old = pw.witness(rows, [], True)
        b = pw.witness(
            rows, [(at, rows[4].tsf + 10_000), (rows[-1].hi + 2, rows[-1].tsf)], True
        )
        self.assertEqual(b["cached"]["outside"], 1)
        self.assertEqual(b["cached"]["both_late_1ms"], 1)
        self.assertEqual(b["translation_ps"], old["translation_ps"])
        self.assertEqual(b["events_above_100"], old["events_above_100"])

    def test_tight_cadence_deadline_exactly(self):
        for p in (0, 10_000, 25_000, 40_000, 50_000):
            d = pw.max_age(p)
            self.assertLess(25_500 * 5000 + 5001 * p + d, 100_000 * 5000)
            self.assertEqual(25_500 * 5000 + 5001 * p + d + 1, 100_000 * 5000)
        for v in (False, -1, 2.5, 100_000):
            with self.assertRaises(ValueError):
                pw.max_age(v)

    def test_no_future_window_as_prior(self):
        rows = [r.tag for r in changing(20)]
        first = pw.forward(rows, False)
        rows[-1] = replace(rows[-1], hi=rows[-1].hi - 10)
        self.assertEqual(first[:-1], pw.forward(rows, False)[:-1])
        rows[6] = replace(rows[6], soc=rows[6].soc - 1000)
        with self.assertRaises(ValueError):
            pw.forward(rows, False)

    def test_consistent_timing_but_missing_index(self):
        rows = [r.tag for r in changing(10)]
        del rows[5]
        with self.assertRaises(ValueError):
            pw.forward(rows, True)

    def test_phase_profile_retains_preregistered_grids(self):
        rows = [r.tag for r in changing(60)]
        del rows[25]
        result = pw.sweep(rows)
        self.assertEqual(list(result), [str(i) for i in range(0, 1000, 50)])
        controls = pw.floors(rows, coupled_bound=True)
        self.assertEqual(result["0"], controls["aligned"])
        self.assertEqual(result["500"], controls["shifted"])
        for row in result.values():
            self.assertEqual(row["planned"], row["eligible"] + row["gaps"])

    def test_two_histories_preserve_intervals_at_translation_limit(self):
        rows = [r.tag for r in changing(50)]
        offset = pw.witness(rows, [], True)["translation_ps"]
        a, b = sc._paths(rows, True)
        self.assertTrue(all(lo + offset <= hi for lo, hi in zip(a, b)))
        self.assertTrue(
            any(t + offset + 1 > r.hi * 100_000 - 5_000_000 for t, r in zip(a, rows))
        )
