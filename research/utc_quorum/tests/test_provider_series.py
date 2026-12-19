"""Full-duration virtual B10 recordings, including malformed but resealed inputs."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clock_observer.capture import encode, sha
from clock_observer.model import Model, NS, Observation
from clock_observer import provider_report as report
from tests.test_power_watch import power
from verification import (
    compact as c,
    power_watch,
    provider_trial as trial,
    verify_provider as verify,
)


def fixture(folder: Path, count: int = 1600) -> None:
    dll = folder / "native/compact.dll"
    dll.parent.mkdir()
    dll.write_bytes(b"opaque")
    spec = trial.design(
        "c" * 32,
        dict(
            architecture="win-arm64",
            compiler_version=1,
            binary_sha256=sha(b"opaque"),
            source_sha256=sha(c.source()),
            compiler_sha256="a" * 64,
        ),
    )
    header = encode(spec)
    (folder / "trial.json").write_bytes(header)
    receipts = []
    for item in spec["runs"]:
        index = item["index"]
        start = (3 + 201 * (index - 1)) * NS
        end = start + 200 * NS
        p = folder / f"run-{index:02}"
        p.mkdir()
        models = {k: Model() for k in ("reference", "compact")}
        lines = []
        for j in range(count):
            path = trial.path_at(item["first"], j)
            slot = j // 2
            e = start + j * NS // 8
            w = 1_800_000_000 * NS + e
            values = tuple((e + 100 * i, e + 100 * i, w + 100 * i) for i in range(1, 8))
            row = Observation(
                slot, values, e + 800, e + 900, 10**7, 10**7, False, "ac", e, 0, 0
            )
            d = asdict(row)
            d.pop("reads")
            ready = e + (2200 if path == "reference" else 1400)
            lines.append(
                encode(
                    dict(
                        **d,
                        entry=e,
                        forecast_ready=e + 100,
                        forecast_fs=w * 10**6 if slot else None,
                        path=path,
                        raw=c.recover(list(values)),
                        choice=c.choose(list(values)),
                        point=asdict(models[path].push(row)),
                        ready=ready,
                        audit=ready + 100,
                    )
                )
            )
        data = b"".join(lines)
        (p / "frames.jsonl").write_bytes(data)
        worker = (
            None
            if item["label"] == "idle"
            else dict(
                reason="finished",
                start_ns=start - 500,
                end_ns=end + 500,
                batches=3,
                cpu_ns=NS,
            )
        )
        receipt = encode(
            dict(
                **item,
                start=start,
                end=end,
                worker=worker,
                frames_sha256=sha(data),
                count=len(lines),
            )
        )
        (p / "receipt.json").write_bytes(receipt)
        receipts.append(sha(receipt))
    watch = folder / "power"
    watch.mkdir()
    plan = encode(power_watch.plan(900, c.HZ, sha(header)))
    (watch / "plan.json").write_bytes(plan)
    rows = b"".join(encode(asdict(power(k))) for k in range(3241))
    (watch / "status.jsonl").write_bytes(rows)
    status = encode(
        dict(
            schema=power_watch.VERSION,
            plan_sha256=sha(plan),
            status_sha256=sha(rows),
            start_ns=NS,
            end_ns=811 * NS + 500,
            count=3241,
            reason="stop",
        )
    )
    (watch / "complete.json").write_bytes(status)
    (folder / "complete.json").write_bytes(
        encode(
            dict(
                schema=trial.VERSION,
                trial_sha256=sha(header),
                receipts=receipts,
                power_sha256=sha(status),
            )
        )
    )


class Full(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        fixture(cls.root)
        cls.trial = report.load(cls.root)

    def test_positive_control_and_tampered_metrics(self):
        s = report.report(self.trial)
        self.assertTrue(s["candidate"])
        self.assertEqual(verify.audit(self.trial, s)["pairs"], 3196)
        s["periods"][2]["compact"]["padded_misses"] += 1
        with self.assertRaises(ValueError):
            verify.audit(self.trial, s)

    def test_localization_is_separate_and_verified(self):
        s = report.report(self.trial)
        timing = s["exploratory"]["periods"][0]["reference"]["seven_reads_ns"]
        self.assertEqual(timing["median2"], 1200)
        timing["p95"] += 1
        with self.assertRaises(ValueError):
            verify.audit(self.trial, s)
        self.assertTrue(s["candidate"])

    def test_eligibility_and_timing(self):
        p = self.trial.periods[0]
        for key in (
            "ready",
            "begin",
            "slot",
            "forecast_ready",
            "forecast_fs",
            "power",
            "raw",
            "choice",
            "point",
        ):
            with self.subTest(key=key):
                changed = dict(p.frames[2])
                changed[key] = False
                with self.assertRaises((TypeError, ValueError)):
                    report.validate(
                        p.item,
                        p.frames[:2] + [changed],
                        self.trial.samples,
                        report.power.epochs(self.trial.samples),
                    )
        damaged = dict(p.item, worker={"reason": "finished"})
        with self.assertRaises(ValueError):
            report.worker(damaged)

    def test_expiry_applies_at_consumer_return(self):
        worker = self.trial.periods[1].item
        with self.assertRaises(ValueError):
            report.worker(dict(worker, worker=dict(worker["worker"], cpu_ns=999 * NS)))
        p = self.trial.periods[0]
        frames = p.frames[:3]
        expires = frames[0]["choice"][2] + NS
        frames[-1] = dict(frames[-1], ready=expires, audit=expires + 100)
        study = report.validate(
            p.item, frames, self.trial.samples, report.power.epochs(self.trial.samples)
        )
        self.assertEqual(study.reasons["compact", 1], "expired")
        self.assertEqual(report.outcomes([study], "compact")["expired_at_return"], 1)

    def test_reject_altered_binary_or_bad_header(self):
        for file in (
            "native/compact.dll",
            "trial.json",
            "power/complete.json",
            "complete.json",
            "run-01/frames.jsonl",
        ):
            path = self.root / file
            original = path.read_bytes()
            try:
                path.write_bytes(original + b" ")
                with self.assertRaises(ValueError):
                    report.load(self.root)
            finally:
                path.write_bytes(original)

    def test_dropped_period_cannot_qualify(self):
        with TemporaryDirectory() as tmp:
            fixture(Path(tmp), 6)
            data = report.load(Path(tmp))
            s = report.report(data)
            self.assertFalse(s["sufficient"])
            self.assertFalse(s["candidate"])
            self.assertEqual(verify.audit(data, s)["pairs"], 8)

    def test_exact_decision_edges_and_one_unit_failures(self):
        from dataclasses import replace

        first = self.trial.periods[0]
        ref = dict(first.values["reference", 1], return_ns=1000, abs_fs=0)

        def example(n=760, wins=456, speed=900, residual=200_000_000, tail=1000):
            values = {}
            for j in range(n):
                values["reference", j] = ref
                values["compact", j] = dict(
                    ref, return_ns=speed if j < wins else tail, abs_fs=residual
                )
            return report.compare([replace(first, values=values)])

        self.assertTrue(example()["passed"])
        for k, kwargs in (
            ("coverage", dict(n=759)),
            ("wins", dict(wins=455)),
            ("median", dict(speed=901)),
            ("residual", dict(residual=200_000_001)),
            ("p95", dict(tail=1001)),
        ):
            with self.subTest(k=k):
                x = example(**kwargs)
                self.assertFalse(x["passed"])
                self.assertFalse(x["checks"][k])

    def test_missing_right_witness_prevents_scoring(self):
        p = self.trial.periods[0]
        samples = [x for x in self.trial.samples if x.begin <= p.frames[2]["entry"]]
        result = report.validate(
            p.item, p.frames[:3], samples, report.power.epochs(samples)
        )
        self.assertEqual(result.reasons["compact", 1], "uncovered_power")
