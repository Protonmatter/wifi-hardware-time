"""B14.23A serial oracle, boundary, ordering and evidence corruption checks."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import commit23 as ref
from clock_observer.capture import sha
from verification import commit23 as study, commit_native23 as native


def change(raw: str, index: int, field: str, value: int | str) -> str:
    lines = raw.splitlines()
    fields = lines[index - 1].split()
    fields[ref.Row._fields.index(field)] = str(value)
    lines[index - 1] = " ".join(fields)
    return "\n".join(lines) + "\n"


# This fixture has no dependency on a compiler or the native transcript.
SIMPLE = ref.Job(
    "sim",
    (
        ref.Op(0, 0, "frame", 1, 3000),
        ref.Op(0, 0, "notice", 1, 2),
        ref.Op(0, 100, "put", 1, 7, 2000),
        ref.Op(0, 200, "take", 1),
        ref.Op(0, 300, "take", 1),
    ),
)
LOG = (
    "1 1 0 0 0 0 0 0 0 0 0 published 0 1 1 0 0 0 0 0\n"
    "2 2 0 0 0 0 0 0 0 0 0 delivered 0 1 1 2 0 0 0 0\n"
    "3 3 100 100 100 100 0 0 100 100 0 queued 2000 1 1 2 0 0 0 0\n"
    "4 4 200 200 200 200 200 200 200 200 0 committed 2000 1 1 2 0 0 1 48\n"
    "5 5 300 300 300 300 0 0 300 300 0 duplicate 2000 1 1 2 0 0 1 48\n"
)


class Transactions(unittest.TestCase):
    def test_native_independent_fixture(self) -> None:
        data = ref.audit(SIMPLE, LOG, True)
        self.assertEqual(data["outcomes"], {"committed": 1, "duplicate": 1})
        self.assertEqual(data["final"]["value"], 48)
        self.assertEqual(data["ns"]["effect"]["p95"], 0)

    def test_changed_result_token_or_order(self) -> None:
        cases = (
            (4, "result", "expired"),
            (5, "result", "committed"),
            (2, "grant", 3),
            (4, "total", 0),
            (5, "retained", 2),
            (3, "limit", 3000),
            (4, "order", 5),
            (5, "number", 4),
            (4, "blocked", 1),
            (4, "before", 100),
            (4, "reply", 301),
            (4, "checked", 199),
            (4, "locked", "0200"),
            (4, "release", -1),
            (1, "owner", 2),
            (4, "frame", 2),
            (5, "after", 300),
        )
        for i, field, value in cases:
            with (
                self.subTest(field=field),
                self.assertRaises((ArithmeticError, ValueError)),
            ):
                ref.audit(SIMPLE, change(LOG, i, field, value))
        for raw in (
            LOG[:-1],
            LOG + LOG,
            LOG.partition("\n")[2],
            LOG + "\n",
            LOG.replace(" ", "  ", 1),
        ):
            with self.assertRaises(ValueError):
                ref.audit(SIMPLE, raw)
        with self.assertRaises(ValueError):
            ref.decode(SIMPLE, change(LOG, 5, "reply", 301), True)

    def test_real_time_order_across_workers(self) -> None:
        ops = (
            *SIMPLE.operations[:3],
            SIMPLE.operations[3]._replace(lane=1),
            SIMPLE.operations[4]._replace(lane=2),
        )
        job = ref.Job("timed", ops)
        log = change(LOG, 4, "order", 5)
        # The sections are exactly one tick apart. Move one beyond the
        # ambiguity allowance before asking the reference to reject it.
        log = change(log, 5, "order", 4)
        for field in ("call", "locked", "validate", "checked", "release", "reply"):
            log = change(log, 5, field, 400)
        with self.assertRaisesRegex(ValueError, "critical sections"):
            ref.decode(job, log)

    def test_nearest_rank_and_earliest_limit(self) -> None:
        self.assertEqual(ref.ranks([]), {})
        self.assertEqual(
            ref.ranks(list(range(100, 0, -1))),
            dict(n=100, p50=50, p95=95, p99=99, max=100),
        )
        f = ref.Frame(1, 1, 1, 1_000_000_000)
        self.assertEqual(ref.Work(1, 1, f, 600_000_000).limit, 500_000_001)
        self.assertEqual(
            ref.Work(1, 1, f._replace(q=500_000_000), 999_999_999).limit, ref.HORIZON
        )
        self.assertEqual(ref.Work(1, 1, f._replace(cutoff=200), 300).limit, 200)
        self.assertEqual(ref.Work(1, 1, f, 99).limit, 99)

    def test_schedules_and_pins(self) -> None:
        self.assertEqual(study.pins()["EXPERIMENT-B14.23.md"], native.PLAN)
        with patch.object(native, "PLAN", "0" * 64), self.assertRaises(ValueError):
            study.pins()
        roster = study.jobs()
        self.assertEqual(
            sha(study.encode(study.schedule(roster))),
            "b92f846efe4a27c7e0e0064621388d3f76dda3a2786fe1a4197c8e519bac604a",
        )
        self.assertEqual(
            list(roster),
            [
                "01-solo",
                "02-pressure",
                "03-notice",
                "04-blocked",
                "05-blocked",
                "06-notice",
                "07-pressure",
                "08-solo",
            ],
        )
        self.assertEqual(
            len({sha(j.request().encode("ascii")) for j in roster.values()}), 4
        )
        for job in roster.values():
            self.assertEqual(sum(op.kind == "put" for op in job.operations), 512)
            self.assertEqual(
                sum(op.kind in ("take", "fence") for op in job.operations), 512
            )
        with self.assertRaises(ValueError):
            study.timed("unknown")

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
                    patch("sys.argv", ["commit23", *args]),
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
