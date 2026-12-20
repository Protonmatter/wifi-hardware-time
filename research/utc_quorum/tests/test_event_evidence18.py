"""Offline B14.18B proofs, boundary tests and independent numerical checks."""

from dataclasses import replace
from fractions import Fraction as F
from itertools import product
import json
import unittest
from unittest.mock import patch

from clock_observer import event_evidence18 as e
from clock_observer.joint_replay import Window
from tests.test_recent_anchors import window


def examples() -> list[Window]:
    # Synthetic counters, with the previously reported narrow width and delay.
    x = window(0)
    y = window(1, width=1983, delay=239917)
    z = window(2, delay=250000)
    return [replace(x, stop=y.q), replace(y, stop=z.q), z]


def upper(rate: int, t: F) -> F:
    """Microseconds of excess via full parabola minus overshoot area."""
    excess = max(F(0), rate + 800 * t - 200)
    return rate * t + 400 * t * t - excess * excess / 1600


class EvidenceTests(unittest.TestCase):
    def test_pair_is_not_sufficiency(self) -> None:
        self.assertFalse(e.separates(F(0), F(0)))
        self.assertFalse(e.separates(F(100), F(50)))
        self.assertTrue(e.separates(F(100), F(40)))
        self.assertFalse(e.separates(F(72), F(40)))
        self.assertFalse(e.separates(F(198299999), F(198299999, 2)))
        self.assertTrue(e.separates(F(198299999), F(99149999)))
        for x in json.loads("[true, 1.0, -1]"):
            with self.assertRaises(ValueError):
                e.separates(x, F(0))

    def test_history_and_strict_limits(self) -> None:
        report = e.session(examples())
        self.assertEqual(report["modified_prefixes"], 2)
        self.assertEqual(report["nominal_prefixes"], 1)
        self.assertEqual(report["moved"], 1)
        self.assertEqual(F(report["moved_min_gap_us"]), F("200.099997"))
        for k, v in report["variants"].items():
            self.assertEqual(
                v["excluded"], report["eligible"] - (56877 if k == "nominal" else 0)
            )
        (case,) = report["exceptional"]
        self.assertEqual(F(case["critical_ppm"]), F(12165448951, 2389255000))
        self.assertEqual(
            case["placement_test_ps"]["below_equal_above"], [True, False, False]
        )
        self.assertTrue(8000 < F(case["critical_endpoint_ps"]) < 8200)
        self.assertEqual(
            [r["strict_ticks"] for r in case["rates"]], [56877, 908, 0, 0, 0, 0]
        )
        self.assertEqual(
            [r["interior_ticks"] for r in case["rates"]], [56878, 909, 0, 0, 0, 0]
        )
        for row in case["rates"]:
            self.assertEqual(row["guarded_ticks"], 0)
            self.assertGreaterEqual(F(row["first_fail_us"]), 200)
            if row["strict_ticks"]:
                self.assertLess(F(row["last_pass_us"]), 200)
            else:
                self.assertIsNone(row["last_pass_us"])
        self.assertFalse(report["qualified"])
        self.assertEqual(json.loads(json.dumps(report)), report)

    def test_epoch_and_suffix(self) -> None:
        x, y, z = examples()
        first = e.session([x, y])
        self.assertEqual(first["exceptional"], e.session([x, y, z])["exceptional"])
        fresh = e.session([x, y, replace(z, epoch=2)])
        self.assertEqual(fresh["epochs"], 2)
        self.assertEqual(fresh["moved"], 0)
        self.assertEqual(fresh["modified_prefixes"], 1)
        self.assertIsNone(fresh["moved_min_gap_us"])
        self.assertEqual(e.session([x])["exceptional"], [])

    def test_unrealized_witness_refuses(self) -> None:
        x, y, z = examples()
        for bad in (
            [],
            [y],
            [y, x],
            [x, replace(y, epoch=2)],
            [x, replace(y, q=y.p.hi)],
            [x, replace(y, stop=y.q)],
            [x, y, replace(z, p=replace(z.p, hi=z.p.lo + 1983))],
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                e.session(bad)
        for rate, dt, tsf in [
            (201, 10**12, 1000000),
            (50, 10**11, 100000),
            (0, 10**12, 1000150),
        ]:
            with self.assertRaises(ValueError):
                e._interval(dt, tsf, F(rate))
        with self.assertRaises(ValueError):
            e._segment(x, y, 10**12)
        with (
            patch.object(e.motion, "pulse", return_value=(F(1, 2), F(1), F(0))),
            self.assertRaises(ArithmeticError),
        ):
            e._interval(10**12, 1000000)

    def test_finite_difference(self) -> None:
        self.assertEqual(e.phase_radius(50_000_000_000, 0, 0, e.US), 40)
        self.assertEqual(e.phase_radius(50_000_000_000, 0, 25 * e.US, e.US), 540)
        for args in [(0, 0, 0, 0), (1, True, 0, 0), (1, 0, -1, 0)]:
            with self.assertRaises(ValueError):
                e.phase_radius(*args)

    def test_grid_against_overshoot_formula(self) -> None:
        result = e.controls()
        self.assertEqual(json.loads(json.dumps(result)), result)
        rows = result["budgets"]
        self.assertEqual(len(rows), 96)
        self.assertEqual(
            len({(r["placement_us"], r["rate_ppm"], r["jump_us"]) for r in rows}), 96
        )
        for row in rows:
            p, r, j = row["placement_us"], row["rate_ppm"], row["jump_us"]

            def diameter(age: int) -> F:
                return (
                    2 * p
                    + 1
                    + 2 * j
                    + sum(upper(r, F(age + s * p * 10, 10**7)) for s in (-1, 1))
                )

            for prefix, target in [("", 200), ("guarded_", 199)]:
                last = row[prefix + "last_age_ticks"]
                if last >= 0:
                    self.assertGreaterEqual(last, 10 * p)
                    self.assertLess(diameter(last), target)
                    self.assertGreaterEqual(diameter(last + 1), target)
                else:
                    self.assertGreaterEqual(diameter(10 * p), target)
                self.assertEqual(row[prefix + "spacing_ticks"], max(-1, last - 230000))
                self.assertEqual(
                    row[prefix + "one_miss_ticks"], max(-1, (last - 230000) // 2)
                )

    def test_asymmetric_and_saturation(self) -> None:
        for low, high in [(-180, -50), (11, 25), (-200, 200), (80, 80)]:
            b = e.Band(0, 50 * e.US, low, high, 25)
            for point, side in product(
                ((200 - high) * e.PS // 800, (200 + low) * e.PS // 800 + b.late),
                (-1, 0, 1),
            ):
                q = max(b.late, point + side)
                a = F(q, e.PS)
                c = F(q - b.late, e.PS)
                bottom, top = b.endpoints(q)
                self.assertEqual(bottom / e.US, c * 10**6 - 25 - upper(-low, c))
                self.assertEqual(top / e.US, a * 10**6 + 26 + upper(high, a))
        self.assertEqual(e.Band(0, 0, -200, 200, 0).supported(0, 10**7), 4975000)
        with (
            patch.object(e.slew, "area", return_value=1),
            self.assertRaises(ArithmeticError),
        ):
            e.Band(0, 0, 0, 0, 0).width(0)

    def test_malformed_band(self) -> None:
        for args in [
            (1, 0, 0, 0, 0),
            (0, 1, 10, 0, 0),
            (0, 0, False, 1, 0),
            (0, 0, -201, 1, 25),
            (0, 0, 0, 201, 0),
            (0, 0, 0, 1, 1),
            (0, 0, 0, 0, 0, 500001),
        ]:
            with self.assertRaises(ValueError):
                e.Band(*args)
        b = e.Band(0, 1, 0, 0, 0)
        for q in json.loads("[true, 0, 1.0]"):
            with self.assertRaises(ValueError):
                b.width(q)
        with self.assertRaises(ValueError):
            b.supported(1, 0)
