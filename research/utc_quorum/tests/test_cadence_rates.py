"""Necessary interval evidence from actual tags, separate from generated motion."""

from dataclasses import replace
from fractions import Fraction as F
from math import ceil
from random import Random
import unittest

from clock_observer import cadence_rates as r, station_cadence as c
from .test_capture_phase import changing


class Floors(unittest.TestCase):
    def test_interpolation_same_phase_and_strict_threshold(self):
        from .test_capture_phase import sample

        # Clock TSF increments in lockstep with the two ps histories.
        rows = [replace(sample(i).tag, tsf=(i + 1) * 1_000_000) for i in range(4)]
        ps = [i * 1_000_000 * 1_000_000 for i in range(4)]
        shift = [a + 200_000_000 for a in ps]
        self.assertEqual(r.separation(rows, (ps, shift), ps[1]), (100_000, False))
        self.assertEqual(
            r.separation(rows, (ps, [a + 1 for a in shift]), ps[1]), (100_000, True)
        )
        self.assertEqual(r.separation(rows, (ps, ps), ps[1]), (0, False))
        with self.assertRaises(ValueError):
            r.separation(rows, (ps, shift), 0)

    def test_segmented_interpolation_never_bridges(self):
        rows = [v.tag for v in changing(12)]
        clean = r.interpolate(rows)
        self.assertEqual([v["hz"] for v in clean], list(c.FREQUENCIES))
        for arm in clean:
            self.assertEqual(arm["planned"], arm["generated"])
            self.assertGreater(arm["above_200us"], 0)
        del rows[5]
        for arm in r.interpolate(rows):
            self.assertGreater(arm["gap_events"], 0)
            self.assertEqual(
                arm["planned"], arm["generated"] + arm["infeasible"] + arm["gap_events"]
            )

    def test_infeasible_path_stays_unknown(self):
        rows = [
            replace(v.tag, hi=v.tag.lo + 40, command=v.tag.lo + 10) for v in changing(5)
        ]
        for cell in r.interpolate(rows):
            self.assertEqual(cell["generated"], 0)
            self.assertIsNone(cell["median_floor_ns"])
            self.assertGreater(cell["infeasible"], 0)

    def test_every_ordered_pair(self):
        rows = [t.tag for t in changing(42)]
        rows = [replace(t, tsf=t.tsf - 43 * i) for i, t in enumerate(rows)]
        result = r.assess(rows)
        for name in ("host", "simultaneous"):
            lows = []
            highs = []
            for i, a in enumerate(rows):
                for b in rows[i + 1 :]:
                    lo = F(b.lo - a.hi - 1, 10)
                    hi = F(b.hi + 1 - a.lo, 10)
                    if name == "simultaneous":
                        lo = max(lo, F((b.soc - a.soc - 1) * 1_000_037, 10**6))
                        hi = min(hi, F((b.soc - a.soc + 1) * 1_000_039, 10**6))
                    y = b.tsf - a.tsf
                    lows.append((y - 26) / hi - 1)
                    highs.append((y + 26) / lo - 1)
            v = result[name]
            self.assertEqual(v["pairs"], 861)
            self.assertEqual(
                v["nominal_min_ppt"], ceil(max(0, max(lows), -min(highs)) * 10**12)
            )
            self.assertEqual(
                v["centered_min_ppt"], ceil(max(0, max(lows) - min(highs)) * 10**12 / 2)
            )
            for ppm in c.RATES:
                n = sum(
                    1
                    for a, b in zip(lows, highs)
                    if a > F(ppm, 10**6) or b < -F(ppm, 10**6)
                )
                self.assertEqual(v["excluded"][str(ppm)], n)

    def test_gaps_and_unknown(self):
        rows = [t.tag for t in changing(10)]
        del rows[3]
        data = r.assess(rows)
        self.assertEqual(data["host"]["pairs"], 18)
        rows = [replace(a, seq=i * 3 + 1) for i, a in enumerate(rows)]
        self.assertIsNone(r.assess(rows)["host"]["nominal_min_ppt"])

    def test_inconsistent_soc(self):
        a, b = [t.tag for t in changing(2)]
        with self.assertRaises(ValueError):
            r.assess([a, replace(b, soc=b.soc + 5000)])

    def test_signed_opposite_motion(self):
        rows = [t.tag for t in changing(51)]
        shifted = [replace(t, tsf=t.tsf + abs(i - 25) * 80) for i, t in enumerate(rows)]
        z = r.assess(shifted)["simultaneous"]
        self.assertGreater(z["centered_min_ppt"], 70_000_000)
        self.assertGreater(z["excluded"]["50"], 0)

    def test_exact_endpoint_equality(self):
        x, y = [t.tag for t in changing(2)]
        # The upper compatible slope is exactly -50 ppm.
        y = replace(
            y,
            soc=x.soc + 999963,
            lo=x.hi + 1 + 10**7,
            command=x.hi + 1 + 10**7 + 5,
            hi=x.hi + 1 + 10**7 + 3000,
            tsf=x.tsf + 999924,
        )
        self.assertEqual(r.assess([x, y])["host"]["excluded"]["50"], 0)
        self.assertEqual(
            r.assess([x, replace(y, tsf=y.tsf - 1)])["host"]["excluded"]["50"], 1
        )

    def test_deterministic_controls(self):
        rng = Random(145)
        for _ in range(15):
            rate = rng.choice(c.RATES)
            for truth in (rate, -rate):
                self.assertEqual(
                    r.generated(rng.choice(c.FREQUENCIES), truth, rate)["outside"], 0
                )
        for truth in (43, -43):
            self.assertGreater(r.generated(1, truth, 2)["outside"], 0)
        with self.assertRaises(ValueError):
            r.generated(1, True, 2)
