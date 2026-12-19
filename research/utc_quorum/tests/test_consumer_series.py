"""End-to-end B9 offline bundles, semantic mutations and decision boundaries."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer.capture import encode, sha
from clock_observer.consumer_evidence import load_trial, check_call, check_loop
from clock_observer.consumer_report import cell, compare, quantization, report, stats
from tests import test_order_series as b7
from verification import (
    compact as c,
    consumer_trial as trial,
    verify_consumer as verify,
)


def fixture(root: Path) -> None:
    image = b"opaque evidence"
    (root / "native").mkdir()
    (root / "native/compact.dll").write_bytes(image)
    build = dict(
        architecture="win-arm64",
        compiler_version=1,
        source_sha256=sha(c.source()),
        binary_sha256=sha(image),
        compiler_sha256="1" * 64,
    )
    plan = trial.design("b" * 32, build)
    original = b7.Source.sample

    def arm(folder: Path, spec: dict) -> bytes:
        rows = []

        def sample(self, i, n):
            row = original(self, i, n)
            reads = tuple((a, b, w // 100 * 100) for a, b, w in row.reads)
            # Leave space before the archival read for a measurable consumer.
            if i % 5 == 4:
                reads = tuple(
                    (a - d, b - d, w - d)
                    for (a, b, w), d in zip(
                        reads, (0, 0, 1500, 3000, 4500, 6000, 7500, 0), strict=True
                    )
                )
            rows.append(reads)
            return replace(row, reads=reads)

        with patch.object(b7.Source, "sample", sample):
            receipt = json.loads(make_arm(folder, spec))

        def call(pair, reads):
            p, v = pair
            first = reads[0][0]
            start = first - 400
            delay = {"python": 6000, "full": 2500, "compact": 100}[p]
            ready = reads[-1][1] + delay
            preliminary = (
                [(first - 300, first - 100, reads[0][2])] if v == "one" else []
            )
            raw = c.recover(preliminary + list(reads))
            return dict(
                path=p,
                variant=v,
                begin=start,
                dispatched=reads[-1][1],
                ready=ready,
                audit=ready + 100,
                raw=raw,
                result=verify.oracle(raw, start),
            )

        targets = [
            dict(call(pair, rows[5 * i + 4][:7]), slot=5 * i + 4)
            for i, pair in enumerate(spec["targets"])
        ]
        warmups = []
        for i, pair in enumerate(spec["warmups"]):
            t = receipt["begin_ns"] + 10000 * (i + 1)
            warmups.append(call(pair, [(t, t, 100)] * 7))
        t = receipt["stop"][3]
        loops = []
        for v in spec["loops"]:
            raw = c.recover([(t, t, 100)] * (8 if v == "one" else 7))
            loops.append(
                dict(
                    begin=t,
                    end=t,
                    variant=v,
                    raw=[raw] * 32,
                    selected=[verify.oracle(raw, None)] * 32,
                )
            )
        side = encode(dict(targets=targets, warmups=warmups, loops=loops))
        (folder / "calls.json").write_bytes(side)
        return encode(dict(receipt, calls_sha256=sha(side)))

    make_arm = b7.arm
    with (
        patch.object(b7.trial, "design", return_value=plan),
        patch.object(b7.trial, "VERSION", trial.VERSION),
        patch.object(b7, "arm", arm),
    ):
        b7.bundle(root)


class Gates(unittest.TestCase):
    def test_empty_and_cutoffs(self):
        self.assertIsNone(stats([])["median2"])
        self.assertFalse(cell([])["coverage"])
        self.assertFalse(compare([], [])["passed"])
        self.assertTrue(compare([80] * 42 + [100] * 21, [100] * 63)["passed"])
        self.assertFalse(compare([80] * 41 + [100] * 22, [100] * 63)["passed"])
        self.assertFalse(compare([81] * 48, [100] * 48)["passed"])
        self.assertFalse(compare([80] * 45 + [101] * 3, [100] * 48)["passed"])
        for n in (1, 2, 19, 20, 21, 39, 40, 48):
            values = list(range(n))
            self.assertEqual(stats(values), verify.metric(values))

    def test_shared_ticks_with_advancing_wall(self):
        result = quantization([dict(raw=[[1, 1, i] for i in range(7)])])
        self.assertEqual(result["positions"][0], 1)
        self.assertEqual(result["identical_brackets_different_wall"], 6)
        self.assertEqual(result["shared_wall_up"], 6)
        self.assertEqual(result["equal_qpc"], 7)


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name)
        fixture(cls.path)
        cls.series = load_trial(cls.path)

    def test_replay_and_independent_checks(self):
        result = report(self.series)
        self.assertEqual(result["observed"], 576)
        self.assertTrue(result["sufficient"])
        self.assertEqual(verify.audit(self.series, result)["batch_items"], 768)
        self.assertTrue(result["candidate"])
        result["workloads"]["idle"]["cells"]["one"]["arms"]["compact"]["ready"][
            "p95"
        ] += 1
        with self.assertRaises(ValueError):
            verify.audit(self.series, result)

    def test_missing_pairs_are_counted(self):
        r = self.series.runs[0]
        changed = replace(r, reasons=dict(r.reasons))
        s = replace(self.series, runs=[changed] + self.series.runs[1:])
        for i in range(6):
            changed.reasons[
                4
                + 5
                * (
                    i * 6
                    + next(
                        j
                        for j, v in enumerate(r.calls["targets"][6 * i : 6 * i + 6])
                        if v["variant"] == "one"
                    )
                )
            ] = "power_uncovered"
            data = report(s)
            self.assertEqual(data["sufficient"], i < 5)
            self.assertEqual(data["candidate"], i < 5)
            # Reporting honors an exclusion. The independent eligibility
            # check must also catch this artificial, unwitnessed change.
            with self.assertRaises(ValueError):
                verify.audit(s, data)

    def test_secondary_arithmetic_mutations(self):
        for keys in [
            ("quantization", "compact", "none", "equal_qpc"),
            ("startup", "python", "first_use_ns", "first"),
            ("workloads", "idle", "batches", "one", "last", "age_ns", "p95"),
            ("workloads", "loaded", "cells", "one", "comparisons", "python", "wins"),
            ("workloads", "loaded", "cells", "none", "comparisons", "full", "ties"),
            ("workloads", "idle", "one_minus_none", "compact", "ready", "wins"),
        ]:
            result = report(self.series)
            data = result
            for k in keys[:-1]:
                data = data[k]
            data[keys[-1]] += 1
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                verify.audit(self.series, result)

    def test_selected_envelope_uses_only_emitted_fields(self):
        from clock_observer.consumer_evidence import reduced
        from clock_observer.model import Model

        run = self.series.runs[0]
        row = run.trace.arm.native.rows[4]
        choice = run.calls["targets"][0]["result"][:5]
        self.assertEqual(choice[0], 1)
        view = reduced(row, choice)
        self.assertEqual(view.best, row.best)
        self.assertEqual(view.reads[0][0], row.reads[0][0])
        self.assertEqual(view, reduced(replace(row, reads=()), choice))
        before = replace(run.trace.arm.native.rows[3], available=row.reads[0][0])
        model = Model()
        model.push(before)
        self.assertEqual(model.push(view).reason, "availability_overlap")

    def test_call_mutations(self):
        run = self.series.runs[0]
        old = run.calls["targets"][0]
        row = run.trace.arm.native.rows[4]
        for change in (
            "early",
            "late",
            "off_grid",
            "slot",
            "bool_index",
            "nonwinner",
            "wall",
        ):
            data = deepcopy(old)
            if change == "early":
                data["ready"] = data["begin"]
            elif change == "late":
                data["audit"] = row.available + 100
            elif change == "off_grid":
                data["begin"] += 1
            elif change == "slot":
                data["slot"] = 5
            elif change == "bool_index":
                data["result"][0] = True
            elif change == "nonwinner":
                data["raw"][-1][2] += 1
            else:
                data["result"][4] += 100
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_call(data, [old["path"], old["variant"]], 0, row.available, row)
        loop = deepcopy(run.calls["loops"][0])
        loop["selected"][-1][3] += 1
        with self.assertRaises(ValueError):
            check_loop(loop, loop["variant"], loop["begin"], loop["end"])

    def test_opaque_binary_and_sidecar_seals(self):
        for name in (
            "native/compact.dll",
            "trial.json",
            "run-01/calls.json",
            "run-01/receipt.json",
            "power/complete.json",
        ):
            p = self.path / name
            data = p.read_bytes()
            try:
                p.write_bytes(data + b" ")
                with self.assertRaises(ValueError):
                    load_trial(self.path)
            finally:
                p.write_bytes(data)
