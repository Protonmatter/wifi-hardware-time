"""CLI, schedule provenance and distinct synthetic / historical decisions."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from verification import cadence_study as study
from clock_observer import station_cadence as c


class Decisions(unittest.TestCase):
    def test_all_phase_inversion(self):
        for f in c.FREQUENCIES:
            rules = c.requirements(f)
            for lane in c.LANES:
                cap = rules[lane]["max_placement_ns_at_200"]
                if cap >= 0:
                    self.assertTrue(c.ideal(f, cap, 200)[lane]["all"])
                self.assertFalse(c.ideal(f, cap + 1, 200)[lane]["all"])
                ppm = rules[lane]["max_ppm_at_25us"]
                if ppm > 0:
                    self.assertTrue(c.ideal(f, 25000, ppm)[lane]["all"])
                self.assertFalse(c.ideal(f, 25000, max(1, ppm + 1))[lane]["all"])

    def test_ordering_controls(self):
        req = dict(
            sequence=1,
            qpc_request_before=1000,
            qpc_request_completed=5000,
            controller_receipt_qpc=5500,
        )
        slot = dict(
            sequence=1,
            qpc_request_before=1000,
            qpc_request_completed=5000,
            report_raw_qpc=2100,
            report_received_qpc=6000,
            processing_finished_qpc=7000,
            skipped_slots=2,
        )
        a, b = study.costs(1, req, slot, 6000, 8500, True)
        self.assertEqual((a.ticks, b.ticks, b.skipped), (7500, 7500, 2))
        a, b = study.costs(1, req, slot, 6000, 6500, False)
        self.assertEqual((a.ticks, b.ticks, a.ok), (5500, 6000, False))
        for k, v in (
            ("sequence", True),
            ("skipped_slots", -1),
            ("report_received_qpc", 7001),
            ("qpc_request_before", 500),
            ("processing_finished_qpc", 500),
        ):
            with self.assertRaises(ValueError):
                study.costs(1, req, dict(slot, **{k: v}), 6000, 8500, True)
        with self.assertRaises(ValueError):
            study.costs(1, req, slot, 6000, 5500, True)

    def test_schedule_without_admission_cannot_promote(self):
        schedule = study.simulation()
        self.assertEqual(len(schedule["matrix"]), 448)
        self.assertEqual(len(schedule["generated"]), 8 * 4)
        self.assertTrue(
            all(
                z["outside"] == 0
                for z in schedule["generated"]
                if z["assumed_ppm"] == 200
            )
        )
        self.assertEqual(schedule["expressible"], [1, 2])
        self.assertEqual(schedule["ideal_all"]["immediate"], [5, 10, 15, 20, 40])
        self.assertEqual(schedule["ideal_all"]["settled"], [4, 5, 10, 15, 20, 40])
        self.assertFalse(
            any(z["hz"] > 2 and z["expressible"] for z in schedule["designs"])
        )

    def test_alias_reused_and_incomplete(self):
        for paths in ([], [Path(".")] * 5):
            with self.assertRaises(ValueError):
                study.historical(Path("."), paths)

    def test_cli_control_and_collisions(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "out.json"
            cmd = ["test", "--simulate", "--output", str(p)]
            with patch.object(sys, "argv", cmd):
                self.assertEqual(study.main(), 0)
                original = p.read_bytes()
                r = json.loads(original)
                self.assertFalse(r["qualified"])
                self.assertFalse(r["acquisition_authorized"])
                self.assertIsNone(r["utc_error_ns"])
                self.assertIsNone(r["historical"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)
                self.assertEqual(p.read_bytes(), original)
            with (
                patch.object(sys, "argv", cmd + ["--wht", tmp]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(study.main(), 2)
            with (
                patch.object(sys, "argv", cmd),
                patch.object(study, "simulation", side_effect=ArithmeticError),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(study.main(), 1)

    def test_rejections_and_drops_have_distinct_counts(self):
        for f in c.FREQUENCIES:
            arm = study.stress(f)
            for name, cell in arm.items():
                self.assertEqual(
                    cell["slots"], cell["attempts"] + cell["busy"] + cell["inherited"]
                )
                self.assertEqual(
                    cell["attempts"],
                    cell["retained"] + cell["rejected"] + cell["discarded"],
                )
                for lane in c.LANES:
                    m = cell[lane]
                    self.assertEqual(
                        m["unsupported_ticks"] + m["supported_ticks"], m["ticks"]
                    )
            self.assertEqual(arm["loss"]["rejected"], 4)
            self.assertEqual(arm["clean"]["rejected"], 0)
            self.assertEqual(arm["stall"]["busy"] > 0, f >= 10)
