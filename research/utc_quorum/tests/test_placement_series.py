"""Complete offline B6 evidence with known switches, stable spans and disjoint witnesses."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, replace
import json
from pathlib import Path
import tempfile
import unittest

from clock_observer import placement_report as report
from clock_observer.capture import capture, encode, sha
from clock_observer.model import NS, SCALE
from clock_observer.placement import score, constraints, decide
from clock_observer.placement_evidence import load_run
from clock_observer.polling import Schedule
from tests.test_transitions_series import synthetic, Source
from verification import placement_trial as trial
from verification.transition_trial import Query


def arm(folder: Path, spec: dict) -> bytes:
    folder.mkdir()
    first = spec["index"] * 200 * NS
    native = synthetic(120, first).record
    policy = Schedule("adaptive")
    queries = []
    waits = []
    previous = 0

    def clock(at: int) -> tuple[int, int]:
        active = min(80 * NS, max(0, at - first - 375_000_000))
        n, phase = divmod(active, 2 * NS)
        movement = (n * NS + min(phase, NS)) // 50_000
        rate = 10**6 + 20 * int(0 < active < 80 * NS and phase < NS)
        return 1_800_000_000 * NS + at + movement, rate

    for i, base in enumerate(native.rows):
        q = first + i * NS // 4
        wall = q - 10_000
        w, rate = clock(q)
        if i:
            while True:
                due = policy.target(wall)
                waits.append([previous + 1, due, due, wall])
                if due == wall:
                    break
                ev = Query(due + 100, due + 200, 10**6, clock(due + 200)[1], False, 0)
                queries.append(asdict(ev))
                previous = ev.available
                policy.observe(previous, ev.nominal, ev.adjusted)
        guard = Query(q - 2100, q - 2000, 10**6, rate, False, 0, i)
        queries.append(asdict(guard))
        policy.observe(guard.available, rate, 10**6)
        bias = 80 if i // 4 % 2 == 0 else -80
        reads = tuple(
            (x, y, w + 500 * j + (bias if j == 0 else -bias))
            for j, (x, y, _) in enumerate(base.reads)
        )
        # This narrow eighth reading would win the ordinary v1 selection.
        native.rows[i] = replace(
            base, nominal=rate, reads=(*reads, (q + 3280, q + 3320, w + 3300))
        )
        previous = base.available
        policy.observe(previous, rate, 10**6)

    capture(
        folder / "local",
        Source(native),
        seconds=120,
        period_ms=250,
        reads=8,
        label=spec["label"],
    )
    raw = encode(dict(queries=queries, waits=waits))
    (folder / "timing.json").write_bytes(raw)
    end = previous + 500
    begin = first - 6 * NS
    worker = (
        None
        if spec["label"] == "idle"
        else dict(
            start_ns=begin - 100,
            end_ns=end + 1000,
            cpu_ns=120 * NS,
            batches=100,
            reason="finished",
        )
    )
    return encode(
        dict(
            **spec,
            begin_ns=begin,
            worker=worker,
            start=[first - 20000, 1, 1, first - 19500],
            stop=[end, 11, 42, end + 100],
            saved=[end + 200, 14, 50, end + 300],
            timing_sha256=sha(raw),
            native_sha256=sha((folder / "local/complete.json").read_bytes()),
        )
    )


def bundle(root: Path) -> None:
    plan = trial.design()
    header = encode(plan)
    (root / "trial.json").write_bytes(header)
    receipts = []
    for item in plan["runs"]:
        path = root / f"run-{item['index']:02}"
        raw = arm(path, item)
        (path / "receipt.json").write_bytes(raw)
        receipts.append(sha(raw))
    (root / "complete.json").write_bytes(
        encode(dict(schema=trial.VERSION, trial_sha256=sha(header), receipts=receipts))
    )


class Series(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        bundle(cls.root)
        cls.path = cls.root / "run-02"
        cls.item = trial.design()["runs"][1]
        cls.data = (cls.path / "receipt.json").read_bytes()
        cls.study = load_run(cls.path, cls.item, cls.data)

    def test_held_out_outlier_moves_only_the_witness(self):
        s = deepcopy(self.study)
        before = score(s)
        self.assertEqual(
            before[100]["error_fs"],
            dict(
                SS=-160 * SCALE,
                IS=-80 * SCALE,
                SI=-80 * SCALE,
                II=0,
                S8=-80 * SCALE,
                I8=0,
            ),
        )
        self.assertEqual(before[100]["resolved"], "unresolved")
        x, y, w = s.witness[404]
        s.witness[404] = (x, y, w - 1000)
        after = score(s)
        self.assertEqual(before[:100] + before[101:], after[:100] + after[101:])
        for lane in ("SS", "IS", "SI", "II"):
            self.assertEqual(
                before[100]["error_fs"][lane], after[100]["error_fs"][lane]
            )
        self.assertEqual(after[100]["error_fs"]["I8"], -1000 * SCALE)
        self.assertEqual(after[100]["resolved"], "win")
        self.assertGreater(
            max(v["minimum_fs"] for v in constraints(s)["segments"]), 100 * SCALE
        )

    def test_archive_does_not_invent_a_witness(self):
        from verification.placement_archive import decompose

        items = decompose(self.study.trace)
        self.assertEqual(len(items), 120)
        self.assertEqual(
            items[100], dict(SS=-160 * SCALE, IS=-80 * SCALE, SI=-80 * SCALE, II=0)
        )
        self.assertEqual(set(items[0]), {"SS", "IS", "SI", "II"})

    def test_late_guard_and_missing_slot_split_the_path(self):
        s = deepcopy(self.study)
        i = s.trace.posts[1]
        s.trace.deadlines[i] = s.trace.events[i + 1].available - 15_000_000
        self.assertFalse(score(s)[0]["reason"])
        s.trace.deadlines[i] -= 1
        self.assertEqual(score(s)[0]["reason"], "late_return")
        self.assertEqual(constraints(s)["rejected_edges"], 1)
        s = deepcopy(self.study)
        # Drop the boundary group from the analysis view.
        s.trace.arm.native.rows.pop(4)
        s.trace.arm.native.points.pop(4)
        s.trace.posts.pop(4)
        s.witness.pop(4)
        self.assertEqual(score(s)[0]["reason"], "missing_slot")

    def test_reference_binding_transfer_and_shared_bias(self):
        from verification.placement_reference import compare

        study = self.study
        record = study.trace.arm.native
        x, y, w = study.witness[404]
        utc = w - 2_000_000
        tag = sha((self.root / "complete.json").read_bytes())
        cal = b"synthetic reference bounded by 50 ns"
        mapping = b"synthetic independent boot transfer, 25 ns"
        meta = dict(
            schema="wht/placement-provenance-v1",
            kind="synthetic",
            trial_sha256=tag,
            same_boot=True,
            independent_path=True,
            calibration_included=True,
            transfer_convention="separate",
            calibration_sha256=sha(cal),
            mapping_sha256=sha(mapping),
        )
        sample = dict(
            recording=record.plan["id"],
            second=100,
            target_twice_ns=x + y,
            lo_utc_ns=utc - 50,
            hi_utc_ns=utc + 50,
            transfer_ns=25,
        )
        source = dict(
            schema="wht/placement-reference-v1",
            kind="synthetic",
            trial_sha256=tag,
            provenance_sha256=sha(encode(meta)),
            qpc_hz=record.plan["qpc_hz"],
            samples=[sample],
        )
        result = compare([study], tag, source, encode(meta), cal, mapping)
        self.assertEqual(result["kind"], "synthetic")
        self.assertIsNone(result["utc_accuracy_ns"])
        self.assertFalse(result["reference_validated"])
        out = result["samples"][0]
        self.assertEqual(out["resolved"], "win")
        self.assertEqual(out["I8"], [1_999_925 * SCALE, 2_000_075 * SCALE])
        self.assertEqual(out["S8"], [2_000_005 * SCALE, 2_000_155 * SCALE])
        # A common target can give a strict win despite overlapping errors.
        both = dict(sample, lo_utc_ns=w + 40, hi_utc_ns=w + 40, transfer_ns=0)
        tied = compare(
            [study], tag, dict(source, samples=[both]), encode(meta), cal, mapping
        )
        self.assertEqual(tied["samples"][0]["resolved"], "unresolved")
        for bad in (
            dict(samples=[]),
            dict(samples=[sample, sample]),
            dict(kind="external"),
            dict(qpc_hz=1),
            dict(provenance_sha256="wrong"),
            dict(trial_sha256="wrong"),
            *(
                dict(samples=[dict(sample, **k)])
                for k in (
                    dict(recording="other"),
                    dict(second=True),
                    dict(target_twice_ns=x + y - 1),
                    dict(lo_utc_ns=w),
                    dict(transfer_ns=-1),
                    dict(transfer_ns=True),
                )
            ),
        ):
            with self.assertRaises(ValueError):
                compare([study], tag, dict(source, **bad), encode(meta), cal, mapping)
        for bad in (
            dict(same_boot=1),
            dict(independent_path=False),
            dict(calibration_included=False),
            dict(transfer_convention="included"),
            dict(calibration_sha256="wrong"),
            dict(mapping_sha256="wrong"),
        ):
            file = encode(dict(meta, **bad))
            with self.assertRaises(ValueError):
                compare(
                    [study],
                    tag,
                    dict(source, provenance_sha256=sha(file)),
                    file,
                    cal,
                    mapping,
                )
        with self.assertRaises(ValueError):
            compare([study], tag, source, encode(meta), cal, b"changed")

    def test_whole_series_and_independent_tamper_checks(self):
        from verification.verify_placement import verify, audit_run

        result = report.replay(self.root)
        audit = verify(self.root, result)
        self.assertEqual(audit["eligible"], 720)
        self.assertEqual(audit["errors_checked"], 4320)
        self.assertEqual(
            result["groups"]["loaded"]["scores"]["stable"]["eligible"], 120
        )
        self.assertTrue(result["decision"]["sufficient"])
        self.assertFalse(result["default_changed"])
        self.assertIsNone(result["utc_accuracy_ns"])
        for change in (
            lambda r: r["seconds"][0]["error_fs"].update(I8=1),
            lambda r: r["seconds"][0].update(changed=False),
            lambda r: r["consistency"]["segments"][0].update(minimum_fs=7),
            lambda r: r["scores"]["overall"]["effects"].update(start_twice_fs=-1),
        ):
            modified = deepcopy(result["runs"][1])
            change(modified)
            with self.assertRaises(AssertionError):
                audit_run(self.path, json.loads(self.data), modified)

    def test_receipt_and_resealed_corruption(self):
        for change in (
            lambda d: d.update(worker=None),
            lambda d: d["worker"].update(reason="deadline"),
            lambda d: d["worker"].update(start_ns=d["start"][0]),
            lambda d: d["stop"].__setitem__(1, 0),
            lambda d: d.update(index=True),
        ):
            r = json.loads(self.data)
            change(r)
            with self.assertRaises(ValueError):
                load_run(self.path, self.item, encode(r))
        path = self.path / "timing.json"
        old = path.read_bytes()
        try:
            for change in (
                lambda d: d["waits"][0].__setitem__(1, d["waits"][0][1] - 1),
                lambda d: d["queries"][0].update(guard=None),
                lambda d: d["queries"][2].update(error=True),
                lambda d: d["queries"][2].update(available=0),
            ):
                data = json.loads(old)
                change(data)
                raw = encode(data)
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    load_run(
                        self.path,
                        self.item,
                        encode(dict(json.loads(self.data), timing_sha256=sha(raw))),
                    )
        finally:
            path.write_bytes(old)

    def test_changed_plan_and_missing_seal(self):
        for file in ("trial.json", "complete.json", "run-06/receipt.json"):
            p = self.root / file
            old = p.read_bytes()
            try:
                p.write_bytes(old + b" ")
                with self.assertRaises(ValueError):
                    report.replay(self.root)
            finally:
                p.write_bytes(old)

    def test_invalid_rate_bad_guard_and_wide_witness_remain_distinct(self):
        for reason in (
            "invalid_query",
            "guard_disagreement",
            "witness_stall",
            "discontinuity",
        ):
            s = deepcopy(self.study)
            index = s.trace.posts[1] - 1
            guard = s.trace.events[index]
            if reason == "invalid_query":
                s.trace.events[index] = replace(guard, adjusted=0)
            elif reason == "guard_disagreement":
                s.trace.events[index] = replace(guard, nominal=guard.nominal + 1)
            elif reason == "witness_stall":
                a, b, w = s.witness[4]
                s.witness[4] = (a, a + 250001, w)
            else:
                s.trace.arm.native.points[1] = replace(
                    s.trace.arm.native.points[1], state="invalid"
                )
            self.assertEqual(score(s)[0], dict(second=0, reason=reason))

    def test_rate_breach_splits_consistency_without_hiding_forecast(self):
        t = deepcopy(self.study)
        index = t.trace.posts[0] + 1
        orig = t.trace.events[index]
        for amount, expected in ((100, 0), (101, 1)):
            t.trace.events[index] = replace(orig, nominal=orig.adjusted + amount)
            self.assertFalse(score(t)[0]["reason"])
            self.assertEqual(constraints(t)["rejected_edges"], expected)

    def test_verifier_distinguishes_boolean_from_numeric_zero(self):
        from verification.verify_placement import audit_run

        run = report.analyze(self.study, self.item)
        run["seconds"][100]["error_fs"]["I8"] = False
        with self.assertRaises(AssertionError):
            audit_run(self.path, json.loads(self.data), run)


class Decisions(unittest.TestCase):
    def test_equality_strict_separation_and_missing_coverage(self):
        overall = dict(
            eligible=342,
            S8=dict(p95_fs=100, median_fs=40, p95_range_fs=[80, 120]),
            I8=dict(p95_fs=95, median_fs=40, p95_range_fs=[70, 80]),
        )
        cell = dict(
            minimum_eligible=114,
            improved_runs=2,
            scores=dict(
                overall=overall, stable=dict(eligible=30), transition=dict(eligible=312)
            ),
        )
        base = dict(idle=cell, loaded=deepcopy(cell))
        self.assertTrue(decide(base)["further_evaluation"])
        self.assertFalse(decide(base)["by_workload"]["idle"]["separated"])
        for change in (
            lambda c: c.update(minimum_eligible=113),
            lambda c: c.update(improved_runs=1),
            lambda c: c["scores"]["overall"]["I8"].update(p95_fs=96),
            lambda c: c["scores"]["overall"]["I8"].update(median_fs=41),
            lambda c: c["scores"]["stable"].update(eligible=29),
        ):
            groups = deepcopy(base)
            change(groups["loaded"])
            self.assertFalse(decide(groups)["further_evaluation"])
