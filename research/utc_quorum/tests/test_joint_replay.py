"""Prefix-only station estimates, design and adversarial controls."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from clock_observer import joint_replay as jr, joint_challenge as ch
from clock_observer.joint_fit import Fit, Point, Policy
from clock_observer.current_projection import HZ
from verification import joint_study as cli


def stream(n=6):
    return [
        jr.Event(
            5000 + i * HZ, Point(100 + i * HZ, 2600 + i * HZ, 1_000_000 * i, 999962 * i)
        )
        for i in range(n)
    ]


class ReplayTests(unittest.TestCase):
    def test_revoke_and_expiration(self):
        a, b = stream(2)
        rows = jr.windows(0, 5 * HZ, [a, jr.Event(5100, None), b])
        self.assertEqual([p.epoch for p in rows], [1, 2])
        self.assertEqual([p.stop for p in rows], [5100, 4 * HZ + 100])
        v = jr.coverage(rows, 0, 5 * HZ, Policy())
        self.assertEqual(v["exposed"], 100 + 3 * HZ - 4900)
        self.assertEqual(v["thresholds"]["100"]["longest_miss"], 5 * HZ)
        self.assertEqual(v["thresholds"]["1000"]["midpoint"], v["exposed"])
        self.assertEqual(v["thresholds"]["1000"]["longest_miss"], HZ + 5000 - 5100)
        self.assertEqual(v["thresholds"]["100"]["excluded"], v["exposed"])

    def test_expiry_exact_and_stale(self):
        a, b = stream(2)
        self.assertEqual(jr.windows(0, HZ, [a], 4900), [])
        v = jr.windows(0, 3 * HZ, [a, b], HZ + 4900)
        self.assertEqual(v[0].stop, b.q)
        self.assertEqual(v[1].epoch, 2)
        self.assertEqual(jr.windows(0, 2 * HZ, [replace(a, q=HZ + 100)], HZ), [])

    def test_late_and_thin(self):
        v = stream(4)
        x = jr.Event(2 * HZ, None)
        self.assertEqual(jr.thin([*v[:2], x, *v[2:]]), [v[0], x, v[2]])

    def test_ordering_and_invalid(self):
        a, b = stream(2)
        for rows in (
            [b, a],
            [a, a],
            [a, replace(b, q=2 * HZ)],
            [a, jr.Event(HZ, Point(1, 2, 1, 1))],
        ):
            with self.assertRaises(ValueError):
                jr.windows(0, 2 * HZ, rows)
        with self.assertRaises(ValueError):
            jr.Event(5, Point(3, 9, 4, 4))
        with self.assertRaises(ValueError):
            jr.windows(0, HZ, [a], True)

    def test_suffix_blind(self):
        seq = stream(5)
        a = jr.windows(0, seq[3].q, seq[:3])
        b = jr.windows(0, 6 * HZ, [*seq[:3], jr.Event(seq[3].q, None), seq[4]])
        self.assertEqual(a, b[:3])
        self.assertEqual(
            jr.coverage(a, 0, a[-1].stop, Policy()),
            jr.coverage(b[:3], 0, a[-1].stop, Policy()),
        )

    def test_conflict_excludes_whole_cell(self):
        a, b = stream(2)
        bad = jr.Event(b.q, Point(HZ + 100, HZ + 2600, 1_001_000, 999962))
        rows = jr.windows(0, 3 * HZ, [a, bad])
        v = jr.coverage(rows, 0, 3 * HZ, Policy())
        self.assertEqual(v["conflict"], 2)
        self.assertNotIn("thresholds", v)

    def test_unresolved_without_centers(self):
        rows = jr.windows(
            0,
            1000,
            [jr.Event(1, Point(0, 0, 0, 0)), jr.Event(111, Point(110, 110, 11, 10))],
        )
        v = jr.coverage(rows, 0, 1000, Policy(0, (0, 0), (1000000, 1000000)))
        self.assertIsNone(v["conflict"])
        self.assertEqual(v["witness_ticks"], 110)
        self.assertEqual(v["thresholds"]["100"]["midpoint"], 999)

    def test_empty(self):
        v = jr.coverage([], 10, 100, Policy())
        self.assertEqual(v["unavailable"], 90)
        self.assertEqual(v["thresholds"]["100"]["longest_miss"], 90)

    def test_search_boundaries(self):
        self.assertEqual(jr.first_true(20, lambda x: x >= 7), 7)
        self.assertEqual(jr.first_true(20, lambda x: True), 0)
        self.assertIsNone(jr.first_true(20, lambda x: False))
        rows = jr.windows(0, 6 * HZ, stream())
        self.assertEqual(jr.minimum_rate(rows, (0, 0)), 0)
        self.assertEqual(jr.first_conflict(rows, Policy()), None)

    def test_budget_and_cadence(self):
        self.assertEqual(jr.budget(25, 0, 200), 2475000)
        self.assertEqual(jr.budget(75, 0, 200), 0)
        self.assertEqual(jr.budget(0, 0, 200), 3725000)
        self.assertEqual(jr.budget(25, 5, 200), 2225000)
        self.assertEqual(jr.cadence(25, 5, 0, 200), 475000)
        self.assertEqual(jr.cadence(25, 5, 1, 200), 0)

    def test_transfer_age(self):
        rows = jr.windows(0, 6 * HZ, stream())
        every = jr.ties(rows, 25, 5, 0)
        once = jr.ties(rows, 25, 5, None)
        self.assertGreater(every, once)
        self.assertEqual(every, 6 * (2225000 - 4900))
        self.assertEqual(jr.ties(rows[:1], 25, 5, None), 2225000 - 4900)
        self.assertEqual(jr.ties(rows, 25, 5, 1), every)

    def test_planted_history_and_continuations(self):
        v = cli.controls()
        self.assertGreaterEqual(v["contained"], 1000)
        self.assertEqual(v["separation_ps"], 400000000)
        self.assertEqual(v["translation_ps"], 205000000)
        self.assertFalse(v["qualified"])

    def test_injection_sign_and_transfer_control(self):
        rows = jr.windows(0, 6 * HZ, stream())
        rows = [replace(w, p=replace(w.p, hi=w.p.lo + 500)) for w in rows]
        v = ch.profile(rows)
        self.assertEqual(v["injections"]["tested"], 1)
        self.assertGreater(v["horizons"]["3"]["substituted_empty"], 0)
        self.assertEqual(v["horizons"]["3"]["soc"]["count"], 6)
        self.assertEqual(v["prediction"]["3"]["count"], 2)
        self.assertEqual(v["prediction"]["3"]["max_ppb"], 0)
        self.assertIsNone(v["prediction"]["10"]["max_ppb"])

    def test_no_reuse_of_newest_tag(self):
        rows = jr.windows(0, 6 * HZ, stream())
        c = ch.predict(rows, 3)
        last = rows[-1]
        changed = [*rows[:-1], replace(last, p=replace(last.p, tsf=last.p.tsf + 200))]
        v = ch.predict(changed, 3)
        self.assertEqual(c["centers_digest"], v["centers_digest"])
        self.assertGreater(v["max_ppb"], 100000)

    def test_cli_refusals(self):
        from unittest.mock import patch

        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "controls.json"
            for args in (
                ["--simulate", "--wht", tmp],
                ["--station", *[tmp] * 5],
                ["--wht", tmp, "--station", *[tmp] * 5],
            ):
                with (
                    patch("sys.argv", ["test", *args, "--output", str(out)]),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(cli.main(), 2)
                self.assertFalse(out.exists())
            out.write_bytes(b"preserve")
            with (
                patch("sys.argv", ["test", "--simulate", "--output", str(out)]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(cli.main(), 2)
            self.assertEqual(out.read_bytes(), b"preserve")

    def test_retrospective_matches_whole_refit(self):
        for gap in [0, 1]:
            seq = stream(10)
            if gap:
                seq[4] = jr.Event(seq[4].q, None)
            rows = jr.windows(0, 10 * HZ, seq)
            # Force a narrow future constraint. Keep the planted history.
            rows = [
                replace(
                    w,
                    p=replace(
                        w.p,
                        soc=w.p.soc + 500,
                        hi=w.p.lo + (10 if i in (1, 6) else 2500),
                    ),
                )
                for i, w in enumerate(rows)
            ]
            result = ch.retrospective(rows)
            for sign, key in ((-1, "negative"), (1, "positive")):
                before = after = 0
                for i, w in enumerate(rows):
                    full = Fit(Policy(), centers=True)
                    for j, other in enumerate(rows):
                        if other.epoch != w.epoch:
                            continue
                        p = other.p
                        if i == j:
                            p = replace(p, soc=p.soc + sign * 100)
                        if not full.advance(p):
                            break
                        if i == j:
                            before += 1
                    else:
                        after += 1
                self.assertEqual(before, result[key]["at_receipt"])
                self.assertEqual(after, result[key]["full"])
                if sign < 0:
                    self.assertGreater(before, after)
                else:
                    self.assertEqual(before, after)

    def test_transfer_against_all_earlier(self):
        rows = jr.windows(0, 10 * HZ, stream(10))
        rows = [
            replace(w, p=replace(w.p, lo=w.p.lo + 11 * i, hi=w.p.hi - 3 * i))
            for i, w in enumerate(rows)
        ]
        for duration in (1, 3, 5):
            widths = []
            for i, w in enumerate(rows):
                earlier = [a for a in rows[:i] if w.q - a.q <= duration * HZ]
                lo = max(
                    [w.p.lo * 100000]
                    + [
                        a.p.lo * 100000 + (w.p.soc - a.p.soc - 1) * 1000037
                        for a in earlier
                    ]
                )
                hi = min(
                    [w.p.hi * 100000]
                    + [
                        a.p.hi * 100000 + (w.p.soc - a.p.soc + 1) * 1000039
                        for a in earlier
                    ]
                )
                widths.append(hi - lo)
            result, bad = ch.transfer(rows, duration, "soc")
            self.assertEqual(bad, 0)
            self.assertEqual(
                ch.summary(widths), {k: result[k] for k in ch.summary(widths)}
            )

    def test_exhaustive_rate_threshold(self):
        rows = jr.windows(0, 6 * HZ, stream())
        rows = [
            replace(w, p=replace(w.p, tsf=w.p.tsf + i * 55)) for i, w in enumerate(rows)
        ]
        f = jr.minimum_rate(rows, (0, 0))
        self.assertEqual(
            f, next(r for r in range(201) if jr.first_conflict(rows, Policy(r)) is None)
        )
        self.assertGreater(f, 40)

    def test_simple_transfer_matches_both_edges(self):
        rows = jr.windows(0, 6 * HZ, stream())
        self.assertEqual(ch.crosscheck(rows), 24)
        with self.assertRaises(ValueError):
            ch.crosscheck(
                [rows[0], replace(rows[1], p=replace(rows[1].p, tsf=1000800))]
            )

    def test_exactly_one_epoch_allows_translation(self):
        rows = jr.windows(0, 6 * HZ, stream())
        shifted = [replace(w, p=replace(w.p, soc=w.p.soc + 100)) for w in rows]
        self.assertEqual(
            jr.coverage(rows, 0, 6 * HZ, Policy()),
            jr.coverage(shifted, 0, 6 * HZ, Policy()),
        )

    def test_snapshot_provenance(self):
        report = cli.run()
        self.assertFalse(
            report["qualified"]
            or report["acquisition_authorized"]
            or report["publication_authorized"]
        )
        self.assertIsNone(report["sessions"])
        self.assertIsNone(report["utc_error_ns"])
        self.assertEqual(len(report["cadence"]), 60)
        with self.assertRaises(ValueError):
            cli.run(Path("."), None)
