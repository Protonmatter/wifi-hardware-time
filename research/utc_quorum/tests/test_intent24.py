"""B14.24A atomic ordering, deadline and evidence corruption checks."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import intent24 as ref
from clock_observer.capture import sha
from verification import intent24 as study, intent_native24 as native


def change(raw: str, index: int, field: str, value: int | str) -> str:
    lines = raw.splitlines()
    fields = lines[index - 1].split()
    fields[ref.Row._fields.index(field)] = str(value)
    lines[index - 1] = " ".join(fields)
    return "\n".join(lines) + "\n"


# This fixture has no dependency on a compiler or the native transcript.
SIMPLE = ref.Job(
    "sim-on",
    (
        ref.Op(0, 0, "frame", 1, 3000),
        ref.Op(0, 0, "notice", 1, 2),
        ref.Op(0, 100, "put", 1, 7, 2000),
        ref.Op(0, 200, "take", 1),
        ref.Op(0, 300, "take", 1),
    ),
)
LOG = (
    "1 1 0 0 0 0 0 0 0 0 0 published 0 1 1 0 0 0 0 0 0 0 0 4295032832 0 8590000128 0\n"
    "2 2 0 0 0 0 0 0 0 0 0 delivered 0 1 1 2 0 0 0 0 0 0 0 12884967424 0 17179934720 0\n"
    "3 3 100 100 100 100 0 0 100 100 0 queued 2000 1 1 2 0 0 0 0 0 0 0 21474902016 100 25769869312 100\n"
    "4 4 200 200 200 200 200 200 200 200 0 committed 2000 1 1 2 0 0 1 48 0 0 0 30064836608 200 34359803904 200\n"
    "5 5 300 300 300 300 0 0 300 300 0 duplicate 2000 1 1 2 0 0 1 48 0 0 0 38654771200 300 42949738496 300\n"
)


class Signals(unittest.TestCase):
    def test_no_native_dependency(self) -> None:
        summary = ref.audit(SIMPLE, LOG, True)
        self.assertEqual(summary["outcomes"], dict(committed=1, duplicate=1))
        self.assertEqual(summary["final"]["value"], 48)
        self.assertEqual(summary["pending_retained"], 0)

    def test_order_and_counter_corruption(self) -> None:
        for i, field, value in (
            (4, "order", 3),
            (2, "grant", 3),
            (4, "owner", 2),
            (4, "retained", 0),
            (4, "total", 0),
            (5, "result", "committed"),
            (4, "result", "crossed"),
            (4, "limit", 3000),
            (4, "locked", "0200"),
            (4, "before", 199),
            (5, "closing", 299),
            (4, "closed", 301),
            (4, "head", 7 << 32),
            (4, "tail", 34359803907),
            (5, "head", 34359803904),
            (4, "pub_start", 100),
            (4, "publication", 300),
            (4, "reply", -1),
        ):
            with (
                self.subTest(field=field),
                self.assertRaises((ArithmeticError, ValueError)),
            ):
                ref.audit(SIMPLE, change(LOG, i, field, value))
        for raw in (
            LOG + LOG,
            LOG[:-1],
            LOG.partition("\n")[2],
            LOG.replace(" ", "  ", 1),
        ):
            with self.assertRaises(ValueError):
                ref.audit(SIMPLE, raw)

    def test_frozen_trial_roster(self) -> None:
        self.assertEqual(study.pins()["EXPERIMENT-B14.24.md"], native.PLAN)
        with patch.object(native, "PLAN", "0" * 64), self.assertRaises(ValueError):
            study.pins()
        jobs = study.jobs()
        self.assertEqual(
            sha(study.encode(study.schedule(jobs))),
            "f86be6141588063b5ab0709ba106a386e56b8f696455e05c82e5cf6323879143",
        )
        self.assertEqual(len(jobs), 24)
        self.assertEqual(list(jobs.values()), list(reversed(jobs.values())))
        for job in jobs.values():
            self.assertEqual(
                sum(op.kind in ("take", "fence") for op in job.operations), 512
            )
        with self.assertRaises(ValueError):
            study.timed("unknown", True)

    def test_no_overwrite_or_ambiguous_modes(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            existing = Path(d) / "used"
            existing.write_bytes(b"existing")
            for args in (
                ["--simulate", "--output", str(existing)],
                ["--simulate", "--digest", "bad", "--output", str(existing) + "2"],
                ["--measure", str(existing) + "2", "--output", str(existing) + "2"],
            ):
                with (
                    patch("sys.argv", ["intent24", *args]),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(study.main(), 2)
            self.assertEqual(existing.read_bytes(), b"existing")
            self.assertEqual(list(Path(d).iterdir()), [existing])

    @unittest.skipUnless(os.name == "nt", "Windows private ledger")
    def test_mock_ledger_replay_tamper_and_no_overwrite(self) -> None:
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(study, "jobs", return_value={"mock": SIMPLE}),
            patch.object(native, "invoke", return_value=LOG),
            patch.object(study.time, "get_clock_info") as clock,
        ):
            clock.return_value.resolution = 1e-7
            root = Path(d)
            exe = root / "placeholder.bin"
            exe.write_bytes(b"not executable")
            folder = root / "ledger"
            pins = study.pins()
            saved = study.ledger(exe, folder, None, pins)
            digest = saved["manifest"]
            self.assertEqual(study.ledger(exe, folder, digest, pins), saved)
            with self.assertRaises((ValueError, OSError)):
                study.ledger(exe, folder, None, pins)
            with self.assertRaises(ValueError):
                study.ledger(exe, folder, "0" * 64, pins)
            with self.assertRaises(ValueError):
                study.ledger(exe, folder, digest, pins | {"new": "1"})
            (folder / "mock.txt").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                study.ledger(exe, folder, digest, pins)
