"""Offline B3 cadence, provenance, arrival-time and future-leakage checks."""

import contextlib
from dataclasses import asdict, replace
from fractions import Fraction as F
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import Mock, patch

from clock_observer.capture import Record, capture, encode, sha
from clock_observer.model import Model, NS, Observation
from clock_observer.transition_evidence import Series, associate
from clock_observer.transitions import _second, _span, asof, replay, decide
from verification import transition_trial as trial
from verification.transition_trial import Query
from verification.verify_transitions import check, graph
from clock_observer.piecewise import fit
from tests.test_transitions import history


def synthetic(seconds=10, origin=NS):
    rows = []
    groups = []
    switch = origin + 375_000_000

    def probe(t, guard=None):
        return Query(t - 100, t, 10**6, 10**6 + 20 * (t >= switch), False, 0, guard)

    for i in range(seconds * 4 + 1):
        q = origin + i * 250_000_000
        w = 1_800_000_000 * NS + q + max(q - switch, 0) // 50_000
        group = [probe(q - j * 10_000_000) for j in range(24, 0, -1)] if i else []
        group.append(probe(q - 2000, i))
        groups.append(group)
        readings = tuple((q + 500 * j - 100, q + 500 * j + 100, w + 500 * j) for j in range(7))
        rows.append(
            Observation(i, readings, q + 3500, q + 4000, 10**6, probe(q).nominal, False, "ac", q, 0, 0)
        )
    m = Model()
    return Series(
        Record(
            {}, dict(start_ns=origin - 10_000, end_ns=rows[-1].available), rows, [m.push(r) for r in rows]
        ),
        groups,
        {},
    )


def flatten(data):
    return b"".join(encode(asdict(q)) for group in data for q in group)


class Source:
    hz = 10_000_000

    def __init__(self, record):
        self.rows = record.rows
        self.t = record.complete["start_ns"]

    def now(self):
        return self.t

    def sleep(self, delay):
        self.t += delay

    def sample(self, i, n):
        row = self.rows[i]
        self.t = row.available
        return row


def make_trial(root):
    plan = trial.design()
    meta = encode(plan)
    (root / "trial.json").write_bytes(meta)
    seals = []
    for spec in plan["runs"]:
        path = root / f"run-{spec['index']:02}"
        path.mkdir()
        s = synthetic(60, spec["index"] * 100 * NS)
        capture(path / "local", Source(s.record), seconds=60, label=spec["label"])
        data = flatten(s.before)
        (path / "queries.jsonl").write_bytes(data)
        start = s.record.complete["start_ns"] - spec["warm_s"] * NS - 500
        worker = None
        if spec["label"] == "loaded":
            worker = dict(
                reason="finished",
                start_ns=start - 100,
                end_ns=s.record.complete["end_ns"] + 100,
                batches=300,
                cpu_ns=60 * NS,
            )
        receipt = encode(
            dict(
                index=spec["index"],
                begin_ns=start,
                cpu_ns=12,
                worker=worker,
                queries=sum(map(len, s.before)),
                query_sha256=sha(data),
                native_sha256=sha((path / "local" / "complete.json").read_bytes()),
            )
        )
        (path / "receipt.json").write_bytes(receipt)
        seals.append(sha(receipt))
    (root / "complete.json").write_bytes(
        encode(dict(schema=trial.VERSION, trial_sha256=sha(meta), receipts=seals))
    )


class Integration(unittest.TestCase):
    def test_random_histories_match_independent_graph(self):
        rng = random.Random(2375)
        for k in range(80):
            rows = history([rng.randrange(-9, 10) * 5 for _ in range(9)], width=rng.randrange(0, 120))
            if k % 3 == 0:
                a, b, w = rows[3].reads[0]
                rows[3] = replace(rows[3], reads=((a, b, w + 13000),))
            for masked in (True, False):
                f = fit(rows, k % 2 * 100, omit={2, 6} if masked else set())
                status, edges, _ = graph([asdict(r) for r in rows], k % 2 * 100, masked)
                self.assertEqual((f.status, f.switches), (status, edges))

    def test_end_to_end_replay_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_trial(root)
            result = replay(root)
            self.assertFalse(result["campaign_pass"])
            self.assertTrue(result["sufficient"])
            stats = check(root, result)
            self.assertEqual(stats["verified_seconds"], 480)
            self.assertEqual(stats["graph_solves"], 192)
            block = result["runs"][0]["blocks"][0]
            block["fast"]["residual_fs"] += 1
            with self.assertRaises(AssertionError):
                check(root, result)
            block["fast"]["residual_fs"] -= 1
            result["runs"][0]["spans"][0]["fits"][0]["changes"][0]["lag_ns"][0] += 1
            with self.assertRaises(AssertionError):
                check(root, result)
            for name in ("complete.json", "trial.json", "run-01/queries.jsonl", "run-01/local/complete.json"):
                p = root / name
                original = p.read_bytes()
                try:
                    p.write_bytes(original + b" ")
                    with self.assertRaises(ValueError):
                        replay(root)
                finally:
                    p.write_bytes(original)
            p = root / "run-02/receipt.json"
            obj = json.loads(p.read_bytes())
            obj["worker"]["reason"] = "deadline"
            p.write_bytes(encode(obj))
            d = json.loads((root / "complete.json").read_bytes())
            d["receipts"][1] = sha(p.read_bytes())
            (root / "complete.json").write_bytes(encode(d))
            with self.assertRaises(ValueError):
                replay(root)


class ArrivalTime(unittest.TestCase):
    def test_starts_at_availability_and_is_prefix_invariant(self):
        s = synthetic()
        anchor = s.record.rows[0]
        query = Query(NS + 10_000, NS + 30_000, 10**6, 10**6 + 100, False, 0)
        future = replace(query, begin=NS + 100_000, available=NS + 200_000, error=1)
        self.assertEqual(asof(anchor, [query], 2 * NS + 50_000)[0], 25_000)
        result = asof(anchor, [query], 2 * NS + 200_000)
        self.assertEqual(result[0], F(100_007))
        self.assertEqual(asof(anchor, [query, future], 2 * NS + 200_000), result)
        for until in (NS + 3000, NS + 200_000):
            with self.assertRaises(ValueError):
                asof(anchor, [query, future], 2 * until)
        with self.assertRaises(ValueError):
            asof(anchor, [], 5 * NS)

    def test_prediction_and_reconstruction_use_different_inputs(self):
        s = synthetic()
        slots = {i: i for i in range(41)}
        a = _second(s, slots, 0)
        self.assertLess(abs(a["fast"]["residual_fs"]), abs(a["sparse"]["residual_fs"]))
        original = _span(s, slots, 0)
        self.assertEqual(original["fits"][0]["held_out"], [True] * 10)
        edge = original["fits"][0]["changes"][0]
        self.assertTrue(edge["overlap"])
        self.assertTrue(edge["narrowed"])
        s.before[2] = [
            replace(q, nominal=10**6) if q.available < NS + 460_000_000 else q for q in s.before[2]
        ]
        b = _second(s, slots, 0)
        self.assertEqual(a["sparse"], b["sparse"])
        self.assertNotEqual(a["fast"], b["fast"])
        other = _span(s, slots, 0)["fits"][0]["changes"][0]
        self.assertEqual(edge["lag_ns"], other["lag_ns"])
        self.assertFalse(other["overlap"])

    def test_witness_failure_never_becomes_support(self):
        slots = {i: i for i in range(41)}
        for mode in ("stale", "error", "guard", "excursion", "reversal"):
            s = synthetic()
            part = s.before[2]
            if mode == "stale":
                del part[4:9]
            if mode == "error":
                part[2] = replace(part[2], error=5)
            if mode == "guard":
                part[-1] = replace(part[-1], nominal=10**6)
            if mode == "excursion":
                tmp = s.before[1]
                tmp[4] = replace(tmp[4], nominal=10**6 + 1)
            if mode == "reversal":
                part[20] = replace(part[20], nominal=10**6)
            r = _span(s, slots, 0)
            if mode == "excursion":
                self.assertEqual(r["witness"]["hidden_excursion"], 1)
            else:
                self.assertIsNone(r["fits"][0]["changes"][0]["overlap"])
            if mode not in ("excursion", "reversal"):
                self.assertTrue(_second(s, slots, 0)["reason"])

    def test_omitted_guard_and_noncanonical_metadata_rejected(self):
        s = synthetic(1)
        data = flatten(s.before)
        n = sum(map(len, s.before))
        self.assertEqual(associate(s.record, data, n), s.before)
        for raw, count in [
            (data, n + 1),
            (data.replace(b'"guard":0', b'"guard":false'), n),
            (data.replace(b'"guard":0', b'"guard":null'), n),
            (data.replace(b'"error":0', b'"error":0,"error":0'), n),
        ]:
            with self.assertRaises(ValueError):
                associate(s.record, raw, count)
        s.before[2][0] = replace(s.before[2][0], begin=0)
        with self.assertRaises(ValueError):
            associate(s.record, flatten(s.before), n)

    def test_invalidating_one_recording_blocks_workload(self):
        item = dict(
            reason="",
            reference_fs=3,
            sparse={"residual_fs": 2, "low_fs": 1, "high_fs": 3},
            fast={"residual_fs": 1, "low_fs": 0, "high_fs": 2},
        )
        s = dict(eligible=57, sparse=dict(p95_fs=2), fast=dict(p95_fs=1))
        good = dict(summary=s, blocks=[item])
        self.assertTrue(decide([good] * 4)["met"])
        tie = dict(good, summary=dict(s, fast=dict(p95_fs=2)))
        self.assertFalse(decide([good, good, tie, tie])["met"])
        self.assertFalse(decide([good] * 3 + [dict(good, summary=dict(s, eligible=56))])["sufficient"])

    def test_guarded_launch_and_cleanup(self):
        with (
            patch("sys.argv", ["trial", "--output", "unused"]),
            patch.object(trial, "collect") as called,
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            trial.main()
        called.assert_not_called()
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(trial.mp, "get_context") as ctx,
            patch.object(trial, "_observe", side_effect=KeyboardInterrupt),
        ):
            channel = Mock()
            channel.recv.return_value = "ready"
            ctx.return_value.Pipe.return_value = (channel, Mock())
            worker = ctx.return_value.Process.return_value
            worker.is_alive.side_effect = [True, False]
            with self.assertRaises(KeyboardInterrupt):
                trial._run(Path(tmp) / "load", dict(label="loaded"))
            worker.terminate.assert_called_once()
            worker.close.assert_called_once()
