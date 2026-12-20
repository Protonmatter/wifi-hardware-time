"""Portable controls for historical translation and its limits."""

from dataclasses import replace
from fractions import Fraction as F
from itertools import pairwise
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import physical20, translation21 as proof
from clock_observer.joint_replay import Event, windows
from tests.test_recent_anchors import window
from verification import translation21 as cli


class TranslationTests(unittest.TestCase):
    def test_one_ps_inside_and_small_host_bracket(self) -> None:
        for width in (1982, 1983, 2500):
            record = window(0, width)
            times, span = proof.placement([record])
            self.assertEqual(span, width * proof.TICK - 1)
            self.assertEqual(times[0] + span, record.p.hi * proof.TICK - 1)
            if width == 1982:
                with self.assertRaises(ValueError):
                    proof.histories([record])
            else:
                self.assertEqual(proof.histories([record])["gaps"], 0)

    def test_propagated_limiter_and_reversals(self) -> None:
        a, b = window(0), window(1, offset=100)
        times, span = proof.placement([a, b])
        # A 10 us host shift with only 1 us extra SoC room loses 9 us.
        self.assertEqual(span, 241 * proof.US - 1)
        self.assertEqual(times[1] - times[0], 1_000_039 * 1_000_000)
        for bad in (
            replace(b, epoch=2),
            replace(b, p=replace(b.p, soc=a.p.soc)),
            window(1, offset=5000),
        ):
            with self.assertRaises(ValueError):
                proof.placement([a, bad])
        with self.assertRaises(ValueError):
            proof.histories([a, replace(b, p=replace(b.p, tsf=1))])
        with self.assertRaises(ValueError):
            proof.histories([])

    def test_opposite_paths_against_prior_trapezoids(self) -> None:
        for sign in (-71, 71):
            for d in (proof.PS // 2, proof.PS, 1000038000001):
                for dy in (-42, 0, 42):
                    inc = d // proof.US + dy
                    knots = physical20.trajectory(d, inc * proof.US - d, sign)
                    area = F(0)
                    for (a, u), (b, v) in pairwise(knots):
                        area += (u + v) * (b - a) / (2 * proof.PS)
                    self.assertEqual(area, inc - F(d, proof.US))
                    margin = proof.integrate(d, inc, sign)
                    self.assertEqual(
                        margin, F(200 * d, proof.PS) - F(45041, 800) - abs(area)
                    )
            for bad in (
                (proof.PS // 2 - 1, 500000, sign),
                (proof.PS, 1000144, sign),
                (proof.PS, 1_000_000, True),
            ):
                with self.assertRaises(ValueError):
                    proof.integrate(*bad)

    def test_strict_guard_and_raw_separation(self) -> None:
        result = proof.contract()
        self.assertEqual(result["no_change_ps"], [199230342, 199309658])
        self.assertEqual(result["corrected_ps"], [223250342, 248329658])
        self.assertFalse(result["fixed_no_change_pair_excludes_raw"])
        self.assertEqual(F(result["minimum_total_speed"]), F(3748, 10000))
        for invalid in (
            (2 * proof.RADIUS - 1, 0, 0),
            (proof.SHIFT, proof.US, 0),
            (proof.SHIFT, 0, proof.PHASE + 1),
        ):
            with self.assertRaises(ValueError):
                proof.separation(*invalid)
        with (
            patch.object(proof, "SHIFT", 198_000_000),
            self.assertRaises(ArithmeticError),
        ):
            proof.contract()

    def test_global_phase_range_and_monotone_total(self) -> None:
        # Independent shape check around anchors and inside both plateaus.
        anchors = (0, proof.PS)
        probes = sorted(
            {
                x + shift + h
                for x in anchors
                for shift in (0, proof.SHIFT)
                for h in (
                    -proof.RADIUS - 1,
                    -proof.RADIUS,
                    -1,
                    0,
                    1,
                    proof.RADIUS,
                    proof.RADIUS + 1,
                )
            }
        )
        start = [proof.correction(min(abs(t - x) for x in anchors)) for t in probes]
        end = [
            -proof.correction(min(abs(t - x - proof.SHIFT) for x in anchors))
            for t in probes
        ]
        for v in (start, end):
            self.assertEqual(max(v) - min(v), proof.PHASE)
            for (x, y), (a, b) in zip(pairwise(probes), pairwise(v), strict=True):
                self.assertGreater((y - x) * F(9998, 10000) + b - a, 0)
        for a, b in zip(start, end, strict=True):
            self.assertGreaterEqual(a - b, proof.PHASE)
        for x in anchors:
            self.assertEqual(start[probes.index(x)], 0)
            self.assertEqual(end[probes.index(x + proof.SHIFT)], 0)
        with self.assertRaises(ValueError):
            proof.correction(-1)

    def test_revocation_does_not_bridge_and_cutoff_is_exclusive(self) -> None:
        a, b = window(0), window(1)
        revoke = a.q + 100
        reset = replace(b.p, tsf=1, soc=2)
        rows = windows(
            0, b.q + 100, (Event(a.q, a.p), Event(revoke, None), Event(b.q, reset))
        )
        doc = proof.histories(rows)
        self.assertEqual(doc["gaps"], 0)
        self.assertEqual(doc["supported_ticks"], revoke - a.p.hi + b.q + 100 - b.p.hi)
        self.assertEqual(doc["full_shift_exceeds_200_ticks"], doc["supported_ticks"])

    def test_delayed_receipt_at_ttl_does_not_double_count(self) -> None:
        a = window(0)
        cutoff = a.p.lo + 30_000_000
        b = replace(a.p, lo=cutoff - 4000, hi=cutoff - 1000, tsf=1, soc=2)
        rows = windows(0, cutoff + 200, (Event(a.q, a.p), Event(cutoff, b)))
        doc = proof.histories(rows)
        self.assertEqual(doc["epochs"], 2)
        self.assertEqual(doc["details"][-1]["supported_ticks"], 200)
        self.assertEqual(doc["supported_ticks"], cutoff + 200 - a.p.hi)

    def test_cli_fresh_pinned_and_portable(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "generated.json"
            args = ["translation21", "--simulate", "--output", str(target)]
            for flag, value, code in (("PLAN", "bad", 2), ("PARENT", "bad", 2)):
                with (
                    patch.object(cli, flag, value),
                    patch("sys.argv", args),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(cli.main(), code)
                self.assertFalse(target.exists())
            with (
                patch("sys.argv", args),
                patch.object(proof, "contract", side_effect=ArithmeticError),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(cli.main(), 1)
            with (
                patch("sys.argv", args + ["--previous", "history"]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(cli.main(), 2)
            with patch("sys.argv", args):
                self.assertEqual(cli.main(), 0)
                content = target.read_bytes()
                doc = json.loads(content)
                self.assertFalse(doc["qualified"])
                self.assertIsNone(doc["historical"])
                self.assertEqual(doc["controls"]["example"]["epochs"], 2)
                self.assertEqual(doc["sources"]["docs/EXPERIMENT-B14.21.md"], cli.PLAN)
                for folder in ("verification", "clock_observer"):
                    self.assertIn(folder + "/translation21.py", doc["sources"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(cli.main(), 2)
                self.assertEqual(content, target.read_bytes())


if __name__ == "__main__":
    unittest.main()
