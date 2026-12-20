"""B14.23B. Synthetic, offline paced audit controls with no real timing runs."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import pace23 as ref
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.pace23 import Trial, audit
from clock_observer.validation18 import Stream
from verification import pace23 as cli, pace_native23 as native, study20


def fixture(done: int, delayed: bool = False) -> tuple[Trial, str]:
    # One result on the second grid position. Receipt at C pushes effective
    # validation beyond D despite the represented evidence being eligible.
    s = Stream(0, 10_000_000, (Event(4_900_000 if delayed else 2, Point(1, 1, 0, 1)),))
    trial = Trial(s, 200_000, first=2, count=1, real=True)
    warm = int(not delayed)
    receipt = "Q 1 5300000\n" if delayed else ""
    hz = 10_000_000 if os.name == "nt" else 1_000_000_000
    lo = -25_000_000 + 499_999 * 99_980
    hi = 26_000_000 + 499_999 * 100_020
    ready = 5_550_001 if delayed else 250_003
    start = max(5_300_000, ready)
    return trial, (
        f"P23 {hz} 2 1 {warm}\n{receipt}"
        f"E 2 500000 500000 5300000 1 {ready} {start} {start} 1 {start} 1 ok "
        f"{lo} {hi} 2 {start} {done}\nS 1 1\n"
    )


class Audit(unittest.TestCase):
    def test_crossing_and_late_receipt(self) -> None:
        for offset, kind in ((-1, "early"), (0, "tie"), (1, "late")):
            result = audit(*fixture(5_500_000 + offset))
            self.assertEqual(result["disposition"], {kind: 1})
            self.assertEqual(result["credited"], int(offset < 0))
            self.assertEqual(result["clears_199_of_200"], offset < 0)
        trial, wire = fixture(5_550_001, True)
        result = audit(trial, wire)
        self.assertEqual(result["ticks"]["validation_wait"]["p95"], 250_001)
        self.assertEqual(result["disposition"], {"late": 1})
        for bad in (
            wire.replace("Q 1 5300000", "Q 1 4899999"),
            wire.replace("Q 1 5300000", "Q 1 5300001"),
            wire.replace("5550001", "5300000"),
        ):
            with self.assertRaises(ArithmeticError):
                audit(trial, bad)

    def test_identity_order_bounds_and_occupancy(self) -> None:
        trial, wire = fixture(5_499_999)
        h, event, tail = wire.splitlines()
        for bad in (
            wire[:-1],
            wire + "\n",
            wire.replace("E 2", "E 02"),
            wire.replace("S 1 1", "S 1 2"),
            wire.replace(" 2 1 1\n", " 2 1 0\n"),
            wire.replace("E 2", "E -2"),
        ):
            with self.assertRaises(ArithmeticError):
                audit(trial, bad)
        for token in range(1, 18):
            row = event.split()
            row[token] = "unsupported" if token == 12 else "0"
            with self.subTest(token=token), self.assertRaises(ArithmeticError):
                audit(trial, f"{h}\n{' '.join(row)}\n{tail}\n")

    def test_trial_bounds_and_roster(self) -> None:
        sample = study20.generated(False)
        original = Trial(sample, 0)
        for kwargs in (
            dict(first=0),
            dict(first=122),
            dict(count=True),
            dict(count=121),
            dict(margin=400_000),
            dict(stall_id=1),
            dict(stall_ticks=2),
            dict(real=1),
        ):
            with self.assertRaises(ValueError):
                replace(original, **kwargs)
        roster = dict.fromkeys(study20.HOURS, sample)
        with self.assertRaises(ValueError):
            cli.schedule(roster)
        roster["withdrawal"] = study20.generated(True)
        trials = list(cli.schedule(roster).values())
        self.assertEqual(len(trials), 15)
        self.assertEqual(trials[:6], trials[6:12][::-1])
        self.assertEqual([t.stall_id for t in trials[12:]], [41, 41, 0])
        self.assertTrue(all(t.real and t.count == 120 for t in trials))
        self.assertGreater(trials[-1].first, 1)

    def test_no_hiding_uncleared_loss(self) -> None:
        t, wire = fixture(5_900_000)
        result = audit(replace(t, stall_id=1, stall_ticks=600_000), wire)
        self.assertIsNone(result["recovery_id"])
        self.assertEqual(result["loss_ranges_inclusive"], [[2, 2]])
        self.assertEqual(result["longest_loss_ticks"], ref.GRID)
        with self.assertRaises(ArithmeticError):
            audit(replace(t, stall_id=1, stall_ticks=600_001), wire)

    @unittest.skipUnless(
        os.name == "nt", "private ledger requires local Windows storage"
    )
    def test_write_once_digest_binding_replay_and_tamper(self) -> None:
        trial, wire = fixture(5_400_000)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "work"

            def run(digest: str | None, t: Trial = trial) -> dict:
                return cli.ledger(
                    Path("unused"),
                    folder,
                    digest,
                    {"image": "mock"},
                    {"a": t},
                    lambda: None,
                )

            with patch.object(native, "invoke", return_value=wire) as call:
                report = run(None)
                with self.assertRaises(ValueError):
                    run(None)
                digest = report["manifest"]
                self.assertEqual(run(digest), report)
                with self.assertRaises(ValueError):
                    run("0" * 64)
                with self.assertRaises(ValueError):
                    run(digest, replace(trial, margin=0))
                (folder / "a.txt").write_bytes(
                    wire.replace("5400000", "5400001").encode("ascii")
                )
                with self.assertRaises(ValueError):
                    run(digest)
                call.assert_called_once()


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class Integration(unittest.TestCase):
    def test_generated_controls_and_overflow_corruption(self) -> None:
        with native.build() as exe:
            results = cli.controls(exe)
            self.assertEqual(results["pressure"]["peak_waiting"], 4)
            self.assertEqual(results["frozen"]["longest_loss_ticks"], 120 * ref.GRID)
            self.assertEqual(results["tail"]["loss_ranges_inclusive"], [[231, 240]])
            trial = cli.examples()["pressure"]
            wire = native.invoke(exe, trial.request())
            lines = wire.splitlines()
            for idx, token in ((42, 15), (42, 16), (46, 17), (52, 11), (53, 9)):
                bad = lines.copy()
                pos = next(
                    i for i, line in enumerate(lines) if line.startswith(f"E {idx} ")
                )
                row = bad[pos].split()
                row[token] = str(int(row[token]) + 1)
                bad[pos] = " ".join(row)
                with (
                    self.subTest(idx=idx, token=token),
                    self.assertRaises(ArithmeticError),
                ):
                    audit(trial, "\n".join(bad) + "\n")
