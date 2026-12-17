"""Complete offline B7 evidence with known switches, stable spans and disjoint witnesses."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, replace
import json
from pathlib import Path
import tempfile
import unittest

from clock_observer import order_report as report
from clock_observer.capture import capture, encode, sha
from clock_observer.model import NS, SCALE
from clock_observer.read_order import score, decide
from clock_observer.order_evidence import load_run, load_trial
from clock_observer.power import epochs
from tests.test_power_watch import power
from clock_observer.polling import Schedule
from tests.test_transitions_series import synthetic, Source
from verification import order_trial as trial, power_watch
from verification.transition_trial import Query


def arm(folder: Path, spec: dict) -> bytes:
    folder.mkdir()
    first = (10 + (spec["index"] - 1) * 131) * NS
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
        _, rate = clock(q)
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
        target = i % 5 == 4
        spaced = target and spec["targets"][i // 5][0] == 1
        reads = []
        for j in range(8):
            mid = q + j * (1100000 if spaced else 2000)
            half = 900 if j == 0 and target else (200 if spaced else 100)
            bias = 0 if target else (80 if j == 0 else -80)
            reads.append((mid - half, mid + half, clock(mid)[0] + bias))
        native.rows[i] = replace(
            base,
            nominal=rate,
            reads=tuple(reads),
            cpu_permille=100 + i % 100,
            begin=mid + 1100,
            available=mid + 1600,
        )
        previous = mid + 1600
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
            index=spec["index"],
            label=spec["label"],
            mode=spec["mode"],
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
    plan = trial.design("a" * 32)
    header = encode(plan)
    (root / "trial.json").write_bytes(header)
    receipts = []
    for item in plan["runs"]:
        path = root / f"run-{item['index']:02}"
        raw = arm(path, item)
        (path / "receipt.json").write_bytes(raw)
        receipts.append(sha(raw))
    p = root / "power"
    p.mkdir()
    meta = encode(power_watch.plan(trial.MAX_WATCH, Source.hz, sha(header)))
    (p / "plan.json").write_bytes(meta)
    data = b"".join(encode(asdict(power(k))) for k in range(3201))
    (p / "status.jsonl").write_bytes(data)
    done = encode(
        dict(
            schema=power_watch.VERSION,
            plan_sha256=sha(meta),
            status_sha256=sha(data),
            start_ns=NS,
            end_ns=801 * NS + 500,
            count=3201,
            reason="stop",
        )
    )
    (p / "complete.json").write_bytes(done)
    (root / "complete.json").write_bytes(
        encode(
            dict(
                schema=trial.VERSION,
                trial_sha256=sha(header),
                receipts=receipts,
                power_sha256=sha(done),
            )
        )
    )


class TestSeries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        bundle(cls.root)
        cls.series = load_trial(cls.root)
        cls.first = cls.series.runs[0]
        cls.path = cls.root / "run-02"
        cls.item = trial.design("a" * 32)["runs"][1]

    def test_selected_witness_is_disjoint(self):
        k = 70
        start = score(self.series, self.first)
        self.assertEqual(start[k]["error_fs"], dict(single=-80 * SCALE, intersection=0))
        run = deepcopy(self.first)
        j = 5 * k + 4
        pos = run.targets[k][1] - 1
        reads = list(run.raw[j].reads)
        x, y, w = reads[pos]
        reads[pos] = (x, y, w + 1000)
        run.raw[j] = replace(run.raw[j], reads=tuple(reads))
        end = score(self.series, run)
        self.assertEqual(start[:k] + start[k + 1 :], end[:k] + end[k + 1 :])
        self.assertEqual(end[k]["error_fs"]["intersection"], 1000 * SCALE)

    def test_natural_power_boundary_and_recovery(self):
        s = deepcopy(self.series)
        s.power[38] = replace(
            s.power[38], line=0, online=0, discharging=1, rate=2**32 - 500
        )
        s.epochs[:] = epochs(s.power)
        data = score(s, s.runs[0])
        self.assertEqual(data[0]["reason"], "power_boundary")
        self.assertEqual(data[1]["reason"], "")
        self.assertIn("latency", data[0])

    def test_gap_and_invalid_guards_have_distinct_reasons(self):
        for reason in (
            "invalid_query",
            "guard_disagreement",
            "late_return",
            "discontinuity",
        ):
            run = deepcopy(self.first)
            t = run.trace
            idx = t.posts[2] - 1
            guard = t.events[idx]
            if reason == "invalid_query":
                t.events[idx] = replace(guard, adjusted=0)
            elif reason == "guard_disagreement":
                t.events[idx] = replace(guard, nominal=guard.nominal + 1)
            elif reason == "late_return":
                t.deadlines[idx] = t.events[idx + 1].available - 15_000_001
            else:
                t.arm.native.points[2] = replace(
                    t.arm.native.points[2], state="invalid"
                )
            self.assertEqual(score(self.series, run)[0]["reason"], reason)

    def test_reordered_plan_status_tamper_and_worker(self):
        for path in (
            "trial.json",
            "complete.json",
            "power/complete.json",
            "power/status.jsonl",
        ):
            p = self.root / path
            old = p.read_bytes()
            try:
                p.write_bytes(old + b" ")
                with self.assertRaises(ValueError):
                    load_trial(self.root)
            finally:
                p.write_bytes(old)
        raw = (self.path / "receipt.json").read_bytes()
        with self.assertRaises(ValueError):
            load_run(self.path, self.item, encode(dict(json.loads(raw), worker=None)))

    def test_monitor_cannot_be_transplanted_even_with_new_digests(self):
        from verification import power_watch

        paths = [
            self.root / name
            for name in ("power/plan.json", "power/complete.json", "complete.json")
        ]
        saved = [p.read_bytes() for p in paths]
        try:
            paths[0].write_bytes(
                encode(power_watch.plan(trial.MAX_WATCH, Source.hz, "f" * 64))
            )
            paths[1].write_bytes(
                encode(
                    dict(json.loads(saved[1]), plan_sha256=sha(paths[0].read_bytes()))
                )
            )
            paths[2].write_bytes(
                encode(
                    dict(json.loads(saved[2]), power_sha256=sha(paths[1].read_bytes()))
                )
            )
            with self.assertRaisesRegex(ValueError, "passive evidence"):
                load_trial(self.root)
        finally:
            for p, data in zip(paths, saved):
                p.write_bytes(data)

    def test_resigned_wrong_plan_and_wait(self):
        header = self.root / "trial.json"
        old = header.read_bytes()
        plan = json.loads(old)
        plan["runs"][0]["targets"].reverse()
        try:
            header.write_bytes(encode(plan))
            with self.assertRaisesRegex(ValueError, "changed order"):
                load_trial(self.root)
        finally:
            header.write_bytes(old)
        p = self.path / "timing.json"
        raw = p.read_bytes()
        item = json.loads(raw)
        item["waits"][0][1] -= 1
        try:
            p.write_bytes(encode(item))
            receipt = json.loads((self.path / "receipt.json").read_bytes())
            with self.assertRaises(ValueError):
                load_run(
                    self.path,
                    self.item,
                    encode(dict(receipt, timing_sha256=sha(p.read_bytes()))),
                )
        finally:
            p.write_bytes(raw)

    def test_reference_requires_matching_prediction_and_mapping(self):
        from verification.order_reference import compare, strict_transfer
        from fractions import Fraction as F

        self.assertEqual(strict_transfer(F(100), F(120), 100, 100), 9)
        self.assertIsNone(strict_transfer(F(100), F(120), 108, 110))
        self.assertEqual(strict_transfer(F(121), F(100), 111, 115), 0)
        self.assertIsNone(strict_transfer(F(100), F(100), 200, 205))
        a = self.first
        k = 70
        x, y, w = a.raw[5 * k + 4].reads[a.targets[k][1] - 1]
        key = a.trace.arm.native.plan["id"]
        tag = self.series.seal
        cal = b"synthetic reference plus/minus 5 ns"
        mapping = b"synthetic transfer plus/minus 15 ns"
        meta = dict(
            schema="wht/order-provenance-v1",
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
            recording=key,
            prediction=k,
            target_twice_ns=x + y,
            lo_utc_ns=w - 5,
            hi_utc_ns=w + 5,
            transfer_ns=15,
        )
        source = dict(
            schema="wht/order-reference-v1",
            kind="synthetic",
            trial_sha256=tag,
            provenance_sha256=sha(encode(meta)),
            qpc_hz=Source.hz,
            samples=[sample],
        )
        result = compare(self.series, source, encode(meta), cal, mapping)
        row = result["samples"][0]
        self.assertFalse(result["reference_validated"])
        self.assertIsNone(result["utc_accuracy_ns"])
        self.assertEqual(row["max_transfer_ns"], 34)
        self.assertEqual(row["resolved"], "win")
        self.assertEqual(row["intersection"], [-20 * SCALE, 20 * SCALE])
        self.assertEqual(row["single"], [60 * SCALE, 100 * SCALE])
        tied = dict(source, samples=[dict(sample, transfer_ns=35)])
        self.assertEqual(
            compare(self.series, tied, encode(meta), cal, mapping)["samples"][0][
                "resolved"
            ],
            "unresolved",
        )
        for change in (
            dict(kind="external"),
            dict(qpc_hz=True),
            dict(trial_sha256="other"),
            dict(samples=[sample, sample]),
            *(
                dict(samples=[dict(sample, **v)])
                for v in (
                    dict(recording="other"),
                    dict(prediction=True),
                    dict(target_twice_ns=x + y + 1),
                    dict(transfer_ns=-1),
                    dict(transfer_ns=1.5),
                    dict(hi_utc_ns=w - 10),
                )
            ),
        ):
            with self.assertRaises(ValueError):
                compare(self.series, dict(source, **change), encode(meta), cal, mapping)
        for change in (
            dict(same_boot=1),
            dict(independent_path=False),
            dict(calibration_included=False),
            dict(transfer_convention="included"),
            dict(mapping_sha256="bad"),
        ):
            raw = encode(dict(meta, **change))
            with self.assertRaises(ValueError):
                compare(
                    self.series,
                    dict(source, provenance_sha256=sha(raw)),
                    raw,
                    cal,
                    mapping,
                )

    def test_complete_and_strict_thresholds(self):
        from verification.verify_order import verify

        result = report.replay(self.root)
        checked = verify(self.root, result)
        self.assertEqual(checked["signed_errors"], 1152)
        changed = deepcopy(result)
        changed["runs"][0]["items"][0]["error_fs"]["intersection"] += 1
        with self.assertRaisesRegex(AssertionError, "recording 1"):
            verify(self.root, changed)
        changed = deepcopy(result)
        changed["runs"][0]["items"][0]["k"] = False
        with self.assertRaises(AssertionError):
            verify(self.root, changed)
        self.assertTrue(result["decision"]["sufficient"])
        self.assertTrue(result["decision"]["first_penalty"])
        self.assertTrue(result["decision"]["spacing_penalty"])
        self.assertEqual(result["resolution"]["count"], 576)
        self.assertIsNone(result["utc_accuracy_ns"])
        self.assertFalse(result["default_changed"])
        self.assertFalse(result["campaign_pass"])
        groups = result["groups"]
        for row in groups.values():
            row["minimum_eligible"] = 90
            for mode in ("burst", "spaced"):
                c = row[mode]
                c["by_position"][0]["eligible"] = 14
                c["predictions"]["single"].update(p95_fs=100, median_fs=30)
                c["predictions"]["intersection"].update(p95_fs=95, median_fs=30)
                c["lower_runs"] = 2
            row["burst"]["latency"].update(first_wider=108, later_median_ns=200)
            row["spaced"]["latency"]["later_median_ns"] = 300
        self.assertTrue(decide(groups)["placement_follow_up"])
        self.assertTrue(decide(groups)["first_penalty"])
        self.assertTrue(decide(groups)["spacing_penalty"])
        groups["idle"]["burst"]["latency"]["first_wider"] = 107
        groups["loaded"]["spaced"]["latency"]["later_median_ns"] = 299
        groups["idle"]["spaced"]["predictions"]["intersection"]["p95_fs"] = 96
        self.assertFalse(decide(groups)["placement_follow_up"])
        self.assertFalse(decide(groups)["first_penalty"])
        self.assertFalse(decide(groups)["spacing_penalty"])
        groups["loaded"]["burst"]["by_position"][0]["eligible"] = 13
        self.assertFalse(decide(groups)["sufficient"])
