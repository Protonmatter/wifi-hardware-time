"""End-to-end offline controls for B14.2."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clock_observer import residual as r
from clock_observer.capture import encode, sha
from verification import residual_fixture as sim, residual_study as study


class Controls(unittest.TestCase):
    def test_indistinguishable_futures_and_original_guard(self):
        examples = sim.controls()["cases"]
        down, up = examples["hidden_minus"], examples["hidden_plus"]
        self.assertEqual(down["forecast"], up["forecast"])
        self.assertEqual(down["forecast"]["allowance"], r.FLOOR)
        for run, expected in ((down, -600_000), (up, 400_000)):
            first = run["horizons"][0]
            self.assertEqual(first["error_ns"]["adaptive"], expected)
            self.assertEqual(first["proposed_guard_ns"], 137_026)
            self.assertFalse(first["actual_within_proposal"])
            self.assertFalse(first["live_budget_available"])
            self.assertFalse(first["live_release"])
        self.assertEqual(down["first_outside_cap_ns"], 3_333_333_334)

    def test_adaptive_switch_and_reversal(self):
        e = sim.controls()["cases"]
        a, b = e["persistent"], e["reversal"]
        self.assertTrue(a["forecast"]["switched"])
        self.assertEqual(a["forecast"], b["forecast"])
        self.assertEqual(a["horizons"][0]["error_ns"]["adaptive"], 0)
        self.assertEqual(b["horizons"][0]["error_ns"]["adaptive"], -150_000)
        self.assertEqual(b["horizons"][0]["error_ns"]["frozen"], 0)
        self.assertEqual(e["negative"]["horizons"][-1]["error_ns"]["adaptive"], 0)

    def test_post_cut_change_assisted_only(self):
        result = sim.controls()["adjustment"]
        self.assertTrue(result["same_forecast"])
        self.assertEqual(result["open_ns"], 199_999)
        self.assertEqual(result["assisted_ns"], 0)

    def test_comparison_must_improve_over_best_and_preserve_maximum(self):
        def method(p, u, m):
            return dict(error_ns=dict(abs_p95=p, abs_max=m), upper_ns=dict(abs_p95=u))

        methods = dict(
            baseline=method(8, 10, 21),
            rolling=method(7, 11, 25),
            frozen=method(8, 15, 24),
            adaptive=method(6, 9, 21),
        )
        self.assertTrue(study.improves(dict(n=10, methods=methods)))
        for bad in (method(7, 9, 21), method(6, 10, 21), method(6, 9, 22)):
            self.assertFalse(
                study.improves(dict(n=10, methods=dict(methods, adaptive=bad)))
            )
        self.assertFalse(study.improves(dict(n=0, methods={})))

    def test_reject_wrong_cohort_and_replaced_receipt(self):
        with TemporaryDirectory() as d:
            folder = Path(d)
            packed = encode(dict(periods=[dict(sha256="a" * 64)] * 3))
            (folder / "complete.json").write_bytes(packed)
            with self.assertRaises(ValueError):
                study.short_runs(folder)
            with (
                patch.object(study, "LOCAL", sha(packed)),
                patch.object(
                    study,
                    "local_report",
                    return_value=dict(seal="0" * 64, sufficient=True),
                ),
            ):
                with self.assertRaises(ValueError):
                    study.short_runs(folder)
            with (
                patch.object(study, "LOCAL", sha(packed)),
                patch.object(
                    study,
                    "local_report",
                    return_value=dict(seal=sha(packed), sufficient=True),
                ),
            ):
                (folder / "period-1.json").write_bytes(b"altered")
                with self.assertRaises(ValueError):
                    study.short_runs(folder)

    def test_missing_secondary_support_preserves_report_and_exit_three(self):
        with TemporaryDirectory() as d:
            target = Path(d) / "study.json"
            args = [
                "study",
                "--output",
                str(target),
                "--b1",
                d,
                "--trial",
                d,
                "--watch",
                d,
                "--local",
                d,
                "--wht",
                d,
                "--station",
                *([d] * 5),
            ]
            primary = {
                "label": "test",
                "horizons": [
                    {
                        "lag": 5,
                        "open": {"n": 1, "methods": {}},
                        "assisted": {"n": 1, "methods": {}},
                    }
                ],
            }
            empty = {"evidence": "a" * 64, "horizons": [{"lag": 5, "open": {"n": 0}}]}
            with (
                patch.object(sys, "argv", args),
                patch.object(study, "desktop", return_value=primary),
                patch.object(study, "monitor", return_value=primary),
                patch.object(study, "short_runs", return_value=[]),
                patch.object(study, "stations", return_value=[empty]),
                patch.object(study, "improves", return_value=False),
                self.assertLogs(level="WARNING"),
            ):
                self.assertEqual(study.main(), 3)
            result = json.loads(target.read_bytes())
            self.assertFalse(result["sufficient"])
            self.assertEqual(
                result["history"]["unsupported"],
                [{"lane": "station", "evidence": "a" * 64, "lag": 5}],
            )

    def test_cli_no_overwrite_missing_mode_or_partial_inputs(self):
        with TemporaryDirectory() as d:
            target = Path(d) / "demo.json"
            cmd = ["study", "--output", str(target)]
            with patch.object(sys, "argv", [*cmd, "--simulate"]):
                self.assertEqual(study.main(), 0)
                raw = target.read_bytes()
                report = json.loads(raw)
                self.assertEqual(report["kind"], "synthetic")
                self.assertFalse(report["change_guard"])
                self.assertFalse(report["campaign_pass"])
                self.assertIsNone(report["calibrated_rate_ppm"])
                self.assertIsNone(report["utc_error_ns"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)
                self.assertEqual(target.read_bytes(), raw)
            for args in ([], ["--simulate", "--local", d], ["--local", d]):
                with (
                    patch.object(sys, "argv", cmd + args),
                    patch("sys.stderr"),
                    self.assertRaises(SystemExit) as exc,
                ):
                    study.main()
                self.assertEqual(exc.exception.code, 2)
