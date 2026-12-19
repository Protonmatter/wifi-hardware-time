"""B4 synthetic bundles exercise the real writers, readers and independent checks without work or waits."""

from __future__ import annotations

import contextlib
from dataclasses import asdict
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import cost
from clock_observer.capture import capture, encode, sha
from clock_observer.cost_evidence import load_arm, load_block
from clock_observer.model import NS
from clock_observer.polling import Schedule
from tests.test_transitions_series import synthetic, Source
from verification import cost_trial as trial, verify_cost
from verification.transition_trial import Query


def arm(folder: Path, mode: str, label: str, first: int) -> dict:
    folder.mkdir()
    record = synthetic(15, first).record
    capture(folder / "local", Source(record), seconds=15, period_ms=250, reads=7, label=label)
    q = []
    waits = []
    sched = Schedule(mode)
    previous = 0
    for i, row in enumerate(record.rows):
        wall = first + i * NS // 4 - 10_000
        if i:
            while True:
                deadline = sched.target(wall)
                waits.append([previous + 1000, deadline, deadline, wall])
                if deadline == wall:
                    break
                periodic = Query(
                    deadline + 100,
                    deadline + 200,
                    10**6,
                    10**6 + 20 * (deadline >= first + 375_000_000),
                    False,
                    0,
                )
                q.append(asdict(periodic))
                previous = periodic.available
                sched.observe(previous, periodic.nominal, periodic.adjusted)
        if mode != "base":
            guard = Query(wall + 7900, wall + 8000, row.adjusted, row.nominal, False, 0, i)
            sched.observe(guard.available, guard.nominal, guard.adjusted)
            q.append(asdict(guard))
        sched.observe(row.available, row.nominal, row.adjusted)
        previous = row.available
    raw = encode(dict(queries=q, waits=waits))
    (folder / "timing.json").write_bytes(raw)
    c = len(waits) * 3000
    end = record.rows[-1].available + 500
    return dict(
        policy=mode,
        start=[first - 20000, 0, 1, first - 19500],
        stop=[end, 12, c, end + 100],
        saved=[end + 200, 14, c + 100, end + 300],
        timing_sha256=sha(raw),
        native_sha256=sha((folder / "local/complete.json").read_bytes()),
    )


def bundle(root):
    plan = trial.design()
    header = encode(plan)
    (root / "trial.json").write_bytes(header)
    seals = []
    for spec in plan["blocks"]:
        i = spec["index"]
        block = root / f"block-{i:02}"
        block.mkdir()
        start = 200 * i * NS
        arms = [
            arm(block / name, name, spec["label"], start + (6 + j * 16) * NS)
            for j, name in enumerate(spec["order"])
        ]
        stop = arms[-1]["saved"][-1] + NS // 10
        worker = (
            None
            if spec["label"] == "idle"
            else dict(start_ns=start - NS, end_ns=stop + NS, cpu_ns=88 * NS, batches=4700, reason="finished")
        )
        data = encode(dict(index=i, begin_ns=start, end_ns=stop, arms=arms, worker=worker))
        (block / "receipt.json").write_bytes(data)
        seals.append(sha(data))
    (root / "complete.json").write_bytes(
        encode(dict(schema=trial.VERSION, trial_sha256=sha(header), receipts=seals))
    )


class B4Trial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        bundle(cls.root)

    def test_end_to_end_and_independent_tamper_detection(self):
        output = self.root / "report.json"
        with (
            patch("sys.argv", ["cost", str(self.root), "--output", str(output)]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(cost.main(), 0)
        report = json.loads(output.read_bytes())
        audit = verify_cost.verify(self.root, report)
        self.assertEqual(audit["verified_seconds"], 1080)
        self.assertEqual(audit["endpoint_corners"], 4320)
        self.assertFalse(report["campaign_pass"])
        self.assertIsNone(report["utc_accuracy_ns"])
        self.assertEqual(report["external_reference"], "unavailable")
        self.assertTrue(report["decision"]["sufficient"])
        report["decision"]["selected"] = "unknown"
        with self.assertRaises(AssertionError):
            verify_cost.verify(self.root, report)
        report["arms"][0]["cost"]["cycles"] += 1
        with self.assertRaisesRegex(AssertionError, "accounting"):
            verify_cost.verify(self.root, report)
        report["arms"][0]["seconds"][0]["sparse"]["residual_fs"] += 1
        with self.assertRaisesRegex(AssertionError, "error or interval"):
            verify_cost.verify(self.root, report)

    def test_reversed_wrong_order_and_missing_worker_receipts(self):
        path = self.root / "block-02"
        raw = (path / "receipt.json").read_bytes()
        spec = trial.design()["blocks"][1]
        for change in (
            lambda d: d["worker"].update(reason="deadline"),
            lambda d: d.update(worker=None),
            lambda d: d["worker"].update(start_ns=d["end_ns"]),
            lambda d: d["arms"].reverse(),
            lambda d: d["arms"].pop(),
            lambda d: d["arms"][0].update(start=[0, 2, True, 1]),
            lambda d: d["arms"][0]["stop"].__setitem__(2, 0),
            lambda d: d.update(begin_ns=d["arms"][0]["start"][0]),
        ):
            data = json.loads(raw)
            change(data)
            with self.assertRaises(ValueError):
                load_block(path, spec, encode(data))

    def test_broken_wait_or_query_not_admitted_even_if_rehashed(self):
        folder = self.root / "block-01"
        rec = next(
            r for r in json.loads((folder / "receipt.json").read_bytes())["arms"] if r["policy"] == "adaptive"
        )
        arm_path = folder / "adaptive"
        path = arm_path / "timing.json"
        old = path.read_bytes()
        try:
            for change in (
                lambda d: d["waits"][0].__setitem__(1, d["waits"][0][1] - 1),
                lambda d: d["queries"][0].update(guard=None),
                lambda d: d["queries"][1].update(error=True),
                lambda d: d["queries"][1].update(extra=1),
                lambda d: d.update(waits=[]),
            ):
                value = json.loads(old)
                change(value)
                data = encode(value)
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    load_arm(arm_path, "adaptive", "idle", dict(rec, timing_sha256=sha(data)))
        finally:
            path.write_bytes(old)

    def test_missing_completion_or_changed_design(self):
        for name in ("complete.json", "trial.json", "block-01/receipt.json"):
            path = self.root / name
            raw = path.read_bytes()
            try:
                path.write_bytes(raw + b" ")
                with self.assertRaises(ValueError):
                    cost.replay(self.root)
            finally:
                path.write_bytes(raw)
