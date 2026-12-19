"""Offline B2 native cadence tests. Neither Windows sampling nor a worker is started."""

from __future__ import annotations

import contextlib
from dataclasses import replace
from fractions import Fraction
import io
import itertools
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from clock_observer import native
from clock_observer.capture import Record, capture, encode, sha
from clock_observer.model import Model, NS, Observation, SCALE
from verification import native_trial as trial
from verification.verify_native import check as verify


class Synthetic:
    hz = 10_000_000

    def __init__(self, begin, hz, drift=0):
        self.t = begin
        self.step = NS // hz
        self.drift = drift

    def now(self):
        return self.t

    def sleep(self, dt):
        self.t += dt

    def sample(self, i, count):
        q = self.t
        wall = 1_800_000_000 * NS + q + self.drift * i + 100
        reads = tuple((q + 400 * j, q + 400 * j + 200, wall + 400 * j) for j in range(count))
        self.t = q + 4000
        return Observation(i, reads, q + 3000, self.t, 10**7, 10**7, False, "ac", q, 0, 10)


def synthetic_record(hz=4, seconds=1):
    rows = [Synthetic(NS + i * (NS // hz), hz).sample(i, 7) for i in range(hz * seconds + 1)]
    return from_rows(rows, seconds)


def from_rows(rows, seconds):
    m = Model()
    return Record({"seconds": seconds}, {}, rows, [m.push(row) for row in rows])


def write_bundle(root):
    spec = trial.design()
    plan = encode(spec)
    (root / "trial.json").write_bytes(plan)
    start = NS
    receipts = []
    for p in spec["pairs"]:
        path = root / f"pair-{p['index']:02}"
        path.mkdir()
        pair_start = start - 10_000
        arms = []
        for hz in p["rates"]:
            folder = path / f"{hz}hz"
            source = Synthetic(start, hz, drift=200 if hz == 4 else 30)
            capture(folder, source, seconds=60, reads=7, period_ms=1000 // hz, label=p["label"])
            arms.append(
                dict(
                    hz=hz,
                    begin_ns=start - 5000,
                    end_ns=source.t + 1000,
                    cpu_ns=hz * 10**6,
                    completion_sha256=sha((folder / "complete.json").read_bytes()),
                )
            )
            start = source.t + NS
        worker = None
        if p["label"] == "loaded":
            worker = dict(
                start_ns=pair_start, end_ns=start - 5000, cpu_ns=118 * NS, batches=1000, reason="finished"
            )
        start += NS
        raw = encode(dict(index=p["index"], arms=arms, worker=worker))
        (path / "receipt.json").write_bytes(raw)
        receipts.append(sha(raw))
    (root / "complete.json").write_bytes(
        encode(dict(schema=trial.VERSION, trial_sha256=sha(plan), receipt_sha256=receipts))
    )


class NativeTests(unittest.TestCase):
    def test_aborted_pair_reaps_worker_and_writes_no_receipt(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(trial.mp, "get_context") as context,
            patch.object(trial, "_arm", side_effect=KeyboardInterrupt),
        ):
            worker = context.return_value.Process.return_value
            worker.is_alive.side_effect = [True, False]
            channel, child = Mock(), Mock()
            channel.recv.return_value = "ready"
            context.return_value.Pipe.return_value = (channel, child)
            folder = Path(tmp) / "loaded"
            with self.assertRaises(KeyboardInterrupt):
                trial._pair(folder, trial.design()["pairs"][1])
            channel.close.assert_called_once()
            child.close.assert_called_once()
            worker.terminate.assert_called_once()
            worker.close.assert_called_once()
            self.assertFalse((folder / "receipt.json").exists())

    def test_incomplete_and_invalid_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "bad.json"
            with patch("sys.argv", ["native", tmp, "--output", str(output)]), self.assertLogs(level="ERROR"):
                self.assertEqual(native.main(), 2)
            self.assertFalse(output.exists())
            with (
                patch.object(native, "replay", return_value={"decision": {"sufficient": False}}),
                patch("sys.argv", ["native", tmp, "--output", str(output)]),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(native.main(), 3)
            self.assertFalse(json.loads(output.read_bytes())["decision"]["sufficient"])

    def test_protocol_balance_and_inert_cli(self):
        design = trial.design()
        for label in ("idle", "loaded"):
            orders = [item["rates"] for item in design["pairs"] if item["label"] == label]
            self.assertEqual(orders.count([4, 10]), 2)
            self.assertEqual(orders.count([10, 4]), 2)
        self.assertEqual(design["seconds"], 60)
        with (
            patch("sys.argv", ["trial", "--output", "irrelevant"]),
            patch.object(trial, "collect") as called,
            contextlib.redirect_stderr(io.StringIO()),
        ):
            with self.assertRaises(SystemExit) as err:
                trial.main()
            self.assertEqual(err.exception.code, 2)
            called.assert_not_called()

    def test_cannot_append_or_run_without_ac(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(trial, "OnAC") as source:
            source.return_value.power.return_value = "battery"
            child = Path(tmp) / "blocked"
            with self.assertRaises(trial.Hold):
                trial.collect(child)
            self.assertFalse(child.exists())
            source.return_value.power.return_value = "ac"
            with self.assertRaises(FileExistsError):
                trial.collect(Path(tmp))

    def test_unchanged_rate_and_recovery_after_gap(self):
        for hz in (4, 10):
            rec = synthetic_record(hz, seconds=3)
            scored = native.blocks(rec, hz)
            self.assertEqual([s["residual_fs"] for s in scored], [0] * 3)
            rows = rec.rows.copy()
            del rows[hz]
            recovered = native.blocks(from_rows(rows, 3), hz)
            self.assertEqual([b["reason"] for b in recovered], ["missing_slot", "missing_slot", None])

    def test_discontinuous_and_out_of_horizon(self):
        rec = synthetic_record()
        for replacement in (dict(error=5), dict(power="battery"), dict(available=rec.rows[3].best[0])):
            rows = rec.rows.copy()
            rows[2] = replace(rows[2], **replacement)
            self.assertTrue(native.blocks(from_rows(rows, 1), 4)[0]["reason"])
        # Change elapsed time and wall readings equally to isolate the horizon check.
        for delay, expected in ((50_000_000, None), (50_000_001, "horizon")):
            last = rec.rows[-1]
            late = replace(
                last,
                reads=tuple((a + delay, b + delay, c + delay) for a, b, c in last.reads),
                available=last.available + delay,
                begin=last.begin + delay,
                unbiased=last.unbiased + delay,
            )
            self.assertEqual(native.blocks(from_rows(rec.rows[:-1] + [late], 1), 4)[0]["reason"], expected)

    def test_signed_endpoints_with_noninteger_rate(self):
        rec = synthetic_record()
        rows = [replace(s, adjusted=10_000_000 + 17 * i) for i, s in enumerate(rec.rows)]
        result = native.blocks(from_rows(rows, 1), 4)[0]
        extremes = []
        for q in itertools.product(*(s.best[:2] for s in rows)):
            pred = sum(Fraction(s.nominal, s.adjusted) * (q[i + 1] - q[i]) for i, s in enumerate(rows[:-1]))
            extremes.append((rows[-1].best[2] - rows[0].best[2] - pred) * SCALE)
        self.assertLessEqual(result["low_fs"], min(extremes))
        self.assertGreaterEqual(result["high_fs"], max(extremes))
        self.assertLessEqual(abs(result["residual_fs"] - sum(extremes) / 32), 2)

    def test_rank_magnitudes_and_empty_coverage(self):
        rows = [
            dict(reason=None, residual_fs=-i, low_fs=-i - 2, high_fs=-i + 3, rate_change=False)
            for i in range(1, 21)
        ]
        stats = native.scores(rows)
        self.assertEqual(stats["p95_abs_fs"], 19)
        self.assertEqual(stats["p95_range_fs"], [16, 21])
        self.assertEqual(native.scores(rows[:1])["p95_range_fs"], [0, 3])
        self.assertIsNone(native.scores([dict(reason="gap")])["p95_abs_fs"])

    def test_decision_boundaries(self):
        def group(p95, peak, spread, missed=0):
            return dict(p95_abs_fs=p95, peak_abs_fs=peak, p95_range_fs=spread, missed=missed)

        a = group(100, 140, [90, 110])
        b = group(99, 140, [80, 89])
        self.assertTrue(native.judge(a, b, [True, False, True, True], 57)["strict_read_advantage"])
        self.assertFalse(native.judge(a, b, [True] * 4, 56)["sufficient"])
        self.assertFalse(native.judge(a, b, [True, False, True, False], 60)["repeatable"])
        for change in (dict(p95_abs_fs=100), dict(peak_abs_fs=141), dict(missed=1)):
            self.assertFalse(native.judge(a, dict(b, **change), [True] * 4, 60)["repeatable"])
        overlap = native.judge(a, dict(b, p95_range_fs=[80, 90]), [True] * 4, 60)
        self.assertTrue(overlap["repeatable"])
        self.assertFalse(overlap["strict_read_advantage"])


class BundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        write_bundle(cls.root)

    def test_complete_replay_no_overwrite(self):
        output = self.root / "summary.json"
        with (
            patch("sys.argv", ["native", str(self.root), "--output", str(output)]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(native.main(), 0)
            data = output.read_bytes()
            with self.assertLogs(level="ERROR"):
                self.assertEqual(native.main(), 2)
        self.assertEqual(output.read_bytes(), data)
        report = json.loads(data)
        self.assertFalse(report["campaign_pass"])
        self.assertIsNone(report["utc_accuracy_ns"])
        self.assertEqual(len(report["pairs"]), 8)
        self.assertTrue(report["decision"]["repeatable"])
        self.assertEqual(verify(self.root, report)["verified_seconds"], 960)
        first = report["pairs"][0]["arms"]["4"]["blocks"][0]
        first["residual_fs"] += 1
        with self.assertRaises(AssertionError):
            verify(self.root, report)
        first["residual_fs"] -= 1
        report["decision"]["repeatable"] = False
        with self.assertRaises(AssertionError):
            verify(self.root, report)
        for label in ("idle", "loaded"):
            by_rate = report["groups"][label]
            self.assertEqual(by_rate["4"]["p95_abs_fs"], 800 * SCALE)
            self.assertEqual(by_rate["10"]["p95_abs_fs"], 300 * SCALE)
            self.assertEqual(by_rate["4"]["matched"], 240)
            self.assertEqual(by_rate["10"]["matched"], 240)

    def test_trial_and_completion_hashes(self):
        for name in ("trial.json", "complete.json", "pair-01/receipt.json", "pair-01/4hz/complete.json"):
            file = self.root / name
            data = file.read_bytes()
            try:
                file.write_bytes(data + b" ")
                with self.assertRaises(ValueError):
                    native.replay(self.root)
            finally:
                file.write_bytes(data)

    def test_receipts_fail_even_when_rehashed(self):
        path = self.root / "pair-02/receipt.json"
        original = path.read_bytes()
        file = self.root / "complete.json"
        completion = file.read_bytes()
        cases = [
            lambda r: r["arms"].reverse(),
            lambda r: r["worker"].update(reason="deadline"),
            lambda r: r["worker"].update(end_ns=r["arms"][1]["begin_ns"]),
            lambda r: r["worker"].update(batches=True),
            lambda r: r["arms"][0].update(cpu_ns=-1),
            lambda r: r["arms"][1].update(begin_ns=r["arms"][0]["begin_ns"]),
        ]
        try:
            for tamper in cases:
                body = json.loads(original)
                tamper(body)
                data = encode(body)
                path.write_bytes(data)
                done = json.loads(completion)
                done["receipt_sha256"][1] = sha(data)
                file.write_bytes(encode(done))
                with self.assertRaises(ValueError):
                    native.replay(self.root)
        finally:
            path.write_bytes(original)
            file.write_bytes(completion)
