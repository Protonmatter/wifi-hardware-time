"""Selection and reporting boundaries for the Windows-only protocol."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sys
import unittest
from unittest.mock import patch

from clock_observer import persistence as p, persistence_series as ps, power
from clock_observer.capture import encode
from verification import persistence_study as study, persistence_fixture as sim
from tests.test_clock_observer import row


def mock_record(label, bad=False):
    def item(score):
        return dict(
            point_ns=dict(abs_p95=score, abs_max=score, n=20),
            upper_ns=dict(abs_p95=score),
            paired=dict(wins=15, ties=0, losses=5),
        )

    methods = {k: item(9) for k in p.METHODS}
    methods["baseline"] = item(10)
    methods["decay1"] = item(1)
    if bad:
        methods["confirmed"] = item(12)
    return dict(
        id=label,
        horizons=[
            dict(seconds=h, open=methods, assisted=methods, n=20) for h in ps.GATES
        ],
    )


class Study(unittest.TestCase):
    def test_selection_never_promotes_sensitivity_or_reselects_on_validation(self):
        a = ps.screening([mock_record("a")], "assisted")
        self.assertEqual(ps.select(a), "confirmed")
        b = ps.screening([mock_record("b", True)], "assisted")
        self.assertEqual(ps.select(b), "decay5")
        self.assertFalse(study.validated("confirmed", b))
        self.assertTrue(study.validated("decay5", b))
        self.assertFalse(study.validated("baseline", b))
        with self.assertRaises(ValueError):
            ps.screening([mock_record("a"), mock_record("a")], "open")

    def test_bad_development_artifact_precedes_any_validation_read(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "develop.json"
            expected = dict(
                kind="development", selected=dict(open="baseline", assisted="baseline")
            )
            path.write_bytes(encode(dict(expected, selected=dict(open="decay5"))))
            with (
                patch.object(study, "reserved") as read,
                patch.object(study, "development", return_value=expected),
            ):
                with self.assertRaises(ValueError):
                    study.validation(Path(d), Path(d), Path(d), path, Path(d))
                read.assert_not_called()

    def test_no_reselection_when_reserved_winner_differs(self):
        with TemporaryDirectory() as d:
            artifact = Path(d) / "dev.json"
            selected = {"open": "confirmed", "assisted": "baseline"}
            expected = dict(
                **study.metadata(),
                kind="development",
                sufficient=True,
                selected=selected,
            )
            artifact.write_bytes(encode(expected))
            with (
                patch.object(study, "development", return_value=expected),
                patch.object(
                    study, "reserved", return_value=[mock_record("reserved", True)]
                ),
                patch.object(ps, "select", side_effect=AssertionError("reselection")),
            ):
                result = study.validation(*([Path(d)] * 3), artifact, Path(d))
            self.assertEqual(result["selected"], selected)
            self.assertTrue(result["gates"]["open"]["methods"]["decay5"]["qualifies"])
            self.assertFalse(any(result["advance_local"].values()))

    def test_coverage_shortfall_keeps_diagnostic(self):
        with TemporaryDirectory() as d:
            output = Path(d) / "short.json"
            cmd = [
                "study",
                "--develop",
                "--b1",
                d,
                "--trial",
                d,
                "--watch",
                d,
                "--output",
                str(output),
            ]
            with (
                patch.object(sys, "argv", cmd),
                patch.object(study, "development", return_value={"sufficient": False}),
                self.assertLogs(level="WARNING"),
            ):
                self.assertEqual(study.main(), 3)
            self.assertFalse(json.loads(output.read_bytes())["sufficient"])

    def test_wrong_reservation_hash_precedes_loader(self):
        with TemporaryDirectory() as d:
            path = Path(d)
            (path / "complete.json").write_bytes(b"{}")
            with patch.object(study.consumer_evidence, "load_trial") as loader:
                with self.assertRaises(ValueError):
                    study.reserved(path)
                loader.assert_not_called()

    def test_power_never_uses_later_return_or_stale_status(self):
        v = row(0)
        cut = v.reads[0][0]

        def status(t, line=1):
            return SimpleNamespace(battery_end=t, line=line)

        def check(lag, label=1, line=1):
            return study.prior_power(
                v, [status(cut - lag, line), status(cut + 1, 0)], [label, 2]
            )

        self.assertEqual(check(1), 1)
        self.assertEqual(check(power.MAX_GAP), 1)
        for args in ((0,), (power.MAX_GAP + 1,), (1, 0), (1, 1, 0)):
            self.assertEqual(check(*args), 0)

    def test_controls_cover_transient_persistence_and_hidden_future(self):
        result = sim.controls()
        cases = result["cases"]
        self.assertEqual(cases["hidden_minus"]["fit"], cases["hidden_plus"]["fit"])
        self.assertEqual(cases["persistent"]["fit"], cases["reversal"]["fit"])
        self.assertEqual(cases["persistent"]["errors_5_ns"]["adaptive"], 0)
        self.assertEqual(cases["hidden_minus"]["errors_5_ns"]["adaptive"], -600000)
        self.assertLess(abs(cases["transient"]["errors_5_ns"]["decay5"]), 1)
        self.assertGreater(abs(cases["hidden_minus"]["errors_5_ns"]["decay5"]), 400000)
        self.assertEqual(cases["contaminated"]["fit"]["robust"]["initial"], -20_000_000)

    def test_cli_modes_and_exclusive_destination(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "out.json"
            base = ["study", "--output", str(path)]
            with patch.object(sys, "argv", [*base, "--simulate"]):
                self.assertEqual(study.main(), 0)
                raw = path.read_bytes()
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)
                self.assertEqual(path.read_bytes(), raw)
                data = json.loads(raw)
                self.assertFalse(data["change_guard"])
                self.assertIsNone(data["utc_error_ns"])
            for bad in (
                [],
                ["--simulate", "--b9", d],
                ["--develop", "--development", d],
                ["--validate", "--b9", d],
            ):
                with (
                    patch.object(sys, "argv", base + bad),
                    patch("sys.stderr"),
                    self.assertRaises(SystemExit) as exc,
                ):
                    study.main()
                self.assertEqual(exc.exception.code, 2)
