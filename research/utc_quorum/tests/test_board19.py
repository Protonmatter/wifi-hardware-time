"""Deterministic handoff wire controls, no devices or wall-clock dependence."""

from dataclasses import replace
import unittest
from clock_observer import board19 as b
from clock_observer.joint_replay import Event, windows
from clock_observer.joint_fit import Point
from clock_observer.validation18 import Stream


def session() -> Stream:
    return Stream(0, 31000000, (Event(500, Point(1, 50, 1234567, 543210)),))


def transcript(
    times: tuple[int, ...] = (100, 200, 300, 400, 500, 600, 700, 800, 900, 1000),
) -> str:
    s = session()
    p = s.events[0].p
    law = b.Law(200, 25, "simultaneous")
    assert law.advance(p)

    def at(i):
        return b.stamp(500, times[i])

    band = law.bound(at(5))
    stop = p.lo + b.ref.TTL
    expiry = at(5) + band.below(999 * b.ref.US * band.scale, stop - at(5))
    a = " ".join(
        map(
            str, ("A", 1, *times, at(5), at(9), "ok", 1, 1, 0, band.lo, band.hi, expiry)
        )
    )
    at_publish = law.bound(at(2))
    r = f"R 1 {times[2]} {at(2)} 1"
    counts = [
        at_publish.below((2 * goal - guard) * b.ref.US * at_publish.scale, stop - at(2))
        for goal in b.ref.CAPS
        for guard in (0, 1)
    ]
    body = " ".join(
        map(str, ("P", at(2), stop, at_publish.lo, at_publish.hi, 1, 1, *counts))
    )
    return a + "\n" + r + "\n" + body + "\n"


class Tests(unittest.TestCase):
    def test_unconfirmed(self):
        wire = transcript()
        denied = wire.splitlines()
        denied[0] = denied[0].partition(" ok ")[0] + " busy 1 1 0 0 0 0"
        report = b.evaluate(session(), [wire, "\n".join(denied) + "\n"])
        x = report["maxima"]
        self.assertGreater(x["publish"]["500"]["guard"], x["use"]["500"]["guard"])
        self.assertGreater(x["use"]["500"]["guard"], 0)
        self.assertEqual(x["confirmed"]["500"]["guard"], 0)

    def test_changed_reply(self):
        for i in range(1, 21):
            lines = transcript().splitlines()
            row = lines[0].split()
            row[i] = (
                "revoked"
                if i == 14
                else str(int(row[i]) + (50000 if 2 <= i <= 11 else 1))
            )
            lines[0] = " ".join(row)
            with self.subTest(i=i), self.assertRaises((ValueError, ArithmeticError)):
                b.evaluate(session(), ["\n".join(lines) + "\n"])

    def test_frame(self):
        w = transcript()
        for invalid in (
            w[:-1],
            w + w,
            w[1:],
            w.replace("R 1 ", "R 2 "),
            w.replace(" 100 ", " +100 "),
            w.replace("P ", "P 2 "),
            w + "\n",
        ):
            with self.assertRaises((ValueError, ArithmeticError)):
                b.evaluate(session(), [invalid])
        with self.assertRaises(ValueError):
            b.evaluate(session(), [])
        with self.assertRaises(ValueError):
            b.evaluate(session(), [w] * 4)

    def test_expiry(self):
        s = session()
        a = b.parse(s, transcript())[0][0]
        rows = windows(s.start, s.end, s.events)
        self.assertEqual(b.ticket(rows, replace(a, end=a.cutoff - 1), s.end)[0], "ok")
        self.assertEqual(b.ticket(rows, replace(a, end=a.cutoff), s.end)[0], "expired")
        self.assertEqual(b.ticket(rows, replace(a, event=a.cutoff), s.end)[0], "wide")
        self.assertEqual(b.ticket(rows, replace(a, event=30000001), s.end)[0], "stale")
        self.assertEqual(b.ticket(rows, replace(a, event=s.end), s.end)[0], "ended")

    def test_publication_maxima(self):
        vec = transcript((100, 200, 301, 400, 500, 600, 700, 800, 900, 2000))
        a = b.evaluate(session(), [transcript(), vec])
        c = b.evaluate(session(), [vec, transcript()])
        self.assertEqual(a["maxima"], c["maxima"])
        self.assertEqual(a["max_end_ns"]["max"], 2000)
        self.assertEqual(
            a["maxima"]["use"]["500"]["guard"],
            a["runs"][1]["coverage"]["use"]["500"]["guard"],
        )

    def test_supersession(self):
        s = Stream(0, 31000000, (*session().events, Event(511, None)))
        with self.assertRaisesRegex(ValueError, "overlap"):
            b.parse(s, transcript())

    def test_rounding(self):
        self.assertEqual(
            [b.stamp(100, n) for n in [0, 1, 99, 100, 101]], [101, 102, 102, 102, 103]
        )
        for c in (True, -1, 2**64):
            with self.assertRaises(ValueError):
                b.stamp(0, c)
        with self.assertRaises(ValueError):
            b.request(session(), True)
        with self.assertRaises(ValueError):
            b.stamp(b.ref.LIMIT, 1)

    def test_late_epoch(self):
        s = session()
        with self.assertRaisesRegex(ArithmeticError, "epoch"):
            b.evaluate(s, [transcript().replace(" ok 1 1 ", " ok 1 2 ")])
