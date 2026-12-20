"""Full-domain lead tests with literal enumeration and an independent native control."""

import random
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import cutoff23 as c
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.validation18 import Stream
from verification import cutoff23 as cli, study20


class SweepTests(unittest.TestCase):
    def test_literal_leads_with_gaps_and_contradictions(self):
        rng = random.Random(2323)
        for _ in range(170):
            n, lag = rng.randrange(5, 60), rng.randrange(2, 27)
            good, bad = [], []
            for start in range(1, n, 6):
                x, y = sorted(rng.sample(range(n + 1), 2))
                (good if rng.randrange(5) else bad).append(
                    c.Tile(x, y, start, min(start + 6, n))
                )
            result = c.sweep(good, bad, 0, n, lag, 3)
            self.assertEqual((result[0].start, result[-1].stop), (0, lag + 1))
            for lead in range(lag + 1):
                (row,) = [p for p in result if p.start <= lead < p.stop]
                times = [
                    sum(
                        any(
                            t.left <= x < t.right and t.begin <= x + lag - lead < t.end
                            for t in tiles
                        )
                        for x in range(n)
                    )
                    for tiles in (good, bad)
                ]
                events = sum(
                    any(
                        t.left <= x < t.right and t.begin <= x + lag - lead < t.end
                        for t in good
                    )
                    for x in range(0, n, 3)
                )
                self.assertEqual(row.at(lead), (times[0], events, times[1]))

    def test_exact_threshold_and_isolated_islands(self):
        spans = [
            c.Piece(0, 2, 198, 1, 199, 0, 0),
            c.Piece(2, 4, 199, 0, 198, 0, 0),
            c.Piece(4, 6, 199, -1, 200, 0, 0),
            c.Piece(6, 7, 199, 0, 199, 1, 0),
            c.Piece(7, 8, 199, 0, 199, 0, 0),
        ]
        self.assertEqual(c.passes(spans, 200, 200), [(1, 1), (4, 4), (7, 7)])
        self.assertEqual(c.intersect([(0, 8), (15, 20)], [(8, 15)]), [(8, 8), (15, 15)])

    def test_fixed_tail_and_positive_equality(self):
        stream = Stream(0, 12000000, (Event(4750000, Point(1, 1, 12, 1)),))
        job = c.ref.Job(stream)
        g, b = c.tiles(job)
        self.assertFalse(b)
        self.assertTrue(g)
        self.assertTrue(all(t.right <= 7000000 for t in g))
        self.assertEqual(g[0].begin, 5000001)
        self.assertEqual(c.count(g, 0, stream.end, c.LAG)[0], 6999999)
        self.assertEqual(c.count(g, 0, stream.end, 0)[0], 1999999)

    def test_empty_and_short_sessions(self):
        for length in (1, c.LAG, c.LAG + 1):
            s = Stream(0, length, (Event(0, None),))
            g, b = c.tiles(c.ref.Job(s))
            self.assertEqual((g, b), ([], []))
            self.assertEqual(c.count(g, 0, length, 0), (0, length))

    def test_validation_rejects_invalid_inputs(self):
        for args in [(5, 5, 3, 2), (0, 2, True, 1), (0, 20, 1, 0)]:
            with self.assertRaises(ValueError):
                c.sweep([], [], *args)
        with self.assertRaises(ValueError):
            c.Tile(0, 0, 1, 2)
        with self.assertRaises(ValueError):
            c.sweep([c.Tile(0, 2, 0, 3)], [], 0, 2, 1, 1)
        with self.assertRaises(ArithmeticError):
            c.sweep([c.Tile(0, 5, 0, 5)] * 2, [], 0, 5, 1, 1)

    def test_no_overwrite_or_partial_archive(self):
        with tempfile.TemporaryDirectory() as root:
            out = Path(root) / "existing"
            out.write_bytes(b"keep")
            for v in [out, out.with_suffix(".new")]:
                with (
                    patch("sys.argv", ["cutoff", "--output", str(v)]),
                    self.assertLogs(level="ERROR"),
                ):
                    self.assertEqual(cli.main(), 2)
            self.assertEqual(out.read_bytes(), b"keep")
            self.assertFalse(out.with_suffix(".new").exists())

    def test_large_counter_translation(self):
        s = study20.generated(True)
        shift = 1 << 55

        def move(p):
            return Point(p.lo + shift, p.hi + shift, p.tsf, p.soc)

        remote = Stream(
            s.start + shift,
            s.end + shift,
            tuple(
                Event(e.q + shift, None if e.p is None else move(e.p)) for e in s.events
            ),
        )
        self.assertEqual(c.profile(s), c.profile(remote))

    def test_withdrawal_tie(self):
        ctrl = cli.notice_controls()
        self.assertEqual(ctrl["at_cutoff"], "unsupported")
        self.assertEqual(ctrl["at_deadline"], "ok")
        self.assertEqual(ctrl["at_deadline_frozen"], "unsupported")
        self.assertEqual(ctrl["after_deadline_frozen"], "ok")

    def test_swapped_refusals(self):
        rows = [("unsupported", 0, 0), ("wide", 0, 0)]
        self.assertEqual(
            cli.transitions(rows, rows[::-1]),
            {"unsupported->wide": 1, "wide->unsupported": 1},
        )
        self.assertEqual(cli.transitions(rows, rows), {})
