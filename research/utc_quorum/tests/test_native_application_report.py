"""B13.1 offline pairing, replay and acceptance tests with generated records."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clock_observer import application as app, power
from clock_observer.capture import encode, sha
from tests.test_power_watch import power as sample
from verification import (
    application_fixture as fixture,
    application_trial as ref,
    native_application_trial as trial,
    native_application_report as audit,
)


def period(path, mutate=None):
    item = ref.design("a" * 32)["runs"][0]
    start = 400 * app.NS
    engine = ref.warm(item, start)
    board = app.Board(engine.domain)
    frames, calls = [], []
    for j in range(ref.CYCLES):
        cut = start + j * ref.STEP
        i = j + fixture.WARM
        s = engine.advance(engine.domain, i, cut, fixture.packets(i, cut))
        board.publish(s, lambda: cut + 200)
        frames.append(
            dict(
                index=j,
                start=cut,
                published=cut + 100,
                visible=cut + 200,
                after=cut + 300,
                generation=s.generation,
                expiry=s.expiry,
                status=s.state,
            )
        )
        for p in ref.PHASES:
            at = cut + p * 10**6
            side = ref.first(1, j, p)
            begin = at + 500
            wall = at if side == "windows" else at + 180_000
            q = board.lookup(engine.domain, at)
            lanes = []
            for name in trial.order(1, j, p):
                duration = 18000 if name == "native" else 60000
                finish = begin + duration
                lanes.append(
                    trial.record(
                        name,
                        (
                            begin,
                            finish - 300,
                            finish,
                            board.validate(q, finish - 300),
                            q,
                        ),
                    )
                )
                begin = finish + 500
            calls.append(
                dict(
                    cycle=j,
                    phase=p,
                    observation=dict(
                        event=at,
                        windows=[wall, 10**18, wall + 100],
                        first=side,
                        readers=lanes,
                    ),
                )
            )
    if mutate:
        mutate(frames, calls)

    def save(name, rows):
        raw = b"".join(encode(x) for x in rows)
        (path / name).write_bytes(raw)
        return sha(raw)

    receipt = dict(
        **item,
        start=start,
        end=start + ref.CYCLES * ref.STEP,
        worker=None,
        updates=save("updates.jsonl", frames),
        calls=save("calls.jsonl", calls),
    )
    samples = [sample(i, start - app.NS) for i in range(500)]
    return audit.period(path, item, receipt, samples, power.epochs(samples))


class Evidence(unittest.TestCase):
    def test_positive_control_and_matched_denominators(self):
        with TemporaryDirectory() as d:
            rows = period(Path(d))
        s = audit.group(rows)
        self.assertEqual((s["planned"], s["covered"], s["paired"]), (192, 192, 120))
        self.assertTrue(s["targets"] and s["improved"])
        self.assertEqual(s["native"]["outcomes"], {"ok": 120, "stale": 72})
        self.assertEqual(s["difference_ns"]["median2"], -84000)
        self.assertEqual(s["native"]["validation_span_ns"]["p95"], 300)
        self.assertEqual(s["python"]["over_50us_before_validation"], 120)
        self.assertEqual(s["python"]["crossed_50us_during_validation"], 0)

    def test_validation_tail_is_measured_per_call(self):
        with TemporaryDirectory() as d:
            rows = period(Path(d))
        good = [r["native"] for r in rows if r["native"]["state"] == "ok"]
        good[0].update(call=50000, total=50100)
        good[1].update(call=50100, total=50200)
        a = audit.group(rows)["native"]
        self.assertEqual(a["over_50us"], 2)
        self.assertEqual(a["over_50us_before_validation"], 1)
        self.assertEqual(a["crossed_50us_during_validation"], 1)

    def test_missing_fast_events_cannot_help_pass(self):
        def mutation(frames, calls):
            for call in calls:
                if call["phase"] == 25:
                    call["observation"] = None

        with TemporaryDirectory() as d:
            s = audit.group(period(Path(d), mutation))
        self.assertEqual(s["planned"], 192)
        self.assertFalse(s["sufficient"])
        self.assertFalse(s["targets"])

    def test_resealed_content_and_temporal_changes(self):
        def bad(i):
            def mutate(frames, calls):
                obs = calls[0]["observation"]
                a, b = obs["readers"]
                edits = [
                    lambda: a.update(utc=a["utc"] + 1),
                    lambda: a.update(offset=a["offset"] - 1),
                    lambda: a.update(pieces=[]),
                    lambda: obs["readers"].reverse(),
                    lambda: b.update(begin=a["begin"]),
                    lambda: a.update(guard=a["guard"] - 1),
                    lambda: a.update(generation=True),
                    lambda: frames[0].update(expiry=frames[0]["expiry"] + 1),
                    lambda: a.update(check="busy"),
                    lambda: a.update(check="expired"),
                    lambda: obs.update(event=obs["event"] + 100),
                    lambda: a.update(lane=b["lane"]),
                ]
                edits[i]()

            return mutate

        for i in range(12):
            with (
                self.subTest(i=i),
                TemporaryDirectory() as d,
                self.assertRaises(ValueError),
            ):
                period(Path(d), bad(i))

    def test_order_subgroup_tail_matters(self):
        with TemporaryDirectory() as d:
            rows = period(Path(d))
        fast = deepcopy(rows)
        for r in fast:
            if r["reader_first"] == "native" and r["native"]["state"] == "ok":
                r["native"]["total"] = 51000
        self.assertFalse(audit.group(fast)["targets"])
        self.assertTrue(
            audit.group([r for r in fast if r["reader_first"] == "python"])["targets"]
        )

    def test_small_order_cell_failure_is_not_pooled_away(self):
        with TemporaryDirectory() as d:
            desktop = period(Path(d))
        loaded = deepcopy(desktop)
        for row in loaded:
            row["workload"] = "loaded"
        rows = desktop + loaded
        self.assertTrue(audit.summarize(rows)["robust_candidate"])
        early = [
            r
            for r in desktop
            if r["side"] == "windows"
            and r["reader_first"] == "native"
            and r["native"]["state"] == "ok"
        ]
        # Two slow calls hit rank 29 of 30, but miss rank 57 of 60.
        for row in early[:2]:
            row["native"]["total"] = 50100
        result = audit.summarize(rows)
        self.assertTrue(result["p95_target"])
        self.assertTrue(result["median_target"])
        self.assertFalse(result["robust_candidate"])

    def test_median_target_is_inclusive(self):
        with TemporaryDirectory() as d:
            rows = period(Path(d))
        for row in rows:
            if row["native"]["state"] == "ok":
                row["native"]["total"] = 20000
        self.assertTrue(audit.group(rows)["targets"])
        for row in rows:
            if row["native"]["state"] == "ok":
                row["native"]["total"] += 100
        self.assertFalse(audit.group(rows)["targets"])
        self.assertTrue(audit.group(rows)["native"]["cost"])
