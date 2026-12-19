"""Exact delivery boundaries, elapsed time and preservation of serial ownership."""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import random
import unittest

from clock_observer import station_cadence as c, station_delivery as d


def row(**kw: object) -> d.Delivery:
    return replace(
        d.Delivery(
            100,
            200,
            300,
            310,
            950,
            1000,
            140,
            150,
            720,
            740,
            ((320, 350), (700, 850)),
            True,
            0,
        ),
        **kw,
    )


class Accounting(unittest.TestCase):
    def test_two_paths_same_total(self):
        x = row()
        self.assertEqual(
            d.joins(x), dict(raw_floor=200, pair=740, flushed=850, analysis=1000)
        )
        self.assertEqual(
            d.components(x),
            dict(
                io=100,
                receipt=100,
                listen_setup=10,
                flush=180,
                wait_other=460,
                finish=50,
                late_group=0,
            ),
        )
        self.assertEqual(
            d.observer(x),
            dict(
                report=40, log_tail=10, delivery=590, pair_tail=0, processing_tail=260
            ),
        )
        self.assertEqual(d.leader(x), "observer")

    def test_final_receipt_can_follow_processing(self):
        x = row(delay=1200)
        self.assertEqual(d.components(x)["late_group"], 200)
        self.assertEqual(d.joins(x)["analysis"], 1200)
        self.assertEqual(d.joins(x)["flushed"], 1200)

    def test_controller_and_observer_can_finish_in_either_order(self):
        self.assertEqual(d.leader(row(received=210, delay=220)), "controller")
        self.assertEqual(d.leader(row(received=210, delay=300)), "tie")
        self.assertEqual(
            d.leader(
                row(
                    io=110,
                    controller=118,
                    report=140,
                    logged=140,
                    received=140,
                    delay=140,
                )
            ),
            "report_guard",
        )

    def test_no_flushes_or_empty_brackets(self):
        self.assertEqual(d.components(row(flushes=()))["flush"], 0)
        self.assertEqual(
            d.joins(row(received=200, delay=201, flushes=()))["flushed"], 310
        )
        self.assertEqual(d.components(row(flushes=((330, 330),)))["wait_other"], 640)

    def test_reject_bad_chronology(self):
        for override in (
            dict(start=True),
            dict(io=301),
            dict(listen=299),
            dict(wait=309),
            dict(processed=949),
            dict(received=951, delay=960),
            dict(delay=710),
            dict(logged=100),
            dict(report=151),
            dict(flushes=((330, 400), (390, 401))),
            dict(flushes=((300, 311),)),
            dict(flushes=((320, 960),)),
            dict(flushes=((340, 320),)),
            dict(flushes=((325, 325),) * 6),
            dict(flushes=((True, 325),)),
            dict(ok=0),
            dict(skipped=-1),
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                row(**override)

    def test_first_crossing_and_exposure_include_only_excess(self):
        x = row()
        a = d.exposure([x], 600)
        self.assertEqual(a["crossings"]["flush"], 1)
        self.assertEqual(a["excess"]["flush"], 150)
        self.assertEqual(a["excess"]["wait_other"], 100)
        self.assertEqual(a["excess"]["finish"], 50)
        self.assertEqual(a["excess_ticks"], 300)
        self.assertEqual(a["misses"]["pair"], 1)
        self.assertEqual(d.exposure([x], 640)["misses"]["pair"], 0)
        self.assertEqual(d.exposure([x], 900)["excess_ticks"], 0)
        self.assertEqual(d.exposure([x], 899)["crossings"]["finish"], 1)

    def test_brute_force_tail_budgets(self):
        rng = random.Random(1462)
        for _ in range(100):
            x = row(delay=rng.randrange(720, 1120))
            cut = rng.randrange(0, 1070)
            actual = d.exposure([x], cut)
            per_tick = []
            for key, a, b in d.intervals(x):
                per_tick.extend([key] * (b - a))
            for k in d.components(x):
                self.assertEqual(actual["excess"][k], per_tick[cut:].count(k))
                self.assertEqual(
                    actual["crossings"][k], int(per_tick[cut : cut + 1] == [k])
                )

    def test_invalid_or_empty_sets(self):
        for seq, cut in (([], 1), ([row()], -1), ([row()], True)):
            with self.assertRaises(ValueError):
                d.exposure(seq, cut)
        with self.assertRaises(ValueError):
            d.summary([])
        with self.assertRaises(ValueError):
            d.stats([False])

    def test_quantiles_are_order_statistics(self):
        self.assertEqual(
            d.stats(list(range(1, 1001))),
            dict(p50=500, p95=950, p99=990, p999=999, maximum=1000),
        )
        self.assertEqual(d.stats([123, 5])["p50"], 5)


class Brackets(unittest.TestCase):
    def test_exhaustive_small_masks(self):
        from itertools import product
        from itertools import groupby

        for n in range(1, 7):
            for mask in product((-1, 0, 1), repeat=n):
                for include_rejected in (True, False):
                    editable = [
                        i
                        for i, x in enumerate(mask)
                        if x == 0 or (include_rejected and x == -1)
                    ]
                    best = [0] * (len(editable) + 1)
                    for choice in product((0, 1), repeat=len(editable)):
                        trial = list(mask)
                        for i, v in zip(editable, choice, strict=True):
                            trial[i] = v
                        count = 0
                        for k, run in groupby(trial):
                            if k == 1:
                                count += max(0, (len(list(run)) - 1) * 2000000 - 500)
                        best[sum(choice)] = max(best[sum(choice)], count)
                    self.assertEqual(d.frontier(mask, include_rejected), best)

    def test_holes_and_busy_intersect(self):
        report = d.ceiling(
            [row(processed=2500100), row(skipped=1), row(ok=False), row(), row()]
        )
        self.assertEqual(report["slots"], 6)
        self.assertEqual(report["supported_ticks"], 1999500)
        self.assertEqual(report["rejected"], 1)
        self.assertEqual(report["skips"], 1)
        self.assertIsNone(report["minimum_any"])

    def test_optimistic_recovery_does_not_override_rejections(self):
        rows = [row() for _ in range(401)]
        rows[200] = row(ok=False)
        summary = d.ceiling(rows)
        self.assertEqual(summary["minimum_any"], 1)
        self.assertIsNone(summary["minimum_skips_only"])
        self.assertEqual(
            summary["supported_ticks"],
            d.play(rows, "analysis", True, True)["settled"]["supported_ticks"],
        )

    def test_already_sufficient_and_guard_limits(self):
        self.assertEqual(d.ceiling([row() for _ in range(201)])["minimum_any"], 0)
        for mask in ([], [True], [2], [0] * 257, [1] * 10001):
            with self.assertRaises(ValueError):
                d.frontier(mask, True)
        with self.assertRaises(ValueError):
            d.ceiling([row(skipped=2**53)])

    def test_distinct_peaks(self):
        x = row(io=200, processed=2000)
        y = row(io=300)
        a = d.summary([x, y])
        self.assertEqual(a["worst_analysis"]["ticks"]["controller_io"], 100)
        self.assertEqual(a["worst_floor"]["ticks"]["controller_io"], 200)


class Scheduling(unittest.TestCase):
    def test_discrete_age_limits(self):
        self.assertEqual((d.DEADLINE, d.CAP), (474750, 1237375))
        for peak in (474750, 474751, 1237375, 1237376, 1548133):
            x = d.budget(peak)
            self.assertEqual(x["period_possible"], peak <= 1237375)
            p = x["max_placement_ns"]

            def fits(n):
                return n + 25500 + Fraction(n + (1999999 + peak) * 100, 5000) < 100000

            self.assertTrue(fits(p))
            self.assertFalse(fits(p + 1))

    def test_fixed_schedule_keeps_busy_slots_and_late_rejections(self):
        slow = row(processed=2100100)
        rejected = replace(slow, ok=False)
        costs = d.play([slow, row(), rejected, row()], "pair", False, True)
        self.assertEqual(costs["slots"], 6)
        self.assertEqual(costs["busy"], 2)
        self.assertEqual(costs["rejected"], 1)
        self.assertEqual(costs["retained"], 3)
        self.assertEqual(
            d.play([slow, row(), rejected, row()], "pair", False, False)["slots"], 4
        )
        self.assertGreater(costs["immediate"]["longest_gap_ticks"], 1000000)

    def test_explicit_holes_do_not_double_charge(self):
        rows = [row(processed=2500100), row(skipped=1)]
        actual = d.play(rows, "pair", True, True)
        self.assertEqual(
            (actual["inherited"], actual["busy"], actual["slots"]), (1, 0, 3)
        )

    def test_analysis_matches_frozen_service(self):
        rows = [row(), row(skipped=2, ok=False), row(processed=4200100), row()]
        expected = c.response(
            5, [c.Service(x.processed - x.start, x.ok, x.skipped) for x in rows], True
        )
        self.assertEqual(d.play(rows, "analysis", True, True), expected)
        self.assertEqual(d.play(rows, "analysis", True, False), expected)

    def test_later_rejection_revokes_previous_tag_at_actual_decision(self):
        rows = [row(), row(ok=False, processed=800100), row()]
        frozen = d.play(rows, "pair", False, True)
        shorter = d.play(rows, "pair", False, False)
        self.assertGreater(
            frozen["immediate"]["supported_ticks"],
            shorter["immediate"]["supported_ticks"],
        )
        self.assertEqual(frozen["retained"], shorter["retained"])

    def test_validation_at_threshold(self):
        x = row(delay=474850)
        result = d.summary([x, replace(x, ok=False), row(delay=474851)])
        self.assertEqual(result["margin"]["0"], dict(fit=2, accepted_fit=1))
        self.assertEqual(result["margin"]["1000"]["fit"], 0)
        self.assertEqual(result["rejected"], 1)

    def test_unsupported_mode(self):
        with self.assertRaises(ValueError):
            d.play([row()], "unknown", False, True)
