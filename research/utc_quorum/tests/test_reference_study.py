"""B13.3 blinded pipeline, denominator and negative examples."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clock_observer.capture import encode, sha
from verification import reference_fixture as f, reference_study as s


class Campaign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal, cls.pred = f.frozen()
        cls.wire = f.attach(cls.pred)

    def test_zero_truth_rate_and_out_of_prior_excursion(self):
        result = s.compute(self.cal, self.pred, self.wire)
        self.assertEqual(result["score"]["references"], 260)
        self.assertEqual(result["observations"]["outcomes"], {"stale": 152, "ok": 108})
        self.assertEqual(result["score"]["horizons"][0]["planned"], 256)
        self.assertIsNone(result["utc_accuracy_ns"])
        self.assertFalse(result["campaign_pass"])
        fast = s.compute(self.cal, self.pred, f.attach(self.pred, 150))
        h = fast["score"]["horizons"][1]
        self.assertEqual(h["nominal_counts"]["violated"], 240)
        self.assertEqual(result["predictions_sha256"], fast["predictions_sha256"])
        self.assertGreater(h["no_released_start"], 0)

    def test_separate_budget_failures(self):
        for source, transfer, reason in [
            (50001, 1, "source_budget"),
            (50000, 50000, "route_budget"),
        ]:
            c = json.loads(self.cal)
            p = json.loads(self.pred)
            c["terms"]["source"]["radius_ns"] = source
            c["terms"]["transfer"]["radius_ns"] = transfer
            p["plan"]["calibration_sha256"] = sha(encode(c))
            pred = encode(p)
            report = s.compute(encode(c), pred, f.attach(pred))
            self.assertEqual(report["score"]["disposition"], {reason: 260})
            self.assertFalse(report["sufficient"])

    def test_budget_equality_and_one_ns_beyond(self):
        def adjust(cost):
            def case(c, p, w):
                c["terms"]["source"]["radius_ns"] = 50000
                c["terms"]["transfer"]["radius_ns"] = cost

            return self.changed(case)

        equal = adjust(100000 - 50000 - 5000 - 10200 - 863)
        self.assertTrue(equal["sufficient"])
        self.assertEqual(equal["score"]["radius_ns"]["maximum"], 100000)
        extra = adjust(100000 - 50000 - 5000 - 10200 - 863 + 1)
        self.assertGreater(extra["score"]["disposition"]["route_budget"], 0)
        self.assertFalse(extra["sufficient"])

    def test_nominal_and_relative_are_separate(self):
        d = s.compute(self.cal, self.pred, self.wire)
        h = d["score"]["horizons"][1]
        self.assertEqual(h["nominal_counts"], {"covered": 240})
        self.assertEqual(h["hypotheses"][0]["counts"]["unresolved"], 99)
        self.assertEqual(h["hypotheses"][0]["counts"]["within_cap"], 99)
        self.assertEqual(h["hypotheses"][-1]["counts"], {"covered": 99})
        self.assertGreater(h["starting_guard_ns"]["median2"], 2 * 127026)

    def test_missing_interior_and_lock_loss(self):
        w = json.loads(self.wire)
        w["rows"][100] = None
        report = s.compute(self.cal, self.pred, encode(w))
        self.assertEqual(report["score"]["horizons"][0]["nominal_counts"]["gap"], 5)
        self.assertEqual(report["score"]["segments"], 2)
        self.assertFalse(report["sufficient"])
        w["pulses"][40]["lock"] = False
        report = s.compute(self.cal, self.pred, encode(w))
        self.assertEqual(report["score"]["segments"], 3)
        self.assertEqual(report["score"]["disposition"]["pulse_invalid"], 8)

    def test_resealed_changes(self):
        def attempt(c, p, w):
            p["plan"]["calibration_sha256"] = w["calibration_sha256"] = sha(encode(c))
            w["predictions_sha256"] = sha(encode(p))
            s.compute(encode(c), encode(p), encode(w))

        cases = [
            lambda c, p, w: p["events"][0]["caller"].update(guard=0),
            lambda c, p, w: p["events"][0]["caller"].update(generation=True),
            lambda c, p, w: p["events"][0]["caller"].update(
                validated=p["plan"]["start"] + 2274780001
            ),
            lambda c, p, w: p["updates"][32].update(
                visible=p["events"][0]["event"]["lo"] + 100
            ),
            lambda c, p, w: p["updates"][32]["rows"][0].update(
                available=p["plan"]["start"] + 100
            ),
            lambda c, p, w: p["plan"]["roles"]["tuning"].append("Independent-Gnss"),
            lambda c, p, w: p["events"][0]["station"].update(
                hi=p["events"][0]["event"]["lo"] + 20000
            ),
            lambda c, p, w: w["rows"][0]["event"].update(epoch=True),
            lambda c, p, w: w["rows"][0].update(
                available=p["events"][0]["caller"]["validated"]
            ),
            lambda c, p, w: w["rows"][0]["before"].__setitem__(
                2, p["events"][0]["event"]["lo"] // 100
            ),
            lambda c, p, w: w["pulses"].pop(3),
            lambda c, p, w: w["rows"].reverse(),
            lambda c, p, w: c.update(run=p["plan"]["run"]),
            lambda c, p, w: c.update(path=p["plan"]["path"]),
            lambda c, p, w: c["pulses"][-1].update(lock=False),
            lambda c, p, w: c.update(stratum=True),
            lambda c, p, w: c.update(transport="wifi"),
            lambda c, p, w: c.update(independent=False),
            lambda c, p, w: p["events"].pop(),
        ]
        for i, bad in enumerate(cases):
            c, p, w = map(json.loads, (self.cal, self.pred, self.wire))
            bad(c, p, w)
            with self.subTest(i=i), self.assertRaises((ValueError, ArithmeticError)):
                attempt(c, p, w)

    def changed(self, alter):
        c, p, w = map(json.loads, (self.cal, self.pred, self.wire))
        alter(c, p, w)
        p["plan"]["calibration_sha256"] = w["calibration_sha256"] = sha(encode(c))
        w["predictions_sha256"] = sha(encode(p))
        return s.compute(encode(c), encode(p), encode(w))

    def test_origin_continuity_and_aliases(self):
        for key, delta in [("utc", 10**9), ("utc", -(10**9)), ("tick", 10**9)]:

            def shift(c, p, w):
                for e in w["pulses"]:
                    e[key] += delta
                if key == "tick":
                    for row in w["rows"]:
                        row["before"][1] += delta
                        row["after"][1] += delta

            with self.subTest(key=key, delta=delta), self.assertRaises(ValueError):
                self.changed(shift)
        for change in [
            lambda c, p, w: p["plan"]["roles"]["controller"].append(c["path"]),
            lambda c, p, w: c.update(aliases=["OP1.EXAMPLE"]),
            lambda c, p, w: c.update(aliases=["gnss.op0.example"]),
        ]:
            with self.assertRaises(ValueError):
                self.changed(change)

    def test_station_gap_only_breaks_station_series(self):
        for key, expected in [("missing", 251), ("sequence", 252), ("epoch", 252)]:

            def gap(c, p, w):
                if key == "missing":
                    p["events"][100]["station"] = None
                else:
                    for obs in p["events"][100:]:
                        obs["station"][key] = obs["station"].get(key, 1) + 10

            h = self.changed(gap)["score"]["horizons"][0]
            self.assertEqual(h["station_change_upper_ns"]["n"], expected)
            self.assertEqual(h["nominal_upper_ns"]["n"], 256)

    def test_adjustment_failure_is_visible(self):
        def change(c, p, w):
            for obs in p["events"]:
                obs["windows"]["error"] = 1

        r = self.changed(change)
        self.assertFalse(r["sufficient"])
        self.assertEqual(r["score"]["references"], 260)
        self.assertEqual(
            r["score"]["phase"]["errors_ns"]["adjustment"]["absolute_high"]["n"], 0
        )

    def test_counter_grid_and_late_validation(self):
        def off_tick(c, p, w):
            p["updates"][32]["published"] += 1
            p["updates"][32]["visible"] += 1

        with self.assertRaisesRegex(ValueError, "publication chronology"):
            self.changed(off_tick)

        def late(c, p, w):
            p["events"][0]["caller"]["validated"] = p["plan"]["start"] + 300_000_000

        r = self.changed(late)
        self.assertEqual(r["observations"]["late_returns"], 1)
        self.assertFalse(r["sufficient"])

    def test_covert_relabel_with_new_roster(self):
        pred = json.loads(self.pred)
        plan = pred["plan"]
        keys = dict(
            zip(plan["roster"], [f"lab{i}.unit" for i in range(4)], strict=True)
        )
        plan["kind"] = "external"
        plan["roster"] = {host: f"10.0.0.{i+1}" for i, host in enumerate(keys.values())}
        for name in ("voters", "rate"):
            plan["roles"][name] = list(plan["roster"])
        for update in pred["updates"]:
            for packet in update["rows"]:
                packet["host"] = keys[packet["host"]]
                packet["address"] = plan["roster"][packet["host"]]
        with self.assertRaisesRegex(ValueError, "generated exchange pattern"):
            s.replay.replay(pred)

    def test_near_boundary_before_and_after(self):
        def not_locked(c, p, w):
            w["pulses"][0]["leap"] = "unknown"

        self.assertGreater(
            self.changed(not_locked)["score"]["disposition"]["pulse_invalid"], 0
        )

        def missing(c, p, w):
            for obs in p["events"]:
                obs["station"] = None

        result = self.changed(missing)
        self.assertTrue(result["sufficient"])
        self.assertEqual(
            result["score"]["horizons"][0]["station_change_upper_ns"]["n"], 0
        )
        self.assertEqual(
            result["score"]["phase"]["errors_ns"]["adjustment"]["absolute_high"]["n"],
            259,
        )

    def test_export_check_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo"
            s.example(root)
            self.assertEqual(s.load(root), s.compute(self.cal, self.pred, self.wire))
            with self.assertRaises(FileExistsError):
                s.example(root)
            path = root / "reference.json"
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                s.load(root)
