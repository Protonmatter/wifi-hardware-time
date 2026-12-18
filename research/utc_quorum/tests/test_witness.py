"""Exact-budget, identity, integrity, and held-out witness negative controls."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clock_observer import witness as w
from clock_observer.capture import encode, sha
from verification import witness_review as wr


def reseal(changes):
    parts, _, _ = wr.fixture()
    data = {k: w.canonical(raw) for k, raw in parts.items()}
    changes(data)
    data["predictions"]["plan_sha256"] = data["mapping"]["plan_sha256"] = sha(
        encode(data["plan"])
    )
    data["mapping"]["calibration_sha256"] = sha(encode(data["calibration"]))
    data["witness"]["mapping_sha256"] = sha(encode(data["mapping"]))
    data["witness"]["predictions_sha256"] = sha(encode(data["predictions"]))
    result = {k: encode(v) for k, v in data.items()}
    return result, w.seal(result)


class Witness(unittest.TestCase):
    def test_subtick_incompatible_trajectory(self):
        key = dict(run="validation", boot="host", epoch=1, hz=10**7, layer="event")
        events = [wr.event(key, i, 10**9 + 100 * i) for i in range(2)]
        rows = []
        for e in events:
            stamp = wr.estimate(1_800_000_000 * 10**9, 0, e["lo"], e["hi"] + 10)
            rows.append(dict(event=e, application=stamp, comparison=stamp))
        frozen = wr.freeze(key, events, rows)
        for step in [100, 101]:
            parts, seal, _ = wr.attach(
                frozen,
                [1_800_000_000 * 10**9, 1_800_000_000 * 10**9 + step],
                radii=(0, 0, 0, 0, 0),
            )
            if step == 100:
                self.assertEqual(w.review(parts, seal)["paired"], 2)
            else:
                with self.assertRaisesRegex(ValueError, "timing contradiction"):
                    w.review(parts, seal)

    def test_cannot_relabel_fixture_headers(self):
        _, _, blobs = wr.fixture()

        def change(d):
            d["calibration"]["kind"] = "external"
            d["plan"]["kind"] = "external"

        parts, seal = reseal(change)
        self.assertFalse(w.review(parts, seal)["physically_authenticated"])
        with self.assertRaises(ValueError):
            wr.verify_artifacts(parts, blobs.__getitem__)

    def test_interval_edges_against_exhaustive_integer_witness(self):
        for left in range(10, 15):
            for right in range(left, 17):
                for x in range(9, 19):
                    raw = w.envelope(x, left, right)
                    expected = [abs(x - i) for i in range(left, right + 1)]
                    self.assertEqual(
                        (min(expected), max(expected)),
                        (raw["absolute_low"], raw["absolute_high"]),
                    )
                    for y in range(9, 19):
                        diffs = [
                            abs(x - i) - abs(y - i) for i in range(left, right + 1)
                        ]
                        label = (
                            "tie"
                            if x == y
                            else "application"
                            if max(diffs) < 0
                            else "comparison"
                            if min(diffs) > 0
                            else "unresolved"
                        )
                        self.assertEqual(w.rank(x, y, left, right), label)
        self.assertEqual(w.rank(10, 12, 10, 11), "unresolved")

    def test_source_and_route_limits_dont_cancel(self):
        terms = {k: dict(radius_ns=0, residual_bias_ns=0) for k in w.TERMS}
        terms["source"]["radius_ns"] = 49_000
        terms["source"]["residual_bias_ns"] = -1000
        terms["association"]["residual_bias_ns"] = 1000
        terms["transfer"]["radius_ns"] = 49_000
        parts, seal = reseal(lambda d: d["calibration"].update(terms=terms))
        result = w.review(parts, seal)
        self.assertEqual((result["source_ns"], result["route_ns"]), (50000, 100000))
        self.assertTrue(result["within_allocations"])
        self.assertFalse(result["campaign_pass"])
        for key in ("source", "transfer"):
            terms[key]["radius_ns"] += 1
            self.assertFalse(
                w.review(*reseal(lambda d: d["calibration"].update(terms=terms)))[
                    "within_allocations"
                ]
            )
            terms[key]["radius_ns"] -= 1
        for bad in (True, -1, 1.5):
            terms["source"]["radius_ns"] = bad
            with self.assertRaises(ValueError):
                w.budget(terms)

    def test_resealed_wrong_roles_and_time(self):
        changes = [
            lambda d: d["mapping"].update(path="wifi-sim"),
            lambda d: d["mapping"].update(independent=False),
            lambda d: d["mapping"].update(transport="wifi"),
            lambda d: d["plan"]["roles"]["rate"].append("independent-gnss"),
            lambda d: d["plan"]["roles"]["controller"].append("Independent-Gnss."),
            lambda d: d["calibration"].update(run="scoring"),
            lambda d: d["calibration"].update(stratum=True),
            lambda d: d["calibration"].update(pps=False),
            lambda d: d["calibration"].update(through_ns=1),
            lambda d: d["witness"].update(
                capture_sha256=d["calibration"]["raw_sha256"]
            ),
            lambda d: d["witness"]["rows"][0].update(lock=False),
            lambda d: d["witness"]["rows"][0].update(step=True),
            lambda d: d["witness"]["rows"][0].update(leap="unknown"),
            lambda d: d["witness"]["rows"][0].update(since_pulse_ns=10**9),
            lambda d: d["witness"]["rows"][0].update(available=10**9 + 999),
            lambda d: d["witness"]["rows"][0].update(
                raw_sha256=d["witness"]["rows"][1]["raw_sha256"]
            ),
            lambda d: d["predictions"]["rows"].pop(),
            lambda d: d["predictions"]["rows"][0]["application"].update(
                expiry=10**9 + 1000
            ),
            lambda d: d["predictions"]["rows"][0]["application"].update(
                generation=False
            ),
            lambda d: d["witness"]["rows"].reverse(),
        ]
        for j, action in enumerate(changes):
            with self.subTest(j=j), self.assertRaises(ValueError):
                w.review(*reseal(action))

    def test_resealed_impossible_jump(self):
        def jump(d):
            for r in d["witness"]["rows"][1:]:
                r["pulse_utc_ns"] += 5 * 10**9
            d["calibration"]["through_ns"] += 5 * 10**9

        with self.assertRaisesRegex(ValueError, "timing contradiction"):
            w.review(*reseal(jump))

    def test_no_join_on_nearest_event(self):
        for field, replacement in (
            ("session", "other"),
            ("epoch", 2),
            ("hz", 9999999),
            ("boot", "later"),
            ("layer", "NIC"),
            ("id", "event-2"),
            ("lo", 999999999),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                w.review(
                    *reseal(
                        lambda d: d["witness"]["rows"][0]["event"].update(
                            {field: replacement}
                        )
                    )
                )

    def test_example_export_round_trip_and_no_overwrite(self):
        with TemporaryDirectory() as d:
            folder = Path(d) / "example"
            wr.export_example(folder)
            self.assertEqual(wr.load(folder), wr.rehearse())
            with self.assertRaises(FileExistsError):
                wr.export_example(folder)
            self.assertEqual(wr.load(folder), wr.rehearse())

    def test_private_bundle_and_nonqualifying_rehearsal(self):
        parts, seal, blobs = wr.fixture()
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / "artifacts").mkdir()
            for k, raw in parts.items():
                (root / (k + ".json")).write_bytes(raw)
            (root / "receipt.json").write_bytes(seal)
            for digest, raw in blobs.items():
                (root / "artifacts" / (digest + ".bin")).write_bytes(raw)
            report = wr.load(root)
            self.assertEqual(report, wr.rehearse())
            self.assertEqual(report["paired"], 4)
            self.assertEqual(report["per_lane"], {"application": 4, "comparison": 5})
            self.assertFalse(report["physically_authenticated"])
            self.assertIsNone(report["utc_accuracy_ns"])
            next((root / "artifacts").iterdir()).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                wr.load(root)
