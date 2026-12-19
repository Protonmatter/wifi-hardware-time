"""Common-view controls and acceptance boundaries, all times in ns."""

import unittest
from dataclasses import replace
from itertools import product
from fractions import Fraction as F

from clock_observer import phase_reference as ref


class ReferenceTests(unittest.TestCase):
    def test_path_interchange_leaves_fixed_offset(self):
        a, b = ref.twins()
        self.assertEqual(a, b)
        self.assertEqual(len(a), 4)
        self.assertIsNone(ref.recover(a, True, None, 1))
        self.assertEqual(ref.recover(a, True, 110000, 1), (-110000, 110000))

    def test_exact_intersection(self):
        records = ref.synthetic(33111, 2600, 7500, 2000)
        self.assertEqual(ref.recover(records, True, 500, 1), (30611, 35611))
        for obs in (records[:-1], [*records[:-1], records[0]]):
            with self.assertRaises(ValueError):
                ref.recover(obs, True, 0, 1)
        with self.assertRaises(ValueError):
            ref.recover(records, False, 0, 1)
        broken = records[:]
        broken[0] = replace(broken[0], difference=broken[0].difference + 9000)
        with self.assertRaises(ValueError):
            ref.recover(broken, True, 0, 1)

    def test_generation_identity(self):
        records = ref.synthetic(100, 200, 300, 5)
        for bad in (
            dict(generation=2),
            dict(event_a=300),
            dict(event_b=300),
            dict(channel=0),
            dict(path=True),
            dict(radius=-1),
            dict(event_b=0),
        ):
            with self.assertRaises(ValueError):
                changed = [replace(records[0], **bad), *records[1:]]
                ref.recover(changed, True, 0, 1)

    def test_outward_projection(self):
        a = ref.synthetic(0, 0, 0, 1)
        a[0] = replace(a[0], difference=-1)
        a[-1] = replace(a[-1], difference=0)
        x = ref.recover(a, True, 0, 1)
        self.assertEqual(x, (-1, 1))

    def test_all_sign_choices(self):
        for b, p, f in product((-8000, 0, 26000), repeat=3):
            data = ref.synthetic(47000 + f, b, p, 4000)
            low, high = ref.recover(data, True, abs(f), 1)
            self.assertLessEqual(low, 47000)
            self.assertGreaterEqual(high, 47000)

    def test_blind_calibration(self):
        a = ref.calibrate([(1000, 2000), (3000, 4001)])
        self.assertEqual(a, (2500, 1501))
        self.assertEqual(ref.compare(0, 4999, 5000), "within")
        self.assertEqual(ref.compare(0, 5000, 5000), "unresolved")
        self.assertEqual(ref.compare(-7000, 2000, 5000), "outside")
        self.assertEqual(ref.compare(6999, 2000, 5000), "unresolved")
        for data in ([], [(10, 1)], [(True, 3)]):
            with self.assertRaises(ValueError):
                ref.calibrate(data)

    def test_same_span_different_midpoint(self):
        center, r = ref.calibrate([(0, 0), (50000, 50000)])
        self.assertEqual(r, 25000)
        self.assertEqual(ref.compare(center, 0, 25000), "outside")
        self.assertEqual(ref.compare(60000 - center, 1000, 25000), "outside")

    def test_instrument_limits(self):
        self.assertEqual(ref.age_ticks(25000, 0), 2474750)
        self.assertEqual(ref.age_ticks(25000, 5000), 2224750)
        self.assertEqual(ref.age_ticks(75000, 0), 0)
        self.assertEqual(ref.slack(25000, 0, 5, 0), 474750)
        self.assertEqual(ref.slack(25000, 0, 5, 1), 0)
        self.assertEqual(ref.slack(25000, 0, 10, 1), 474750)
        for p in (0, 1000, 20000, 25551, 60000):
            for u in (0, 1000, 5000):
                cut = ref.age_ticks(p, u)
                raw = (F(74500) - p - u - F(p, 5000)) * 50
                self.assertLess(cut - 1, raw)
                self.assertGreaterEqual(cut, raw)

    def test_coverage_unknown(self):
        self.assertEqual(ref.compare(0, None, 5000), "unresolved")
        for x in (False, -1):
            with self.assertRaises(ValueError):
                ref.compare(0, x, 5000)
        with self.assertRaises(ValueError):
            ref.recover(ref.synthetic(0, 0, 0, 0), True, -1, 1)

    def test_design_scope(self):
        a = ref.controls()
        self.assertFalse(a["qualified"])
        self.assertEqual(a["common_observations"], 4)
        self.assertEqual(a["twin_offset_difference_ns"], 220000)
        self.assertEqual(a["pulse_step_ns"], 25000)
        self.assertEqual(a["hidden_separation_ns"], 100000)
        self.assertEqual(a["joint_radius_ns"], 6000)
        self.assertEqual(len(a["design"]), 48)

    def test_all_stale_and_unknown(self):
        data = ref.synthetic(0, 0, 0, 1)
        for gen in [2, 0, True]:
            with self.assertRaises(ValueError):
                ref.recover(data, True, 0, gen)
        stale = [replace(x, generation=2) for x in data]
        with self.assertRaises(ValueError):
            ref.recover(stale, True, 0, 1)
        self.assertEqual(ref.recover(stale, True, 0, 2), (-1, 1))

    def test_frozen_profile_state_loss_and_drift(self):
        cal = ref.Profile.freeze(7, "idle", [(1000, 3000), (3000, 5000)])
        self.assertEqual(cal.assess(7, "idle", 3000, 100), "within")
        self.assertEqual(cal.assess(7, "idle", 31000, 100), "outside")
        self.assertEqual(cal.assess(8, "idle", 3000, 100), "generation")
        self.assertEqual(cal.assess(7, "loaded", 3000, 100), "state")
        self.assertEqual(cal.assess(7, "idle", None, 0), "missing")
        self.assertEqual(cal.assess(7, "idle", 3000, None), "unresolved")
        self.assertEqual(cal.center, 3000)
        with self.assertRaises(ValueError):
            ref.Profile.freeze(True, "idle", [(1, 2)])
        with self.assertRaises(ValueError):
            ref.Profile.freeze(1, "idle", [(0, 50000)])


class StudyTests(unittest.TestCase):
    def test_role_and_scope(self):
        from verification import correction_study as cli

        demo = cli.run()
        for k in (
            "publication_authorized",
            "acquisition_authorized",
            "qualified",
            "change_policy",
        ):
            self.assertIs(demo[k], False)
        self.assertIsNone(demo["sessions"])
        self.assertEqual(demo["controls"]["cutoff_counts"], 365657)
        self.assertEqual(demo["controls"]["shift_ps"], 205000000)

    def test_cli(self):
        from verification import correction_study as cli
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as t:
            dst = Path(t) / "report.json"
            for opts in (
                ["--station", *[t] * 5],
                ["--simulate", "--wht", t],
                ["--wht", t, "--station", *[t] * 5],
            ):
                with (
                    patch("sys.argv", ["test", *opts, "--output", str(dst)]),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(cli.main(), 2)
                self.assertFalse(dst.exists())
            with patch("sys.argv", ["test", "--simulate", "--output", str(dst)]):
                self.assertEqual(cli.main(), 0)
                b = dst.read_bytes()
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(cli.main(), 2)
                self.assertEqual(b, dst.read_bytes())

    def test_refuse_wrong_plan(self):
        from verification import correction_study as cli
        from unittest.mock import patch

        with patch.object(cli, "PLAN", "0" * 64), self.assertRaises(ValueError):
            cli.run()

    def test_math_exit(self):
        from verification import correction_study as cli
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        from pathlib import Path

        with TemporaryDirectory() as t:
            dst = Path(t) / "new.json"
            with (
                patch("sys.argv", ["test", "--simulate", "--output", str(dst)]),
                patch.object(cli, "controls", side_effect=ArithmeticError()),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(cli.main(), 1)
            self.assertFalse(dst.exists())
