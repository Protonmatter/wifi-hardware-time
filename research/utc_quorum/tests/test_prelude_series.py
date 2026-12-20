"""Complete offline B8 evidence with known switches, stable spans and disjoint witnesses."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, replace
import json
from pathlib import Path
import tempfile
import unittest

from clock_observer import prelude_report as report
from clock_observer.capture import capture, encode, sha
from clock_observer.model import NS, SCALE
from clock_observer.prelude import score, decide
from clock_observer.prelude_evidence import load_run, load_trial
from clock_observer.power import epochs
from tests.test_power_watch import power
from clock_observer.polling import Schedule
from tests.test_transitions_series import synthetic, Source
from verification import prelude_trial as trial, passive_clock, burst
from verification.transition_trial import Query


def arm(folder: Path, spec: dict) -> bytes:
    folder.mkdir()
    first = (10 + (spec["index"] - 1) * 131) * NS
    native = synthetic(120, first).record
    policy = Schedule("adaptive")
    batches = []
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
        start = q
        count = 0
        if target:
            path, key = spec["targets"][i // 5]
            count, delay, counter = burst.resolve(key)
            pre = []
            for _ in range(count):
                pre.append(
                    [
                        start - 500,
                        start + 500,
                        start if counter else clock(start)[0] // 100 * 100,
                    ]
                )
                start += 2000
            start += delay * 1_000_000
        reads = []
        for j in range(8):
            mid = start + j * 2000
            half = (900 if not count else 200) if j == 0 and target else 100
            bias = 0 if target else (80 if j == 0 else -80)
            reads.append((mid - half, mid + half, clock(mid)[0] + bias))
        if target:
            batches.append(
                dict(
                    slot=i,
                    path=path,
                    variant=key,
                    begin=q - 1200,
                    end=mid - 500,
                    preliminary=pre,
                )
            )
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
    raw = encode(dict(queries=queries, waits=waits, bursts=batches))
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


def passive_bundle(p: Path) -> bytes:
    p.mkdir()
    meta = encode(passive_clock.plan(1200, Source.hz, "b" * 32, NS - 100000, True))
    (p / "plan.json").write_bytes(meta)
    base = synthetic(1).record
    obs = base.rows[0]
    rows = []
    statuses = []
    for k in range(4801):
        t = k * NS // 4
        r = power(k, NS + 5000)
        if 3520 <= k < 3530:
            r = replace(r, line=0, online=0, discharging=1)
        statuses.append(r)
        rows.append(
            replace(
                obs,
                slot=k,
                reads=tuple((a + t, b + t, w + t) for a, b, w in obs.reads),
                begin=obs.begin + t,
                available=obs.available + t,
                unbiased=obs.unbiased + t,
                power="ac" if r.line else "battery",
            )
        )

    class Paired(Source):
        def sample(self, i, n):
            result = super().sample(i, n)
            self.t += 2000
            return result

    capture(
        p / "local",
        Paired(replace(base, rows=rows)),
        seconds=1200,
        period_ms=250,
        reads=7,
        label="ambient",
    )
    data = b"".join(encode(asdict(q)) for q in statuses)
    (p / "status.jsonl").write_bytes(data)
    return meta


def bundle(root: Path) -> None:
    p = root / "watch"
    passive = passive_bundle(p)
    binary = b"offline fixture only, never an executable"
    (root / "native").mkdir()
    (root / "native/burst.dll").write_bytes(binary)
    build = dict(
        source_sha256=sha(burst.source()),
        architecture="win-arm64",
        compiler_version=1,
        compiler_sha256=sha(b"synthetic"),
        binary_sha256=sha(binary),
    )
    plan = trial.design("a" * 32, sha(passive), build)
    header = encode(plan)
    (root / "trial.json").write_bytes(header)
    link = dict(
        trial_sha256=sha(header),
        watch_sha256=sha(passive),
        begin=2 * NS,
        end=2 * NS + 100,
    )
    (p / "ack.json").write_bytes(encode(link))
    (p / "complete.json").write_bytes(
        encode(
            dict(
                schema=passive_clock.VERSION,
                plan_sha256=sha(passive),
                status_sha256=sha((p / "status.jsonl").read_bytes()),
                link=link,
                clock_sha256=sha((p / "local/complete.json").read_bytes()),
            )
        )
    )
    receipts = []
    for item in plan["runs"]:
        folder = root / f"run-{item['index']:02}"
        raw = arm(folder, item)
        (folder / "receipt.json").write_bytes(raw)
        receipts.append(sha(raw))
    (root / "complete.json").write_bytes(
        encode(
            dict(
                schema=trial.VERSION,
                trial_sha256=sha(header),
                ack_sha256=sha(encode(link)),
                receipts=receipts,
            )
        )
    )


class Trial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        bundle(cls.root)
        cls.series = load_trial(cls.root, cls.root / "watch")
        cls.first = cls.series.runs[0]
        cls.path = cls.root / "run-02"
        cls.item = json.loads((cls.root / "trial.json").read_bytes())["runs"][1]

    def test_disjoint_witness_and_preliminary_numbers(self):
        k = 72
        initial, gaps = score(self.series, self.first)
        self.assertEqual(initial[k]["error_fs"], -80 * SCALE)
        self.assertEqual(gaps[k], 80)
        modified = deepcopy(self.first)
        for data in modified.batches.values():
            if data["variant"] == "one":
                data["preliminary"][0][2] += 1000
        self.assertEqual(score(self.series, modified), (initial, gaps))
        i = 5 * k + 4
        a, b, w = modified.raw[i].reads[0]
        modified.raw[i] = replace(
            modified.raw[i], reads=((a, b, w + 1000), *modified.raw[i].reads[1:])
        )
        after, _ = score(self.series, modified)
        self.assertEqual(after[k]["error_fs"], 920 * SCALE)
        self.assertEqual(after[:k] + after[k + 1 :], initial[:k] + initial[k + 1 :])

    def test_late_guard_and_reversal_never_leave_scores(self):
        for code in (
            "invalid_query",
            "guard_disagreement",
            "late_return",
            "discontinuity",
            "witness_stall",
        ):
            r = deepcopy(self.first)
            t = r.trace
            pos = t.posts[2] - 1
            if code == "invalid_query":
                t.events[pos] = replace(t.events[pos], adjusted=0)
            elif code == "guard_disagreement":
                t.events[pos] = replace(
                    t.events[pos], nominal=t.events[pos].nominal + 1
                )
            elif code == "discontinuity":
                t.arm.native.points[2] = replace(
                    t.arm.native.points[2], state="invalid"
                )
            elif code == "witness_stall":
                x, y, w = r.raw[4].reads[0]
                r.raw[4] = replace(
                    r.raw[4], reads=((x, x + 250001, w), *r.raw[4].reads[1:])
                )
            else:
                t.deadlines[pos] = t.events[pos + 1].available - 15_000_000
                self.assertFalse(score(self.series, r)[0][0]["reason"])
                t.deadlines[pos] -= 1
            result = score(self.series, r)[0][0]
            self.assertEqual(result["reason"], code)
            self.assertNotIn("error_fs", result)
            self.assertIn("timing", result)

    def test_power_change_excludes_one_prediction(self):
        s = deepcopy(self.series)
        s.watch.samples[38] = replace(s.watch.samples[38], line=0, online=0)
        s.watch.labels[:] = epochs(s.watch.samples)
        scores, _ = score(s, self.first)
        self.assertEqual(scores[0]["reason"], "power_boundary")
        self.assertIn("timing", scores[0])
        self.assertEqual(scores[1]["reason"], "")

    def test_resealed_sidecar_cannot_reassign_or_reverse(self):
        p = self.path / "timing.json"
        old = p.read_bytes()
        receipt = json.loads((self.path / "receipt.json").read_bytes())
        try:
            for change in (
                lambda x: x[0].update(variant="bad"),
                lambda x: x[0].update(slot=True),
                lambda x: x[0].update(begin=0),
                lambda x: x[-1].update(end=1),
                lambda x: x.pop(),
                lambda x: x.reverse(),
                lambda x: next(e for e in x if e["variant"] == "qpc")["preliminary"][
                    0
                ].__setitem__(2, 0),
            ):
                data = json.loads(old)
                change(data["bursts"])
                p.write_bytes(encode(data))
                with self.assertRaises(ValueError):
                    load_run(
                        self.path,
                        self.item,
                        encode(dict(receipt, timing_sha256=sha(p.read_bytes()))),
                    )
        finally:
            p.write_bytes(old)

    def test_different_ack_binary_and_worker(self):
        for name in (
            "watch/ack.json",
            "native/burst.dll",
            "watch/status.jsonl",
            "complete.json",
        ):
            p = self.root / name
            data = p.read_bytes()
            try:
                p.write_bytes(data + b" ")
                with self.assertRaises(ValueError):
                    load_trial(self.root, self.root / "watch")
            finally:
                p.write_bytes(data)
        bad = json.loads((self.path / "receipt.json").read_bytes())
        with self.assertRaises(ValueError):
            load_run(self.path, self.item, encode(dict(bad, worker=None)))

    def test_equality_and_positive_control(self):
        from verification.verify_prelude import verify

        result = report.replay(self.root, self.root / "watch")
        audit = verify(self.root, self.root / "watch", result)
        self.assertEqual(audit["eligible"], 576)
        self.assertEqual(audit["passive_samples"], 4801)
        changed = deepcopy(result)
        changed["runs"][0]["items"][0]["error_fs"] += 1
        with self.assertRaisesRegex(AssertionError, "run 1"):
            verify(self.root, self.root / "watch", changed)
        self.assertTrue(result["decision"]["sufficient"])
        self.assertTrue(result["decision"]["first_conditioned"])
        self.assertFalse(result["decision"]["wall_specific"])
        self.assertEqual(result["power"]["paired"], 2)
        self.assertIsNone(result["system_budget"]["bound_ns"])
        self.assertFalse(result["campaign_pass"])
        self.assertIsNone(result["utc_accuracy_ns"])
        g = result["groups"]
        for row in g.values():
            row["minimum_eligible"] = 90
            for data in row["paths"].values():
                for name, width in (("none", 120), ("one", 90), ("qpc", 100)):
                    cell = data["cells"][name]
                    cell["eligible"] = 14
                    cell["first_ns"]["median"] = width
                    cell["best_ns"]["median"] = 10
                    cell["dispatch_ns"]["median"] = 110 if name == "one" else 100
                    cell["error_fs"]["p95"] = 99 if name == "one" else 100
                for key, n in (("one_vs_none", 13), ("one_vs_qpc", 12)):
                    data["contrasts"][key]["first_ns"]["wins"] = n
        self.assertTrue(decide(g)["candidate"])
        self.assertTrue(decide(g)["wall_specific"])
        x = g["loaded"]["paths"]["native"]
        x["cells"]["one"]["dispatch_ns"]["median"] = 111
        self.assertFalse(decide(g)["candidate"])
        x["contrasts"]["one_vs_qpc"]["first_ns"]["wins"] = 11
        self.assertFalse(decide(g)["wall_specific"])
        x["cells"]["one"]["eligible"] = 13
        self.assertFalse(decide(g)["sufficient"])
