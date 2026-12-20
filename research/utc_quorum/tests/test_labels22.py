"""B14.22B. Differential all-tick certificates, delivery order and evidence checks."""

from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import random
import shutil
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import labels22 as model
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream
from verification import labels22 as driver, native22 as native, throughput22 as bench


class Reference(unittest.TestCase):
    def test_never_backdate_across_reset(self):
        for prefix in (
            (Event(50, None),),
            (Event(30, None), Event(50, None)),
            (Event(10, Point(1, 3, 8, 5)), Event(50, None)),
        ):
            for x in (38, 50, 51):
                stream = Stream(0, 200, prefix + (Event(70, Point(x, x, 1001, 1)),))
                if x <= 50:
                    with self.assertRaises(ValueError):
                        model.Job(stream, (41,), lag=40, delay=0)
                else:
                    job = model.Job(stream, (41, 51), lag=40, delay=0)
                    self.assertEqual(
                        [r[2] for r in model._delivery(job)], ["unsupported", "ok"]
                    )

    def test_ineligible_future_mutation_and_revocation(self) -> None:
        jobs = driver.boundary_cases()
        before, changed, revoked, limits = [
            list(model._delivery(jobs[key]))
            for key in ("original", "changed", "revoked", "limits")
        ]
        self.assertEqual(before[:2], changed[:2])
        self.assertEqual(changed[2][2], "contradiction")
        self.assertEqual(
            [row[2] for row in revoked], ["ok", "unsupported", "unverified", "ok"]
        )
        self.assertEqual(
            [row[2] for row in limits],
            ["unverified", "ok", "ok", "wide", "wide", "unsupported"],
        )
        self.assertLess(limits[1][3], 0)

    def test_delivery_under_pressure(self) -> None:
        job = driver.boundary_cases()["pressure"]
        schedule = list(model._delivery(job))
        self.assertEqual([row[0] for row in schedule[:6]], [3, 1, 2, 6, 4, 5])
        self.assertEqual([row[2] for row in schedule[-2:]], ["tail", "tail"])
        self.assertEqual(sorted(row[0] for row in schedule), list(range(1, 73)))
        self.assertEqual(model.fifo(job)["peak"], 2)
        self.assertEqual(model.fifo(replace(job, lag=0))["peak"], 1)

    def test_rejected_schedules(self) -> None:
        job = driver.boundary_cases()["limits"]
        for delta in (
            dict(radius=False),
            dict(capacity=0),
            dict(lag=model.TTL + 1),
            dict(delay=-1),
            dict(targets=(5, 4)),
            dict(targets=(True,)),
            dict(targets=(job.stream.end,)),
        ):
            with self.assertRaises(ValueError):
                replace(job, **delta)
        with self.assertRaises(ValueError):
            model.Job(
                Stream(0, 100, tuple(Event(x, Point(x, x, x, 1)) for x in range(1, 18)))
            )
        with self.assertRaises(ValueError):
            replace(job, targets=()).request(True)

    def test_benchmark_fields(self) -> None:
        q = model.fifo(driver.boundary_cases()["limits"])
        good = f"B 100 6 0 1 2 {q['checksum']} 16 256 872\n"
        self.assertEqual(bench.verify(good, q)["accepted_per_second"], 60000000)
        for bad in (
            good + "x",
            good + "\n",
            good.replace("100", "0100"),
            good.replace("100", "0"),
            good.replace("256", "240"),
            good.replace("872", "873"),
            good.replace(" 6 ", " 5 "),
            good.replace(str(q["checksum"]), "0"),
        ):
            with self.assertRaises(ArithmeticError):
                bench.verify(bad, q)

    @unittest.skipUnless(os.name == "nt", "Fixed-drive ledger")
    def test_ledger_without_measurement(self) -> None:
        job = driver.boundary_cases()["limits"]
        q = model.fifo(job)
        raw = f"B 100 6 0 1 2 {q['checksum']} 16 256 872\n"
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(bench, "cases", return_value={"only": job}),
            patch.object(native, "invoke", return_value=raw) as call,
        ):
            root = Path(tmp) / "trial"

            def run(digest: str | None, binding: str = "test") -> dict:
                return bench.ledger(
                    Path(tmp) / "unused",
                    root,
                    digest,
                    dict(id=binding),
                    dict(only=dict(queue=q)),
                    lambda: None,
                )

            result = run(None)
            digest = result["manifest"]
            self.assertEqual(result, run(digest))
            self.assertEqual(call.call_count, 1)
            for invalid in (None, "0" * 64):
                with self.assertRaises(ValueError):
                    run(invalid)
            with self.assertRaises(ValueError):
                run(digest, "other")
            path = root / "0-only.txt"
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                run(digest)
            path.unlink()
            with self.assertRaises(ValueError):
                run(digest)


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class Differential(unittest.TestCase):
    exe: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.exe = cls.enterClassContext(native.build())

    def test_generated(self) -> None:
        result = driver.controls(self.exe)
        self.assertEqual(result["burst"]["queue"]["recovered"], 20001)
        self.assertEqual(result["full"]["queue"]["counts"]["tail"], 100)

    def test_every_tick_with_random_gaps_and_crossed_bounds(self) -> None:
        rng = random.Random(22)
        for lag in (0, 1, 7, 21, 60, 110):
            base = 2**54 + lag
            events = tuple(
                Event(
                    base + i + 3,
                    None
                    if i in (20, 55)
                    else Point(
                        base + i, base + i + 2, 2**64 - 100 + rng.randrange(98), 1
                    ),
                )
                for i in range(0, 90, 5)
            )
            stream = Stream(base, base + 100, events)
            job = model.Job(
                stream, tuple(range(base, base + 100)), lag=lag, delay=4, capacity=103
            )
            result = driver.check_job(self.exe, job)
            self.assertEqual(
                result["queue"]["counts"]["ok"], result["coverage"]["counts"]["ok"]
            )
            self.assertEqual(result["queue"]["counts"]["tail"], min(100, lag))

    def test_witness_and_delivery_mutations(self) -> None:
        job = driver.boundary_cases()["pressure"]
        wire = native.invoke(self.exe, job.request())
        model.audit(job, wire)
        lines = wire.splitlines(keepends=True)
        piece = next(line for line in lines if line.startswith("P ") and " ok " in line)
        index = next(i for i, line in enumerate(lines) if line.startswith("R "))
        seq = lines[index : index + 3]
        bad = [
            wire[:-1],
            wire + "\n",
            wire.replace(piece, "", 1),
            wire.replace("".join(seq), "".join(reversed(seq)), 1),
            wire.replace(seq[0], seq[1], 1),
            wire.replace(" ok ", " wide "),
        ]
        for k in range(1, 12):
            cols = piece.split()
            cols[k] = "wide" if k == 3 else str(int(cols[k]) + 1)
            bad.append(wire.replace(piece, " ".join(cols) + "\n", 1))
        for sample in bad:
            with self.assertRaises(ArithmeticError):
                model.audit(job, sample)

    def test_hidden_nonwinning_kink(self) -> None:
        stream = Stream(
            0, 200, (Event(5, Point(1, 1, 0, 1)), Event(90, Point(60, 80, 7, 2)))
        )
        job = model.Job(stream, lag=60, delay=0)
        wire = native.invoke(self.exe, job.request())
        model.audit(job, wire)
        lines = wire.splitlines(keepends=True)
        idx = next(i for i, line in enumerate(lines) if line.startswith("P 60 "))
        a, b = lines[idx - 1].split(), lines[idx].split()
        self.assertEqual(a[3:8], b[3:8])
        merged = " ".join(a[:2] + [b[2]] + a[3:10] + b[10:]) + "\n"
        with self.assertRaisesRegex(ArithmeticError, "interior kink"):
            model.audit(job, "".join(lines[: idx - 1] + [merged] + lines[idx + 1 :]))
