"""Independent checks of delay tolerances and same-history selection."""

from __future__ import annotations

import random
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import readiness24 as r
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream
from verification import readiness24 as cli, study20


class ReadinessTests(unittest.TestCase):
    def test_equality_and_frozen_tail(self):
        # One anchor enters at the second tick. Delay equality is unavailable.
        s = Stream(0, r.HARD + 99, (Event(r.AS_OF - r.COST, Point(0, 0, 0, 1)),))
        f = r.geometry(s)
        self.assertEqual(f.counts(0), (98, 0))
        self.assertEqual(f.counts(96), (2, 0))
        self.assertEqual(f.counts(97), (1, 0))
        self.assertEqual(f.counts(98), (0, 0))
        self.assertEqual(f.gap(97), r.HARD)
        self.assertIsNone(f.last_passing())

    def test_clock_translation_and_last_tick(self):
        original = study20.generated(False)
        n = 2**54 + 7
        moved = Stream(
            n,
            original.end + n,
            tuple(
                Event(e.q + n, Point(e.p.lo + n, e.p.hi + n, e.p.tsf, e.p.soc))
                for e in original.events
                if e.p
            ),
        )
        a, b = r.geometry(original), r.geometry(moved)
        self.assertEqual(a.describe(), b.describe())
        self.assertEqual(a.counts(r.MAX_EXTRA), (0, 0))
        with self.assertRaises(ValueError):
            a.counts(True)

    def test_missing_nominal_contradiction_is_never_a_gain(self):
        s = Stream(
            0,
            30_000_000,
            (
                Event(5, Point(1, 2, 1, 1)),
                Event(4_600_000, Point(4_500_000, 4_500_100, 5_000_000, 2)),
            ),
        )
        result = r.geometry(s)
        self.assertGreater(result.conflicts, 0)
        self.assertGreater(result.maskable, 0)
        self.assertIsNone(result.last_passing())
        self.assertLessEqual(result.counts(500_000)[0], result.counts(0)[0])
        z = r.at(s, 100000, {2: 4_850_000})
        self.assertEqual(z["decision"], "hidden_conflict")

    def test_reset_and_strict_expiry(self):
        a = Event(10, Point(0, 1, 1, 1))
        s = Stream(0, 51_000_000, (a, Event(r.AS_OF + 1000, None)))
        self.assertEqual(r.geometry(s).counts(0), (999, 0))
        self.assertEqual(r.at(s, 1000, {})["decision"], "unserved")
        s = Stream(0, 51_000_000, (a,))
        self.assertEqual(r.at(s, r.TTL - r.AS_OF, {})["decision"], "unserved")

    def test_distinct_ready_subsets(self):
        # A delayed older positive can leave a newer one usable.
        s = Stream(
            0,
            20_000_000,
            (Event(2, Point(0, 1, 1, 1)), Event(500, Point(400, 401, 41, 2))),
        )
        z = r.at(s, 1000, {}, extra={1: 5_000_000})
        self.assertEqual(z["used"], [2])
        self.assertIn(z["decision"], ("same", "wider"))

    def test_first_loss_either_side_of_internal_gap(self):
        s = Stream(
            0,
            11_000_100,
            (
                Event(1, Point(0, 0, 0, 1)),
                Event(4_800_050, None),
                Event(6_000_000, Point(6_000_000, 6_000_000, 600_000, 2)),
            ),
        )
        f = r.geometry(s)
        self.assertEqual(f.counts(0), (150, 2))
        self.assertEqual(f.gap(0), 5999950)
        self.assertEqual(f.counts(4549999), (149, 1))
        self.assertEqual(f.counts(4550000), (147, 0))
        self.assertEqual(f.describe()["first_event_loss"], 4549999)

    def test_brute_grid_frozen_tail(self):
        rng = random.Random(124024)
        for _ in range(45):
            start = rng.randrange(100000)
            x = start + 50
            events = []
            for j in range(3):
                q = x + r.AS_OF - r.COST - rng.randrange(26, 60) + j * 40
                events.append(
                    Event(q, Point(start + j * 10, start + j * 10 + 2, 500 + j, 2))
                )
            s = Stream(start, start + r.HARD + 110, tuple(events))
            f = r.geometry(s)
            for cost in (0, 1, 2, 16, 26, 27, 49, 54, 60, 92, 200):
                expected = 0
                for t in range(start, start + 110):
                    if t < start + 2:
                        continue
                    points = [p for p in events if p.q + r.COST + cost < t + r.AS_OF]
                    expected += int(bool(points))
                self.assertEqual(f.counts(cost), (expected, 0))

    def test_nontrivial_threshold_and_disjoint_runs(self):
        f = r.Profile(0, 200 * r.GRID, (r.Band(0, 200 * r.GRID, 17),), 0, 0)
        self.assertEqual(f.last_passing(), 17 + r.GRID)
        self.assertEqual(f.last_passing("time"), 17 + r.GRID)
        self.assertEqual(f.last_passing("events"), 17 + r.GRID)
        self.assertEqual(f.counts(17 + r.GRID + 1)[1], 198)
        self.assertEqual(f.gap(17 + r.GRID), r.GRID)

    def test_independently_delayed_constraints_and_bad_latest_rule(self):
        # Q order differs from readiness order in the irregular trials.
        x = 5_000_000
        s = Stream(
            0,
            20_000_000,
            (
                Event(x + 100, Point(x - 10, x, x // 10, 1)),
                Event(9_100_000, Point(8_895_000, 8_900_000, 889750, 2)),
                Event(9_300_000, Point(9_000_000, 9_005_000, 900250, 3)),
            ),
        )
        lookup = r.Lookup(s)
        worst = lookup.at(x, {}, dict.fromkeys((1, 2, 3), 1_000_000))
        self.assertEqual(worst["used"], [1])
        rng = random.Random(5544)
        masks = set()
        for _ in range(250):
            v = lookup.at(x, {}, {k: rng.randint(0, 1_000_000) for k in (1, 2, 3)})
            masks.add(tuple(v["used"]))
            self.assertLessEqual(v["width_ps"], worst["width_ps"])
        self.assertEqual(masks, {(1,), (1, 2), (1, 3), (1, 2, 3)})
        # Deliberately wrong alternative. Choosing just the latest constraint
        # makes adding an observation widen this estimate.
        anchors = next(z.anchors for z in lookup.rows if z.start <= x < z.stop)
        newest = r.exact.interval(anchors[-1:], x, "intersection")
        assert newest is not None
        self.assertGreater(int((newest[1] - newest[0]) * r.exact.US), worst["width_ps"])

    def test_refuses_partial_inputs_and_unsafe_output(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out.json"
            for argv in (["--baseline", d], ["--simulate", "--startup", d]):
                with (
                    patch("sys.argv", ["test", "--output", str(p), *argv]),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(cli.main(), 2)
                self.assertFalse(p.exists())
            p.write_bytes(b"existing")
            with (
                patch("sys.argv", ["test", "--output", str(p), "--simulate"]),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(cli.main(), 2)
            self.assertEqual(p.read_bytes(), b"existing")

    def test_optional_workload_is_never_created_inside_an_input_folder(self):
        with tempfile.TemporaryDirectory() as d:
            source = Path(d) / "station"
            source.mkdir()
            target = source / "workload.json"
            argv = [
                "test",
                "--baseline",
                d,
                "--previous",
                d,
                "--output",
                str(target),
                "--startup",
                str(Path(d) / "a"),
                "--interior",
                str(Path(d) / "b"),
                "--station",
                *[str(source)] * 5,
            ]
            with (
                patch("sys.argv", argv),
                patch.object(cli.ca, "local", side_effect=lambda f: f),
                patch.object(cli, "pins", side_effect=AssertionError),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(cli.main(), 2)
            self.assertFalse(target.exists())
