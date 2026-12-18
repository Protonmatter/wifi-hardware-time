"""B14.6A diagnostics never authorize a live clock or acquisition."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clock_observer import capture_records as cr, soc_clock as sc
from verification import capture_identity_study as study
from tests.test_capture_records import triple, copies


def fixture():
    raw = []
    requests = []
    schedule = []
    tags = []
    for i in range(3):
        q = 1_000_000 + 10_000_380 * i
        end = q + 40 if i != 1 else q + 2
        stamp = q + 10 if i != 1 else q + 20_010
        raw.append(dict(kind="command", raw_timestamp=q + 1, vdev=0, action=4))
        raw.extend(triple(stamp, 100 + i * 10**6, 110 + i * 10**6))
        requests.append(
            dict(
                sequence=i + 1,
                firmware_action=4,
                success=True,
                terminal_success=True,
                completion_established=True,
                response_hex="00" * 100,
                returned_bytes=100,
                qpc_request_before=q,
                qpc_request_completed=end,
                controller_receipt_qpc=end + 100,
            )
        )
        schedule.append(
            dict(
                sequence=i + 1,
                qpc_request_before=q,
                qpc_request_completed=end,
                report_raw_qpc=stamp,
                report_received_qpc=stamp + 20,
                identity_checked=False,
                processing_finished_qpc=stamp + 500,
            )
        )
        if i != 1:
            tags.append(
                sc.Tag(
                    i + 1,
                    q,
                    stamp,
                    max(stamp + 22, end + 100),
                    q + 1,
                    110 + i * 10**6,
                    100 + i * 10**6,
                )
            )
        if i == 0:
            raw.extend(triple(q + 5_000_000, 500100, 500110))
    return (*cr.parse(raw, copies(raw)), requests, schedule, tags)


class Study(unittest.TestCase):
    def test_complete_evidence_waits_for_last_delivery(self):
        cmds, groups, req, slots, tags = fixture()
        late = slots[0]["processing_finished_qpc"] + 395
        groups[0] = replace(groups[0], delivered=late)
        with self.assertRaises(ValueError):
            study.account(cmds, groups, req, slots, tags)
        tags[0] = replace(tags[0], ready=late)
        result = study.account(cmds, groups, req, slots, tags)
        self.assertEqual(result["field_after_processing"], 1)
        groups[0] = replace(groups[0], delivered=req[1]["qpc_request_before"])
        tags[0] = replace(tags[0], ready=groups[0].delivered)
        with self.assertRaises(ValueError):
            study.account(cmds, groups, req, slots, tags)

    def test_accounting_includes_late_and_unassigned(self):
        result = study.account(*fixture())
        self.assertEqual(
            (result["accepted"], result["late"], result["unassigned"]), (2, 1, 1)
        )
        self.assertEqual(result["accepted_before_completion"], 2)
        self.assertEqual(result["all_zero_response"], 3)
        self.assertEqual(result["unassigned_edges"]["adjacent_edges"], 2)

    def test_request_substitution_and_ambiguous_binding(self):
        for field, bad in (
            ("sequence", True),
            ("report_raw_qpc", 1000001),
            ("identity_checked", 0),
            ("report_received_qpc", 123),
            ("qpc_request_before", 42),
        ):
            args = deepcopy(fixture())
            args[3][0][field] = bad
            with self.assertRaises(ValueError):
                study.account(*args)
        for field, bad in (
            ("success", 1),
            ("firmware_action", 3),
            ("returned_bytes", 99),
            ("response_hex", "GG"),
        ):
            args = deepcopy(fixture())
            args[2][0][field] = bad
            with self.assertRaises(ValueError):
                study.account(*args)
        cmds, groups, req, slots, tags = fixture()
        for arg in (
            (cmds, groups[:-1], req, slots, tags),
            (cmds, groups, req, slots, tags[:-1]),
            (cmds, groups, req, slots, tags + tags),
            (cmds + [cmds[-1]], groups, req, slots, tags),
        ):
            with self.assertRaises(ValueError):
                study.account(*arg)

    def test_cli_exclusive_and_no_partial_evidence(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.json"
            cmd = ["identity", "--output", str(target)]
            with patch.object(sys, "argv", cmd + ["--simulate"]):
                self.assertEqual(study.main(), 0)
                saved = target.read_bytes()
                result = json.loads(saved)
                self.assertFalse(result["qualified"])
                self.assertFalse(result["acquisition_authorized"])
                self.assertIsNone(result["utc_error_ns"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)
                self.assertEqual(target.read_bytes(), saved)
            for extra in (
                [],
                ["--wht", tmp],
                ["--simulate", "--wht", tmp],
                ["--wht", tmp, "--station", *([tmp] * 5)],
            ):
                with (
                    patch.object(sys, "argv", cmd + extra),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(study.main(), 2)

    def test_historical_never_promoted(self):
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / "out.json"
            with (
                patch.object(
                    study, "historical", return_value={"counts": {"accepted": 10}}
                ),
                patch.object(
                    sys,
                    "argv",
                    [
                        "identity",
                        "--wht",
                        tmp,
                        "--station",
                        *([tmp] * 5),
                        "--output",
                        str(target),
                    ],
                ),
            ):
                self.assertEqual(study.main(), 3)
            self.assertFalse(json.loads(target.read_bytes())["qualified"])
