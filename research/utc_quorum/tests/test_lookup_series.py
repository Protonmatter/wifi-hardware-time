"""Sealed offline B11 series. Use real scheduling and both outcome orders."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
import unittest

from clock_observer.capture import encode, sha
from clock_observer.lookup_report import load, report
from clock_observer.model import Model, NS, Observation
from tests.test_power_watch import power
from verification import (
    compact,
    lookup_trial as t,
    native_lookup,
    power_watch,
    verify_lookup,
)
from verification.verify_consumer import oracle


def period(base: Path, item: dict, count: int) -> bytes:
    base.mkdir()
    start = (5 + 165 * (item["index"] - 1)) * NS
    finish = start + t.STEP * t.SLOTS
    model = Model()
    updates = []
    calls = []
    for i in range(count):
        q = start + i * t.STEP
        wall = 1_800_000_000 * NS + q
        values = tuple((q + k, q + k, wall + k) for k in range(1000, 1700, 100))
        row = Observation(
            i, values, q + 1800, q + 1900, 10**7, 10**7, False, "ac", q, 0, 0
        )
        fields = asdict(row)
        fields.pop("reads")
        fields.update(
            raw=compact.recover(list(values)),
            path="compact",
            entry=q,
            forecast_ready=q + 100,
            forecast_fs=wall * 10**6 if i else None,
            status=[q + 200, q + 400],
            model=[q + 2000, q + 2200],
            ready=q + 2400,
            published=q + 2500,
            audit=q + 2900,
            choice=compact.choose(list(values)),
            point=asdict(model.push(row)),
        )
        updates.append(fields)
        e = q + t.STEP // 2
        now = e
        pair = []
        for method in t.paths(item, i):
            ready = now + (2000 if method == "native" else 5000)
            pair.append(
                dict(
                    path=method,
                    generation=i + 1 if i else None,
                    state="ok" if i else "invalid",
                    wall_fs=(wall + e - q) * 10**6 if i else None,
                    start=now,
                    ready=ready,
                    checked=now + 100 if i else None,
                )
            )
            now = ready
        words = compact.recover([(now + 100, now + 100, wall + now - q + 100)] * 7)
        witness = dict(
            raw=words,
            variant="none",
            path="compact",
            result=oracle(words, now),
            begin=now,
            dispatched=now + 200,
            ready=now + 300,
            audit=now + 400,
        )
        entry = dict(slot=i, event=e, pair=pair, witness=witness)
        if t.VERSION.endswith("v2"):
            entry["outer"] = [
                dict(
                    begin=d["start"],
                    returned=d["ready"],
                    validated=d["ready"],
                    state="ok" if i else "withheld",
                )
                for d in pair
            ]
        calls.append(entry)

    def save(name, rows):
        data = b"".join(encode(x) for x in rows)
        (base / (name + ".jsonl")).write_bytes(data)
        return dict(count=len(rows), sha256=sha(data))

    worker = (
        None
        if item["label"] == "idle"
        else dict(
            start_ns=start - 500,
            end_ns=finish + 500,
            cpu_ns=NS,
            batches=10,
            reason="finished",
        )
    )
    return encode(
        dict(
            **item,
            start=start,
            end=finish,
            worker=worker,
            updates=save("updates", updates),
            calls=save("calls", calls),
        )
    )


def series(base: Path, count: int = t.SLOTS) -> None:
    dll = base / "native/lookup.dll"
    dll.parent.mkdir()
    dll.write_bytes(b"evidence only")
    spec = t.design(
        "b" * 32,
        dict(
            architecture="win-arm64",
            compiler_version=1,
            source_sha256=sha(native_lookup.source()),
            compiler_sha256="e" * 64,
            binary_sha256=sha(dll.read_bytes()),
        ),
    )
    header = encode(spec)
    (base / "trial.json").write_bytes(header)
    hashes = []
    for item in spec["runs"]:
        p = base / f"run-{item['index']:02}"
        data = period(p, item, count)
        (p / "receipt.json").write_bytes(data)
        hashes.append(sha(data))
    p = base / "power"
    p.mkdir()
    plan = encode(power_watch.plan(900, 10**7, sha(header)))
    (p / "plan.json").write_bytes(plan)
    stream = b"".join(encode(asdict(power(i))) for i in range(2661))
    (p / "status.jsonl").write_bytes(stream)
    seal = encode(
        dict(
            schema=power_watch.VERSION,
            plan_sha256=sha(plan),
            status_sha256=sha(stream),
            start_ns=NS,
            end_ns=666 * NS + 500,
            count=2661,
            reason="stop",
        )
    )
    (p / "complete.json").write_bytes(seal)
    (base / "complete.json").write_bytes(
        encode(
            dict(
                schema=t.VERSION,
                trial_sha256=sha(header),
                receipts=hashes,
                power_sha256=sha(seal),
            )
        )
    )


class Control(unittest.TestCase):
    def test_generation_gap_before_and_during_delivery(self):
        from copy import deepcopy
        from clock_observer import provider, power
        from clock_observer.lookup_report import validate

        with TemporaryDirectory() as tmp:
            series(Path(tmp), 8)
            data = load(Path(tmp))
            r = data.runs[0]
            updates = {i: deepcopy(r.updates[i]) for i in (0, 1, 3)}
            model = Model()
            for f in updates.values():
                f["point"] = asdict(model.push(provider.restore(f)))
            updates[3]["forecast_fs"] = None
            newer = updates[3]["published"]

            def check(checked, ready):
                t1 = deepcopy(r.calls[1])
                t1["pair"][1].update(checked=checked, ready=ready)
                if data.external:
                    t1["outer"][1].update(returned=ready, validated=ready)
                t1["witness"].update(
                    begin=ready,
                    dispatched=ready + 100,
                    ready=ready + 200,
                    audit=ready + 300,
                )
                raw = compact.recover([(ready, ready, 1_000_000_000)] * 7)
                t1["witness"].update(raw=raw, result=oracle(raw, ready))
                out = validate(
                    r.item,
                    updates,
                    {1: t1},
                    data.samples,
                    power.epochs(data.samples),
                    data.external,
                )
                return out.reasons[1]

            self.assertEqual(check(newer - 500, newer - 100), "eligible")
            self.assertEqual(check(newer - 100, newer + 100), "overlap")
            with self.assertRaises(ValueError):
                check(newer + 100, newer + 200)

    def test_native_limits_and_replacement(self):
        from clock_observer.lookup_report import check_result, caller

        with TemporaryDirectory() as d:
            series(Path(d), 12)
            data = load(Path(d))
            run = data.runs[0]
            call = run.calls[1]
            f = run.updates[1]
            sample = next(y for y in call["pair"] if y["path"] == "native")

            def check(raw, publication):
                check_result(
                    sample, "native", call["event"], call["event"], 1, raw, publication
                )

            with self.assertRaises(ValueError):
                check(dict(f, nominal=10**9 + 1, adjusted=10**9 + 1), None)
            with self.assertRaises(ValueError):
                check(f, sample["checked"] - 100)
            check(f, sample["ready"] + 100)
            if data.external:
                from copy import deepcopy

                wrong = deepcopy(call)
                wrong["outer"][0]["returned"] = call["pair"][0]["ready"] - 100
                with self.assertRaises(ValueError):
                    caller(wrong, f, None)
                expired = deepcopy(f)
                expired["point"]["expiry_ns"] = call["outer"][0]["validated"]
                with self.assertRaises(ValueError):
                    caller(call, expired, None)

    def test_worker_and_witness_death(self):
        for k in range(2):
            children = [Mock(), Mock()]
            children[k].is_alive.return_value = False
            with self.assertRaises(t.b2.Hold):
                t.health(*children)

    def test_orders(self):
        for i in range(1, 5):
            order = t.order(i)
            self.assertEqual(order.count("native"), 16)
            self.assertEqual(order.count("python"), 16)
            self.assertEqual(order, t.order(i))

    def test_loss_is_counted(self):
        with TemporaryDirectory() as d:
            series(Path(d), 12)
            data = load(Path(d))
            result = report(data)
            self.assertFalse(result["sufficient"])
            self.assertEqual(verify_lookup.audit(data, result)["matched"], 16)

    def test_reproducible_trial_and_mutations(self):
        with TemporaryDirectory() as d:
            p = Path(d)
            series(p)
            data = load(p)
            summary = report(data)
            self.assertEqual(summary["candidate"], t.VERSION.endswith("v2"))
            self.assertEqual(verify_lookup.audit(data, summary)["matched"], 2560)
            summary["workloads"]["idle"]["native"]["wins"] -= 1
            with self.assertRaises(ValueError):
                verify_lookup.audit(data, summary)
            data.runs[0].calls[1]["pair"][0]["wall_fs"] += 1
            with self.assertRaises(ValueError):
                verify_lookup.audit(data, report(data))
            for name in (
                "run-01/calls.jsonl",
                "power/complete.json",
                "native/lookup.dll",
                "trial.json",
            ):
                raw = (p / name).read_bytes()
                try:
                    (p / name).write_bytes(raw + b" ")
                    with self.assertRaises(ValueError):
                        load(p)
                finally:
                    (p / name).write_bytes(raw)
