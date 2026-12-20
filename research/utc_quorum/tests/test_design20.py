"""Independent arithmetic and admission checks for B14.20B. No acquisition."""

from dataclasses import replace
from fractions import Fraction as F
from itertools import pairwise, product
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import physical20 as p
from tests.test_event_evidence18 import upper
from tests.test_recent_anchors import series
from verification import design20 as cli


class LatchTests(unittest.TestCase):
    def setUp(self) -> None:
        e = p.Edge(1, 2, 1, 3, 4, 5, 6)
        self.x = p.Latch(e, e, (e,))

    def test_signed_intersection(self) -> None:
        x = self.x
        self.assertEqual(p.placement(x), (190 * p.US, 210 * p.US))
        self.assertEqual(
            p.placement(replace(x, skew_low=-4 * p.US, skew_high=-2 * p.US)),
            (198 * p.US, 212 * p.US),
        )
        self.assertEqual(
            p.placement(replace(x, lower=210 * p.US)), (210 * p.US, 210 * p.US)
        )
        # Fractional ps from drift must survive the intersection.
        self.assertEqual(
            p.placement(replace(x, age_limit=p.PS - 1))[0], 190 * p.US + F(1, p.US)
        )
        for bad in (
            replace(x, lower=210 * p.US + 1),
            replace(x, quantization=p.US + 1),
            replace(x, bias=p.US + 1),
            replace(x, skew_high=x.skew_high + 1),
            replace(x, skew_low=7 * p.US),
            replace(x, mapping=-1),
        ):
            with self.assertRaises(ValueError):
                p.placement(bad)

    def test_provenance_and_use(self) -> None:
        x = self.x
        e = x.event
        for wrong in (
            replace(e, challenge=7),
            replace(e, frame=8),
            replace(e, attempt=2),
            replace(e, bank=9),
            replace(e, link=8),
            replace(e, epoch=12),
            replace(e, sequence=10),
            replace(e, direction="rx"),
            replace(e, attempt=True),
        ):
            for y in (replace(x, records=(wrong,)), replace(x, word_edge=wrong)):
                with self.assertRaises(ValueError):
                    p.placement(y)
        for bad in (
            replace(x, source="self"),
            replace(x, records=()),
            replace(x, records=(e, e)),
            replace(x, valid_from=191 * p.US),
            replace(x, expiry=x.action),
            replace(x, word_ready=x.decision),
            replace(x, mapping_ready=x.decision),
            replace(x, reference_ready=x.decision),
            replace(x, action=x.decision - 1),
        ):
            with self.assertRaises(ValueError):
                p.placement(bad)


class AlternatingTests(unittest.TestCase):
    def test_integrals_and_degenerate_cap(self) -> None:
        for initial in (-200, -71, 0, 71, 200):
            for duration in (p.PS // 2, p.PS, p.PS + 1):
                lim = 200 * duration // p.US - (200**2 + initial**2) * 1250
                for target in (-lim, 0, lim):
                    knots = p.trajectory(duration, target, initial)
                    self.assertEqual(knots[0], (0, initial))
                    self.assertEqual(knots[-1], (duration, -initial))
                    area = F(0)
                    for (a, r), (b, s) in pairwise(knots):
                        self.assertLess(a, b)
                        self.assertLessEqual(max(abs(r), abs(s)), 200)
                        slope = (s - r) * p.PS / (b - a)
                        self.assertLessEqual(abs(slope), 800)
                        dt = F(b - a, p.PS)
                        area += r * dt + slope * dt * dt / 2
                    self.assertEqual(area, F(target, p.US))
                with self.assertRaises(ValueError):
                    p.trajectory(duration, lim + 1, initial)

    def test_negative_control(self) -> None:
        for sign in (-1, 1):
            p.trajectory(p.PS, 143650000, sign * 71)
            with self.assertRaises(ValueError):
                p.trajectory(p.PS, 143650000, sign * 72)
        for args in ((p.PS // 2 - 1, 0, 71), (p.PS, 0, 201), (p.PS, True, 71)):
            with self.assertRaises(ValueError):
                p.trajectory(*args)

    def test_epoch_reset_and_bad_timeline(self) -> None:
        rows = series()
        report = p.histories(rows[:3] + [replace(w, epoch=2) for w in rows[3:]])
        self.assertEqual(
            (report["epochs"], report["gaps"], report["failures72"]), (2, 4, 0)
        )
        self.assertEqual(report["separation_ppm"], 142)
        for bad in (rows[:1], rows[::-1], rows + [rows[-1]]):
            with self.assertRaises(ValueError):
                p.histories(bad)


class DesignTests(unittest.TestCase):
    def test_meter_elapsed_denominators_and_latency(self) -> None:
        d = p.MS * 25
        g = p.Gate(
            d,
            True,
            d + 1000,
            120000,
            elapsed_error=3000,
            calibration=4000,
            correction=1000,
            alignment=8000,
            readout=2000,
        )
        result = p.meter(g)
        exact = F(125000 * d + g.change * 3000, d * (d - 3000)) * p.US
        expected = exact + F(200 * (d + 3000) + 800 * 8000, p.PS)
        self.assertEqual(F(result["error_ppm"]), expected)
        self.assertEqual(F(result["ready_after_ps"]), d // 2 + 11500)
        self.assertFalse(result["passes"])
        for bad in (
            replace(g, elapsed_error=d),
            replace(g, calibration=-1),
            replace(g, change=3 * d),
            replace(g, correction=g.change),
            replace(g, centered=json.loads("1")),
        ):
            with self.assertRaises(ValueError):
                p.meter(bad)

    def test_gate_limits(self) -> None:
        for centered, d, err in (
            (True, p.MS * 25, 125000),
            (False, p.MS * 25 // 2, 62500),
        ):
            base = p.Gate(d, centered, d, err)
            self.assertEqual(p.meter(base)["error_ppm"], "10")
            self.assertTrue(p.meter(base)["passes"])
            for bad in (
                replace(base, quantization=err + 1),
                replace(base, correction=1),
                replace(base, elapsed_error=1),
                replace(base, alignment=1),
            ):
                self.assertFalse(p.meter(bad)["passes"])

    def test_guard_before_and_at_first_failure(self) -> None:
        for placement, j, e in product(
            (0, 10 * p.US, 25 * p.US), (0, 5 * p.US, 25 * p.US), (0, 10, 25)
        ):
            cut = p.crossing(placement, j, e)
            for tick in (cut - 1, cut):
                t = F(tick, p.HZ)
                s = F(placement, p.PS)
                for center in (-200, -30, 0, 30, 200):
                    v, w = min(200, center + e), min(200, e - center)
                    width = (
                        2
                        + F(2 * (placement + j), p.US)
                        + upper(v, t + s)
                        + upper(w, t - s)
                    )
                    if center == 0 or tick < cut:
                        self.assertEqual(width < 200, tick < cut)

    def test_step_through_action(self) -> None:
        self.assertEqual(p.phase(0, 99, 100, None), 25 * p.US)
        self.assertEqual(p.phase(2 * p.US, 99, 100, 3 * p.US), 5 * p.US)
        self.assertEqual(p.phase(2 * p.US, 100, 100, None), 2 * p.US)
        with self.assertRaises(ValueError):
            p.phase(0, 99, 100, -1)

    def test_replacement_and_loss(self) -> None:
        cases = p.controls()["service"]
        self.assertEqual(cases["bounded"]["first_failure_tick"], 5328125)
        self.assertTrue(cases["centered_parallel"]["uninterrupted"])
        self.assertEqual(cases["centered_serial"]["guarded"], 9946250)
        self.assertEqual(cases["hidden"]["guarded"], 8196250)
        for label in ("delivery_limit", "fit", "combined", "action"):
            self.assertEqual(cases[label]["guarded"], 9950000)
            self.assertTrue(cases[label]["target"])
            self.assertFalse(cases[label]["uninterrupted"])
        for label in ("fit_late", "late"):
            self.assertEqual(cases[label]["guarded"], 9949998)
            self.assertFalse(cases[label]["target"])
        for label, gap in (("retry", 51875), ("miss", 4901875), ("revoke", 5000000)):
            self.assertEqual(cases[label]["longest_gap_ticks"], gap)
            self.assertEqual(cases[label]["guarded"], p.HZ - gap)
        self.assertTrue(p.service(retry=98125)["uninterrupted"])
        self.assertEqual(p.service(retry=98126)["guarded"], p.HZ - 1)
        with self.assertRaises(ValueError):
            p.service(delivery=99)
        with self.assertRaises(ValueError):
            p.service(mode="revoke", retry=1)
        with self.assertRaises(ValueError):
            p.service(e=26)

    def test_generated_only_and_no_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "demo.json"
            args = ["design20", "--simulate", "--output", str(target)]
            with patch("sys.argv", args):
                self.assertEqual(cli.main(), 0)
                body = target.read_bytes()
                doc = json.loads(body)
                self.assertIsNone(doc["historical"])
                self.assertFalse(doc["qualified"])
                self.assertEqual(doc["sources"]["EXPERIMENT-B14.20.md"], cli.PLAN)
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(cli.main(), 2)
                self.assertEqual(target.read_bytes(), body)
            other = target.with_name("invalid.json")
            with (
                patch("sys.argv", ["design20", "--output", str(other)]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(cli.main(), 2)
            self.assertFalse(other.exists())


if __name__ == "__main__":
    unittest.main()
