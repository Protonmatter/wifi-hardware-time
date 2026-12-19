"""Paired native-slot comparisons. All observations here are synthetic."""

from __future__ import annotations

from dataclasses import asdict, replace
from fractions import Fraction
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from clock_observer.cadence import RATES, compare, select_rate, summarize
from clock_observer.capture import Record, capture, read
from clock_observer.model import Model, NS, Observation, Policy, SCALE
from verification.verify_cadence import check


def sample(slot: int, **changes: object) -> Observation:
    q = NS + slot * (NS // 40)
    # Exact 80 ppm movement starts at slot 5. A new sample at slot 40
    # cannot explain any movement in the first second.
    t = 1_800_000_000 * NS + q + max(0, slot - 5) * 2000
    reads = tuple((q + 500 * i, q + 500 * i + 200, t + 500 * i + 100) for i in range(7))
    base = Observation(
        slot,
        reads,
        q + 3500,
        q + 4000,
        10_000_000,
        10_000_800 if slot >= 5 else 10_000_000,
        False,
        "ac",
        q,
        0,
        None,
    )
    return replace(base, **changes)


def record(rows: list[Observation], seconds: int = 1) -> Record:
    m = Model()
    return Record(
        dict(seconds=seconds, period_ns=NS // 40, reads=7, policy=asdict(Policy()), label="idle"),
        dict(plan_sha256="1" * 64, observations_sha256="2" * 64),
        rows,
        [m.push(s) for s in rows],
    )


class CadenceTests(unittest.TestCase):
    def test_constant_rate_rounding_is_an_exact_tie_at_every_cadence(self):
        rows = [sample(i, nominal=10_000_000, adjusted=10_000_123) for i in range(41)]
        data = compare(record(rows))["groups"]["all"]
        self.assertGreater(len({a["peak_abs_fs"] for a in data.values()}), 1)
        for item in data.values():
            self.assertEqual(item["midpoint_vs_4hz"]["equal"], 1)
            self.assertEqual(item["bracket_vs_4hz"]["equal"], 1)

    def test_paired_bracket_can_decide_both_directions_or_decline(self):
        rows = [sample(i) for i in range(41)]
        self.assertEqual(compare(record(rows))["groups"]["all"]["40"]["bracket_vs_4hz"]["smaller"], 1)
        for delta, expected in ((-10_000, "larger"), (-5_000, "unresolved")):
            modified = replace(rows[-1], reads=tuple((a, b, w + delta) for a, b, w in rows[-1].reads))
            report = compare(record([*rows[:-1], modified]))
            self.assertEqual(report["groups"]["all"]["40"]["bracket_vs_4hz"][expected], 1)

    def test_shared_placement_matches_explicit_extreme_points(self):
        # Force only five nonzero brackets. At their 32 joint corners compute
        # elapsed wall minus integrated ratios directly, without coefficients.
        rng = random.Random(940)
        for _ in range(12):
            rows = []
            for i in range(41):
                s = sample(i, adjusted=10_000_000 + rng.randrange(-160, 160))
                a, b, w = s.best
                hi = b if i in (0, 5, 10, 28, 40) else a
                rows.append(replace(s, reads=((a, hi, w), *s.reads[1:])))
            actual = compare(record(rows))["blocks"][0]["pairs"]
            residuals = {h: [] for h in RATES}
            for corner in itertools.product((0, 1), repeat=5):
                chosen = dict(zip((0, 5, 10, 28, 40), corner))
                q = [s.best[chosen.get(i, 0)] for i, s in enumerate(rows)]
                for h in RATES:
                    step = 40 // h
                    movement = sum(rows[i].ratio * (q[i + step] - q[i]) for i in range(0, 40, step))
                    residuals[h].append(rows[-1].best[2] - rows[0].best[2] - movement)
            for h in RATES:
                signs = []
                for sign in (-1, 1):
                    v = [x + sign * y for x, y in zip(residuals[4], residuals[h])]
                    signs.append(
                        0 if min(v) == max(v) == 0 else 1 if min(v) > 0 else -1 if max(v) < 0 else None
                    )
                if 0 in signs:
                    expected = "equal"
                elif None in signs:
                    expected = "unresolved"
                else:
                    expected = "smaller" if signs[0] == signs[1] else "larger"
                self.assertEqual(actual[str(h)]["bracket"], expected)

    def test_followup_uses_both_arms_and_prefers_slowest_success(self):
        def arm(label):
            stats = {
                "4": dict(p95_abs_fs=10, peak_abs_fs=100),
                "10": dict(p95_abs_fs=9, peak_abs_fs=100),
                "20": dict(p95_abs_fs=8, peak_abs_fs=99),
                "40": dict(p95_abs_fs=7, peak_abs_fs=98),
            }
            return dict(label=label, scheduled=480, all_ac=True, coverage_ok=True, groups={"all": stats})

        desktop, loaded = arm("idle"), arm("loaded")
        self.assertEqual(select_rate(desktop, loaded)["candidate_hz"], 10)
        loaded["groups"]["all"]["10"]["p95_abs_fs"] = 10
        desktop["groups"]["all"]["20"]["peak_abs_fs"] = 101
        self.assertEqual(select_rate(desktop, loaded)["candidate_hz"], 40)
        loaded["groups"]["all"]["40"]["p95_abs_fs"] = 11
        self.assertIsNone(select_rate(desktop, loaded)["candidate_hz"])
        self.assertTrue(select_rate(desktop, loaded)["sufficient"])
        for key, value in (("all_ac", False), ("scheduled", 479), ("coverage_ok", False)):
            bad = select_rate(desktop, dict(loaded, **{key: value}))
            self.assertFalse(bad["sufficient"])
            self.assertIsNone(bad["candidate_hz"])
        with self.assertRaises(ValueError):
            select_rate(loaded, desktop)

    def test_known_change_same_endpoints_and_no_future_leakage(self):
        rows = [sample(i) for i in range(41)]
        report = compare(record(rows))
        scores = report["blocks"][0]["rates"]
        self.assertEqual(
            [scores[str(h)]["residual_fs"] for h in RATES],
            [10_000 * SCALE, 6_000 * SCALE, 2_000 * SCALE, 0],
        )
        self.assertTrue(report["blocks"][0]["rate_change"])
        self.assertEqual(report["groups"]["changed"]["40"]["midpoint_vs_4hz"]["smaller"], 1)
        self.assertIsNone(report["groups"]["unchanged"]["40"]["p95_abs_fs"])
        self.assertFalse(report["campaign_pass"])
        rows[-1] = replace(rows[-1], nominal=10_000_000)
        self.assertEqual(compare(record(rows))["blocks"][0]["rates"], scores)

    def test_omitted_native_gap_is_not_bridged_and_next_second_recovers(self):
        for kind in ("lost", "outage", "power", "clock_step", "late"):
            with self.subTest(kind=kind):
                rows = [sample(i) for i in range(81)]
                if kind == "lost":
                    del rows[9]
                elif kind == "outage":
                    rows[9] = sample(9, error=5)
                elif kind == "power":
                    rows[9] = sample(9, power="battery")
                elif kind == "clock_step":
                    rows[9] = sample(9, reads=tuple((a, b, w + 6_000_000) for a, b, w in rows[9].reads))
                else:
                    rows[9] = sample(9, available=rows[10].best[0])
                result = compare(record(rows, seconds=2))
                self.assertEqual(result["matched"], 1)
                self.assertFalse(result["coverage_ok"])
                self.assertTrue(result["blocks"][0]["reason"])
                self.assertNotIn("rates", result["blocks"][0])
                self.assertFalse(result["blocks"][1]["rate_change"])
                self.assertEqual(result["groups"]["unchanged"]["4"]["peak_abs_fs"], 0)

    def test_tail_missing_and_predeclared_coverage(self):
        rows = [sample(i) for i in range(40 * 20)]
        r = compare(record(rows, seconds=20))
        self.assertEqual((r["matched"], r["scheduled"], r["coverage_ok"]), (19, 20, True))
        self.assertEqual(r["excluded"], {"missing_slot": 1})
        self.assertFalse(compare(record(rows[1:], seconds=20))["coverage_ok"])

    def test_no_valid_blocks_has_no_numerical_evidence(self):
        r = compare(record([sample(0), sample(40)]))
        self.assertEqual(r["matched"], 0)
        self.assertIsNone(r["groups"]["all"]["4"]["median_abs_fs"])
        self.assertFalse(r["coverage_ok"])

    def test_design_rejections(self):
        rec = record([sample(i) for i in range(41)])
        for change in (
            {"reads": 1},
            {"period_ns": 50_000_000},
            {"policy": asdict(Policy(stale_ns=2 * NS))},
        ):
            with self.assertRaises(ValueError):
                compare(replace(rec, plan={**rec.plan, **change}))

    def test_nearest_rank_and_signs(self):
        rates = [{"residual_fs": -i, "low_fs": -i - 2, "high_fs": -i + 2} for i in range(1, 21)]
        stats = summarize(rates[::-1], rates)
        self.assertEqual((stats["median_abs_fs"], stats["p95_abs_fs"]), (10, 19))
        self.assertEqual((stats["peak_abs_fs"], stats["peak_bracket_fs"]), (20, 22))
        self.assertEqual(stats["excludes_zero"], 18)
        self.assertEqual(stats["rounded_vs_4hz"], {"smaller": 10, "equal": 0, "larger": 10})

    def test_fraction_oracle_at_true_read_bracket_extrema(self):
        rng = random.Random(703)
        for _ in range(12):
            rows = [sample(i, adjusted=10_000_000 + rng.randint(-500, 500)) for i in range(41)]
            rates = compare(record(rows))["blocks"][0]["rates"]
            for hz in RATES:
                seq = rows[:: 40 // hz]
                # residual = wall difference plus a linear form in the QPC readings
                f = [s.ratio for s in seq[:-1]]
                coeff = [f[0], *(y - x for x, y in zip(f, f[1:])), -f[-1]]
                wall = seq[-1].best[2] - seq[0].best[2]
                ends = []
                for high in (False, True):
                    exact = sum(c * s.best[int((c > 0) == high)] for c, s in zip(coeff, seq))
                    ends.append((wall + exact) * SCALE)
                result = rates[str(hz)]
                self.assertLessEqual(result["low_fs"], ends[0])
                self.assertGreaterEqual(result["high_fs"], ends[1])
                exact_mid = Fraction(sum(ends), 2)
                self.assertLessEqual(abs(exact_mid - result["residual_fs"]), hz / 2)
                self.assertLess(ends[0] - result["low_fs"], hz * 3)
                self.assertLess(result["high_fs"] - ends[1], hz * 3)

    def test_file_round_trip_no_overwrite_or_tampering(self):
        class Source:
            t = NS
            hz = 10_000_000

            def now(self):
                return self.t

            def sleep(self, delay):
                self.t += delay

            def sample(self, slot, count):
                obs = sample(slot)
                self.t = obs.available
                return obs

        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            src = root / "native"
            dst = root / "analysis.json"
            capture(src, Source(), seconds=1, period_ms=25, reads=7)
            self.assertEqual(compare(read(src))["matched"], 1)
            cmd = [sys.executable, "-B", "-m", "clock_observer.cadence", str(src), "--output", str(dst)]

            def run():
                return subprocess.run(
                    cmd, cwd=Path(__file__).resolve().parents[1], timeout=15, capture_output=True
                ).returncode

            self.assertEqual(run(), 0)
            data = dst.read_bytes()
            decoded = json.loads(data)
            self.assertEqual(check(src, decoded), 4)
            decoded["blocks"][0]["rates"]["40"]["high_fs"] -= 1_000_000
            with self.assertRaises(AssertionError):
                check(src, decoded)
            self.assertEqual(run(), 2)
            self.assertEqual(dst.read_bytes(), data)
            (src / "observations.jsonl").write_bytes(b"{}\n")
            cmd[-1] = str(root / "tampered.json")
            self.assertEqual(run(), 2)
            self.assertFalse(Path(cmd[-1]).exists())
