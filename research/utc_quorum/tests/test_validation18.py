"""Strict differential and provenance checks, no real time or network."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import unittest

from clock_observer import validation18 as v
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from verification import study18 as s


def single(q=100, start=0, stop=100000000):
    return v.Stream(start, stop, (Event(q, Point(start, 1, 1000, 500)),))


class ValidationTests(unittest.TestCase):
    def test_supersession_and_ties(self):
        for stream, ready, reason in [
            (single(v.TTL), [v.TTL], "stale"),
            (single(), [v.TTL], "expired"),
            (single(stop=200), [200], "ended"),
            (
                v.Stream(0, 300, (single().events[0], Event(150, None))),
                [150, 150],
                "superseded",
            ),
        ]:
            report = v.verify(stream, v.PRIMARY, ready, [[] for _ in ready])
            self.assertEqual(report[reason], 1)
            self.assertEqual(report["revocations"], len(ready) - 1)
            self.assertEqual(
                sum(report[k] for k in ("stale", "expired", "ended", "superseded")), 1
            )

    def test_queue(self):
        stream = v.Stream(
            0, 10000, (Event(1, None), Event(3, None), Event(4, None), Event(100, None))
        )
        self.assertEqual(v.charge(stream, [100, 101, 0, 99]), [3, 6, 7, 102])
        for vec in ([1, 0, True, 2], [1, -1, 10, 1], [1, 2, 3], [1, 2, 3, 2**64]):
            with self.assertRaises(ValueError):
                v.charge(stream, vec)
        self.assertEqual(
            v.summary(range(1, 101)), dict(p50=50, p95=95, p99=99, max=100)
        )
        self.assertEqual(v.summary([30, 10]), dict(p50=10, p95=30, p99=30, max=30))

    def test_wire_identity(self):
        self.assertEqual(v.parse(single(), "R 1 0 100 0\n"), ([0], [100], [[]]))
        for bad in (
            "",
            "R 1 0 100 0",
            "R 1 0 99 0\n",
            "R 01 0 100 0\n",
            "R 2 0 100 0\n",
            "R 1 0 100 18\n",
            "R 1 0 100 0\n\n",
        ):
            with self.assertRaises(ValueError):
                v.parse(single(), bad)
        with self.assertRaises(ArithmeticError):
            v.verify(single(), v.PRIMARY, [v.TTL], [["P invented"]])

    def test_stale_lines_or_spurious_endpoint(self):
        stream = single()
        for wire in ("R 1 0 101 0\n", "R 1 1 100 0\n", "R 1 0 100 1\nP 100 123 0 0\n"):
            with (
                patch.object(s.native, "invoke", return_value=wire),
                self.assertRaises(ArithmeticError),
            ):
                s.fixed(Path("."), stream, v.PRIMARY, [100])

    def test_stream_limits(self):
        for t in [
            Event(1, Point(0, 0, 0, 0)),
            Event(v.LIMIT - 3, Point(v.LIMIT - 5, v.LIMIT - 4, 1, 2)),
        ]:
            with self.assertRaises(ValueError):
                v.Stream(0, v.LIMIT, (t,))
        with self.assertRaises(ValueError):
            v.request(single(), v.PRIMARY, [False])

    def test_cost_provenance(self):
        metadata = dict(inputs=["q"], image="id")
        ledger = dict(**metadata, passes=[[[1]], [[2]], [[0]]])
        s.validate(ledger, metadata, [single()])
        for k, val in [
            ("inputs", ["r"]),
            ("extra", 3),
            ("image", "other"),
            ("passes", [[[0]]] * 2),
            ("passes", [[[True]]] * 3),
            ("passes", [[[1, 2]]] * 3),
        ]:
            other = deepcopy(ledger)
            other[k] = val
            with self.assertRaises(ValueError):
                s.validate(other, metadata, [single()])

    def test_no_overwrite(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(s.native, "build", side_effect=AssertionError),
        ):
            f = Path(tmp) / "output.json"
            for args in [
                ["--simulate", "--station", *(["f"] * 5)],
                ["--replay-costs", "missing"],
                [
                    "--record-costs",
                    str(f),
                    "--station",
                    *(["f"] * 5),
                    "--baseline",
                    "no",
                ],
            ]:
                with (
                    self.assertLogs(level="ERROR"),
                    patch("sys.argv", ["test", *args, "--output", str(f)]),
                ):
                    self.assertEqual(s.main(), 2)
            self.assertFalse(f.exists())
            f.write_bytes(b"original")
            with (
                self.assertLogs(level="ERROR"),
                patch("sys.argv", ["test", "--simulate", "--output", str(f)]),
            ):
                self.assertEqual(s.main(), 2)
            self.assertEqual(f.read_bytes(), b"original")

    def test_changed_inputs(self):
        with (
            patch.object(s.ca, "digest", return_value="a" * 64),
            self.assertRaises(ValueError),
        ):
            s.loaded(Path("never"), "b" * 64)

    def test_deterministic_earlier_tie(self):
        # An exactly zero-width intermediate bracket belongs to both adjacent pairs.
        events = [
            Event(
                k * 10000380 + 100,
                Point(k * 10000380, k * 10000380, k * 1000038, k * 1000000),
            )
            for k in (0, 2, 3)
        ]
        from clock_observer import lag18 as lag

        t = events[1].p.lo
        fit = lag._Replay(
            events, [e.q for e in events], v.windows(0, 50000000, events), 25
        )
        self.assertEqual(fit.query(t, t + 15000000), "expired")
        self.assertIsNotNone(lag._interval(events[1].p, events[2].p, t, 25))
