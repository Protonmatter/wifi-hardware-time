"""Offline B5 recordings. No waits, load workers or platform queries."""

from __future__ import annotations

import contextlib
from copy import deepcopy
from dataclasses import asdict, replace
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import budget_report as report
from clock_observer.budget import Budget
from clock_observer.budget_evidence import load_run
from clock_observer.capture import capture, encode, sha
from clock_observer.model import NS, SCALE
from clock_observer.polling import MARGIN, Schedule
from clock_observer.transition_evidence import post
from tests.test_transitions_series import synthetic, Source
from verification import (
    budget_reference as ref,
    budget_trial as trial,
    verify_budget as audit,
)
from verification.transition_trial import Query
from verification.budget_consistency import pairs


def make_arm(folder: Path, spec: dict) -> bytes:
    """A 20 ppm pulse starts at 375 ms on alternating seconds for forty seconds."""
    folder.mkdir()
    first = spec["index"] * 100 * NS
    sequence = synthetic(60, first).record
    mode = spec["mode"]
    state = Budget() if mode == "budget" else Schedule(mode)
    waits = []
    queries = []
    previous = 0

    def on(t: int) -> tuple[int, int]:
        duration = min(40 * NS, max(0, t - first - 375_000_000))
        periods, phase = divmod(duration, 2 * NS)
        return periods * NS + min(phase, NS), int(
            duration > 0 and phase < NS and periods < 20
        )

    def update(q: Query, row=None) -> None:
        if row is None:
            queries.append(asdict(q))
        if isinstance(state, Budget):
            state.observe(q, row)
        else:
            state.observe(q.available, q.nominal, q.adjusted)

    for i, base in enumerate(sequence.rows):
        middle = first + i * NS // 4
        wall = middle - 10_000
        active, high = on(middle)
        w = 1_800_000_000 * NS + middle + active // 50_000
        row = replace(
            base,
            nominal=10**6 + 20 * high,
            reads=tuple((a, b, w + j * 500) for j, (a, b, _) in enumerate(base.reads)),
        )
        sequence.rows[i] = row
        if i:
            while True:
                due = state.due
                target = due if due < wall - MARGIN else wall
                waits.append([previous + 1000, target, target, wall])
                if target == wall:
                    break
                q = Query(
                    target + 100,
                    target + 200,
                    10**6,
                    10**6 + 20 * on(target + 200)[1],
                    False,
                    0,
                )
                update(q)
                previous = q.available
        update(
            Query(middle - 2100, middle - 2000, row.adjusted, row.nominal, False, 0, i)
        )
        update(post(row), row)
        previous = row.available

    capture(
        folder / "local",
        Source(sequence),
        seconds=60,
        period_ms=250,
        reads=7,
        label=spec["label"],
    )
    raw = encode(dict(queries=queries, waits=waits))
    (folder / "timing.json").write_bytes(raw)
    end = previous + 500
    begin = first - 6 * NS
    cycles = 3000 * len(waits)
    worker = (
        None
        if spec["label"] == "idle"
        else dict(
            start_ns=begin - 100,
            end_ns=end + 1000,
            cpu_ns=62 * NS,
            batches=100,
            reason="finished",
        )
    )
    return encode(
        dict(
            index=spec["index"],
            mode=mode,
            begin_ns=begin,
            start=[first - 20000, 0, 1, first - 19500],
            stop=[end, 10, cycles, end + 100],
            saved=[end + 200, 14, cycles + 100, end + 300],
            worker=worker,
            timing_sha256=sha(raw),
            native_sha256=sha((folder / "local/complete.json").read_bytes()),
        )
    )


def bundle(root: Path) -> None:
    plan = trial.design()
    raw = encode(plan)
    (root / "trial.json").write_bytes(raw)
    seals = []
    for spec in plan["runs"]:
        p = root / f"run-{spec['index']:02}"
        data = make_arm(p, spec)
        (p / "receipt.json").write_bytes(data)
        seals.append(sha(data))
    (root / "complete.json").write_bytes(
        encode(dict(schema=trial.VERSION, trial_sha256=sha(raw), receipts=seals))
    )


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        bundle(cls.root)
        cls.spec = trial.design()["runs"]
        cls.path = cls.root / "run-02"
        cls.trace = load_run(
            cls.path, cls.spec[1], (cls.path / "receipt.json").read_bytes()
        )

    def test_whole_trial_and_separate_audit(self):
        output = self.root / "report.json"
        with (
            patch("sys.argv", ["report", str(self.root), "--output", str(output)]),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(report.main(), 0)
        result = json.loads(output.read_bytes())
        self.assertIsNone(result["utc_accuracy_ns"])
        self.assertFalse(result["campaign_pass"])
        self.assertTrue(result["decision"]["follow_up"])
        summary = audit.verify(self.root, result)
        self.assertEqual(summary["verified_seconds"], 1080)
        self.assertEqual(summary["endpoint_corners"], 4320)
        self.assertEqual(
            result["groups"]["idle"]["budget"]["scores"]["transition"]["eligible"], 120
        )
        # Changing a single fs or ns must be observable in a direct recomputation.
        first = self.root / "run-01"
        raw = json.loads((first / "receipt.json").read_bytes())
        for change in (
            lambda d: d["seconds"][0]["selected"].update(residual_fs=0),
            lambda d: d["shadow"]["5000ns-100ppm"].update(supported_ns=1),
            lambda d: d["seconds"][0]["placement"]["100"]["single"].update(low_fs=1),
        ):
            copy = deepcopy(result["runs"][0])
            change(copy)
            with self.assertRaises(AssertionError):
                audit._measure(first, raw, copy)

    def test_missing_worker_reversed_snapshots_or_failed_worker(self):
        folder = self.root / "run-05"
        data = (folder / "receipt.json").read_bytes()
        for change in (
            lambda r: r.update(worker=None),
            lambda r: r["worker"].update(reason="expired"),
            lambda r: r["stop"].__setitem__(2, 0),
            lambda r: r.update(begin_ns=r["start"][0]),
        ):
            receipt = json.loads(data)
            change(receipt)
            with self.assertRaises(ValueError):
                load_run(folder, self.spec[4], encode(receipt))

    def test_tampering_despite_recomputed_digest(self):
        path = self.path / "timing.json"
        raw = path.read_bytes()
        receipt = json.loads((self.path / "receipt.json").read_bytes())
        try:
            for change in (
                lambda d: d["waits"][0].__setitem__(1, d["waits"][0][1] - 1),
                lambda d: d["queries"][0].update(guard=None),
                lambda d: d["queries"][1].update(begin=0),
                lambda d: d["queries"][2].update(error=True),
                lambda d: d.update(waits=[]),
            ):
                data = json.loads(raw)
                change(data)
                encoded = encode(data)
                path.write_bytes(encoded)
                with self.assertRaises(ValueError):
                    load_run(
                        self.path,
                        self.spec[1],
                        encode(dict(receipt, timing_sha256=sha(encoded))),
                    )
        finally:
            path.write_bytes(raw)

    def test_duplicate_field_in_rehashed_native_plan(self):
        plan = self.path / "local/plan.json"
        done = self.path / "local/complete.json"
        before, seal = plan.read_bytes(), done.read_bytes()
        try:
            plan.write_bytes(b'{"reads":1,' + before[1:])
            done.write_bytes(
                encode(dict(json.loads(seal), plan_sha256=sha(plan.read_bytes())))
            )
            receipt = json.loads((self.path / "receipt.json").read_bytes())
            receipt["native_sha256"] = sha(done.read_bytes())
            with self.assertRaisesRegex(ValueError, "native receipt"):
                load_run(self.path, self.spec[1], encode(receipt))
        finally:
            plan.write_bytes(before)
            done.write_bytes(seal)

    def test_bound_to_plan_and_completion(self):
        for name in ("complete.json", "trial.json", "run-03/receipt.json"):
            path = self.root / name
            old = path.read_bytes()
            try:
                path.write_bytes(old + b" ")
                with self.assertRaises(ValueError):
                    report.replay(self.root)
            finally:
                path.write_bytes(old)

    def test_optional_reference_detects_shared_bias_and_rejects_wrong_mapping(self):
        t = self.trace
        record = t.arm.native
        target = record.rows[200]
        # At second 49 the true slope is one. Add a common +2 ms local bias.
        utc = target.best[2] - 2_000_000
        provenance = b"synthetic +2 ms Windows, reference +/-50 ns"
        seal = sha((self.root / "complete.json").read_bytes())
        sample = dict(
            recording=record.plan["id"],
            second=49,
            target_twice_ns=target.q2,
            lo_utc_ns=utc - 50,
            hi_utc_ns=utc + 50,
        )
        source = dict(
            schema="wht/budget-reference-v1",
            kind="synthetic",
            trial_sha256=seal,
            provenance_sha256=sha(provenance),
            same_boot=True,
            independent_path=True,
            calibration_included=True,
            qpc_hz=Source.hz,
            samples=[sample],
        )
        a = ref.compare([t], seal, source, provenance)
        self.assertEqual(a["compared"], 1)
        self.assertFalse(a["reference_validated"])
        self.assertIsNone(a["utc_accuracy_ns"])
        self.assertEqual(report.score(t)[49]["selected"]["residual_fs"], 0)
        for lane in ("sparse", "selected"):
            self.assertEqual(
                a["samples"][0][lane],
                dict(error_low_fs=1_999_750 * SCALE, error_high_fs=2_000_250 * SCALE),
            )
        for change in (
            dict(samples=[sample, sample]),
            dict(samples=[dict(sample, target_twice_ns=target.q2 - 1)]),
            dict(samples=[dict(sample, second=-1)]),
            dict(samples=[dict(sample, lo_utc_ns=utc + 51)]),
            dict(qpc_hz=1),
            dict(trial_sha256="wrong"),
            dict(provenance_sha256="changed"),
            dict(independent_path=False),
            dict(calibration_included=False),
            dict(same_boot=1),
        ):
            with self.assertRaises(ValueError):
                ref.compare([t], seal, dict(source, **change), provenance)

    def test_classification_is_separate_from_prediction(self):
        t = deepcopy(self.trace)
        original = report.score(t)[49]
        self.assertFalse(original["changed"])
        k = t.posts[200]
        for index in (k - 1, k):
            t.events[index] = replace(t.events[index], nominal=1_000_010)
        t.arm.native.rows[200] = replace(t.arm.native.rows[200], nominal=1_000_010)
        updated = report.score(t)[49]
        self.assertTrue(updated["changed"])
        # The pre-read guard *is* available and affects the final two microseconds.
        self.assertEqual(updated["sparse"], original["sparse"])
        self.assertEqual(updated["selected"]["residual_fs"], -20_000)
        self.assertEqual(
            updated["selected"]["residual_fs"],
            original["selected"]["residual_fs"] - 20_000,
        )

    def test_switch_and_stable_consistency(self):
        cases = pairs(self.trace)
        self.assertEqual(len(cases), 240)
        self.assertEqual(sum(v["bucket"] == "transition" for v in cases), 40)
        self.assertTrue(all(v["gap_fs"] == 0 for v in cases))

    def test_touching_intervals_and_one_ns_gap(self):
        # At zero slew, each group spans +/-200 ns, so a 400 ns shift
        # still leaves one feasible shared endpoint.
        for offset in (400, 401, -401):
            t = deepcopy(self.trace)
            row = t.arm.native.rows[200]
            t.arm.native.rows[200] = replace(
                row, reads=tuple((x, y, w + offset) for x, y, w in row.reads)
            )
            data = pairs(t)
            self.assertEqual(data[199]["bucket"], "stable")
            self.assertEqual(data[199]["gap_fs"], (abs(offset) - 400) * SCALE)
            self.assertEqual(data[200]["gap_fs"], data[199]["gap_fs"])
        t = deepcopy(self.trace)
        t.events[1] = replace(t.events[1], nominal=1_000_001)
        self.assertEqual(pairs(t)[0]["bucket"], "guard")

    def test_late_seconds_count_in_exposure(self):
        t = deepcopy(self.trace)
        k = t.posts[1]
        t.deadlines[k] = t.events[k + 1].available - 15_000_000
        self.assertEqual(report.score(t)[0]["reason"], "")
        t.deadlines[k] -= 1
        self.assertEqual(report.score(t)[0], dict(second=0, reason="late_return"))
        self.assertEqual(t.exposure["elapsed_ns"], 60 * NS)


class Decision(unittest.TestCase):
    def test_equality_cutoffs_and_zero_cost(self):
        score = dict(sparse=dict(p95_fs=1000), selected=dict(p95_fs=999))
        cell = dict(
            cost=dict(waits=100, cycles=100, missed=0, elapsed_twice_ns=100),
            exposure=dict(elapsed_ns=10000, unsupported_ns=200, breaches=0),
            covered=True,
            lower_p95_runs=2,
            scores=dict(overall=score, transition=score),
        )
        groups = {
            k: {p: deepcopy(cell) for p in trial.POLICIES} for k in ("idle", "loaded")
        }
        for group in groups.values():
            test = group["budget"]
            test["cost"].update(cycles=60, waits=60)
            test["exposure"]["unsupported_ns"] = 100
        self.assertTrue(report.decide(groups)["follow_up"])
        for change in (
            lambda g: g["budget"]["cost"].update(cycles=61),
            lambda g: g["budget"]["cost"].update(waits=61),
            lambda g: g["budget"]["cost"].update(missed=1),
            lambda g: g["adaptive"]["exposure"].update(unsupported_ns=199),
            lambda g: g["budget"]["exposure"].update(unsupported_ns=101),
            lambda g: g["budget"]["exposure"].update(breaches=1),
            lambda g: g["budget"].update(lower_p95_runs=1),
            lambda g: g["ms5"].update(covered=False),
            lambda g: g["budget"]["scores"]["transition"]["selected"].update(
                p95_fs=1000
            ),
            lambda g: g["ms5"]["cost"].update(waits=0),
        ):
            test_groups = deepcopy(groups)
            change(test_groups["loaded"])
            verdict = report.decide(test_groups)
            self.assertFalse(verdict["follow_up"])
            self.assertEqual(verdict, audit._decision(test_groups))


if __name__ == "__main__":
    unittest.main()
