"""Independent exact checks for the B14.8A offline hypotheses."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction as F
from itertools import combinations, product
import random
import subprocess
import sys
import unittest

from clock_observer import clock_closure as cc
from verification import clock_closure_study as study, clock_archive as ca


def tags(offsets):
    return [
        cc.Tag(
            i + 1,
            10_000_000 * i,
            100 + 10_000_000 * i,
            10**15 + 1_000_000 * i + x,
            10**15 + 1_000_000 * i,
        )
        for i, x in enumerate(offsets)
    ]


class ClockModels(unittest.TestCase):
    def test_generated_controls_without_platform_clock(self):
        code = (
            "import sys; sys.modules['utc_quorum.exchange']=None; "
            "from verification import clock_closure_study as s; "
            "assert s.report(None,None)['qualified'] is False"
        )
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-c", code], check=True, timeout=20
        )

    def test_every_phase_every_tick_and_origin(self):
        for p in range(96):
            rows = [(n, (5 * n + p) // 96) for n in range(192)]
            self.assertEqual(cc.phases(rows), (p, p))
            for s in range(10):
                exact = [n for n in range(192) if (5 * n + p) // 96 == s]
                self.assertEqual(cc.inverse(s, p), (min(exact), max(exact)))
        self.assertEqual(cc.inverse(0, 48), (0, 9))
        self.assertIsNone(cc.phases([(0, 0), (96, 6)]))
        self.assertIsNone(cc.phases([(1, 1), (2, 0)]))
        for invalid in ([], [(2**32 - 1, 0), (1, 2)], [(1, 1), (1, 1)], [(True, 0)]):
            with self.assertRaises(ValueError):
                cc.phases(invalid)
        for s in (True, -1, 1.0):
            with self.assertRaises(ValueError):
                cc.inverse(s)

    def test_low_word_alias_and_hidden_tick_witness(self):
        s = 123456789000
        self.assertEqual((100 - s) % (2**32), (100 - (s + 2**32)) % (2**32))
        for p in (0, 48):
            a, b = cc.inverse(s, p)
            self.assertNotEqual(a, b)
            self.assertEqual((5 * a + p) // 96, (5 * b + p) // 96)
        self.assertNotEqual(cc.inverse(s), cc.inverse(s + 2**32))

    def test_visible_unit_discrimination(self):
        x, y = tags([0, 0])
        for dy, expected in [
            (1_000_000, (1, 0)),
            (19_200_000, (0, 1)),
            (2_000_000, (0, 0)),
        ]:
            result = cc.units([[x, replace(y, soc=x.soc + dy)]])
            self.assertEqual(
                (result["microsecond_compatible"], result["raw_19_2MHz_compatible"]),
                expected,
            )
        self.assertEqual(cc.units([[x], [y]])["edges"], 0)
        for fn in (cc.mapping, lambda r: cc.units([r])):
            with self.assertRaises(ValueError):
                fn([x, replace(y, seq=3)])

    def test_exact_affine_oracle(self):
        # A vertex is the slope through two box corners. Check a common
        # intercept directly, independently of the production pair scan.
        for offsets in product(range(-2, 3), repeat=3):
            rows = tags(offsets)
            boxes = [
                [
                    (2 * q.soc + dx, 2 * q.tsf + dy)
                    for dx, dy in product((-1, 1), repeat=2)
                ]
                for q in rows
            ]
            slopes = {
                F(v - y, u - x)
                for a, b in combinations(boxes, 2)
                for x, y in a
                for u, v in b
            }

            def valid(m):
                ranges = [[y - m * x for x, y in box] for box in boxes]
                return max(map(min, ranges)) <= min(map(max, ranges))

            result = cc.mapping(rows)
            self.assertEqual(result["affine_compatible"], any(map(valid, slopes)))
            self.assertEqual(result["fixed_compatible"], valid(F(1)))
        self.assertEqual(cc.mapping(tags([0, 3]))["extra_per_observation_ps"], 500000)

    def test_signed_uncertainty_and_validity(self):
        t = cc.Reading(1020, "bank1", 1, 3, "tsf", 10, 100, 2, (("common", 5),))
        g = replace(t, value=1100, origin="reference")
        o = replace(t, value=-81, origin="independent_offset", terms=())
        self.assertEqual(cc.closure(t, g, o, 10), (-5, 7))
        self.assertEqual(
            cc.closure(t, replace(g, terms=(("common", -5),)), o, 99), (-15, 17)
        )
        for changed in (
            dict(source="bank2"),
            dict(epoch=2),
            dict(event=4),
            dict(available=11),
            dict(expires=10),
            dict(origin="difference"),
            dict(origin="tsf"),
            dict(independent_ps=None),
            dict(terms=(("e", 1), ("e", 2))),
        ):
            with self.assertRaises(ValueError):
                cc.closure(t, g, replace(o, **changed), 10)

    def test_two_offset_chain_and_wrong_generation(self):
        t = cc.Reading(100, "map", 1, 3, "tsf", 0, 4, 0)
        q = replace(t, value=400, origin="reference")
        d = replace(t, value=-310, origin="global_offset", terms=(("drift", 7),))
        o = replace(t, value=10, origin="independent_offset", terms=(("drift", -7),))
        self.assertEqual(cc.closure(t, q, o, 1, global_offset=d), (0, 0))
        self.assertEqual(
            cc.closure(t, q, o, 1, global_offset=replace(d, value=-309)), (-1, -1)
        )
        for bad in [
            replace(d, epoch=2),
            replace(d, origin="unknown"),
            replace(d, expires=1),
        ]:
            with self.assertRaises(ValueError):
                cc.closure(t, q, o, 1, global_offset=bad)

    def test_identical_reports_distinct_mechanisms(self):
        cases = cc.mechanisms()
        self.assertEqual(len(cases), 5)
        self.assertTrue(all(v["words"] == [120, 100] for v in cases.values()))
        self.assertIsNone(cases["calculated"]["instrument"])
        self.assertFalse(cases["cached"]["instrument"]["fresh_window"])
        for name, sign in (("tsf_first", -1), ("tsf_last", 1)):
            v = cases[name]["instrument"]
            self.assertEqual(v["skew_ps"], [sign * 8 * cc.PS] * 2)
            self.assertFalse(v["zero_possible"])
        self.assertFalse(cases["shared"]["instrument"]["atomic_established"])

    def test_thresholds_and_consistency(self):
        for limit in (1, 5, 25):
            for d in (-1, 0, 1):
                t = limit * cc.PS + d
                result = cc.paired_windows((0, t), (0, 0), 0, t)
                self.assertEqual(result["fits_us"][str(limit)], d <= 0)
        with self.assertRaises(ValueError):
            cc.paired_windows((3, 1), (0, 2), 0, 2)
        with self.assertRaises(ValueError):
            study.report(None, [])
        self.assertFalse(study.report(None, None)["qualified"])

    def test_missing_and_opposing_middle(self):
        def event(n, x=0):
            return cc.Group(n, n * 100000 + x, n * 100000)

        a, v, b = event(1), event(2, 300), event(3)
        (result,) = cc.excursions([a, v, b], {1, 3})
        low, high = result["excess_attoseconds"]
        self.assertTrue(0 < low < 300 * 10**12 < high)
        self.assertEqual((result["entering"], result["leaving"]), ("high", "low"))
        (second,) = cc.excursions([a, event(2), b], {1, 3})
        self.assertFalse(study.intersection([result, second])["feasible"])
        for value in range(-400, 401):
            corrected = event(2, 300 - value)

            def possible(x, y):
                dt, ds = y.tsf - x.tsf, y.soc - x.soc
                lo = F(1000037, 10**6) * F(4999, 5000) * (ds - 1) - 26
                hi = F(1000039, 10**6) * F(5001, 5000) * (ds + 1) + 26
                return lo <= dt <= hi

            ok = possible(a, corrected) and possible(corrected, b)
            self.assertEqual(ok, low <= value * 10**12 <= high)
        for schedule in ({2, 3}, {1, 2}, {1, 4}):
            with self.assertRaises(ValueError):
                cc.excursions([a, v, b], schedule)

    def test_causal_value_independent_of_valid_soc_words(self):
        results = []
        for s in (100, 5000, 2**32 + 40):
            rows = [
                dict(
                    kind="report",
                    raw_timestamp=100,
                    vdev=0,
                    tsf_raw=150,
                    tsf_low=150,
                    tsf_high=0,
                ),
                dict(kind="soc_timer", raw_timestamp=101, soc_timer_raw=s, g_tsf_raw=0),
                dict(
                    kind="delay",
                    raw_timestamp=102,
                    vdev=0,
                    tsf_delay_raw=(150 - s) & ca.MASK,
                ),
            ]
            self.assertEqual(
                rows[2]["tsf_delay_raw"],
                (rows[0]["tsf_raw"] - rows[1]["soc_timer_raw"]) % 2**32,
            )
            if sys.platform == "win32":
                from clock_observer import capture_records as cr

                _, groups = cr.parse(rows, [dict(r, received_qpc=110) for r in rows])
                self.assertEqual(groups[0].soc, s)
            results.append(
                cc.causal_excess(50, rows[0]["raw_timestamp"], 10, rows[0]["tsf_raw"])
            )
        self.assertEqual(len(set(results)), 1)
        self.assertGreater(results[0], 0)

    def test_causal_contact_and_independent_reference(self):
        for h in (49999, 50000, 50001):
            self.assertEqual(
                cc.causal_excess(1, h, 5, 5032), (50000 - h) * 100020000000
            )
        rng = random.Random(148)
        for _ in range(1000):
            t = rng.randrange(10**9)
            d = rng.randrange(1, 10**8)
            bound = F(t + 1, 10) * F(5001, 5000) + 26
            self.assertEqual(
                cc.causal_excess(1, t + 1, 20, d + 20), (d - bound) * 10**12
            )
        with self.assertRaises(ValueError):
            cc.causal_excess(1, 0, 5, 20)
