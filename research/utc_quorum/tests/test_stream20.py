"""B14.20A. Exact, scheduled action and transcript controls."""

from __future__ import annotations

from dataclasses import replace
import unittest
from clock_observer import stream20 as audit
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.progression import Law
from clock_observer.validation18 import Stream


def small() -> audit.Job:
    return audit.Job(
        Stream(0, 20000, (Event(500, Point(1, 50, 1001, 1005)),)), 1, 2000000, 0, 0
    )


def sample() -> list[str]:
    law = Law(200, 25, "simultaneous")
    assert law.advance(Point(1, 50, 1001, 1005))
    body = ["P 1 50000 51000 51500 52000 53000 54000 1 ok"]
    for i in range(3):
        due = i * 2000000 // 3
        e = due + 60000
        value = law.bound((e + 300 + 99) // 100 + 1)
        body.append(
            f"A {i} 0 {due} {e} {e+100} {e+200} {e+300} {e+400} {e+500} ok 1 1 0 20000 {value.lo} {value.hi}"
        )
    return body + [f"F {i} 1 1999999" for i in range(3)]


def run_wire(body: list[str], job: audit.Job | None = None) -> dict:
    return audit.evaluate(job or small(), "\n".join(body) + "\n")


class Transcript(unittest.TestCase):
    def test_positive(self):
        d = run_wire(sample())
        self.assertEqual(d["credited"], 3)
        self.assertEqual(d["span"], 3)
        self.assertEqual(d["readers"][0]["gap_ns"], 1939500)
        self.assertEqual(d["ns"]["scheduled_to_finish"]["p95"], 60500)

    def test_malformed(self):
        b = sample()
        for v in (
            b[:-1],
            b + b,
            [*b, ""],
            b[1:],
            b[:2] + b[1:],
            b[:1] + b[2:],
            b[:2] + [b[3], b[2]] + b[4:],
        ):
            with self.assertRaises((ArithmeticError, ValueError)):
                run_wire(v)

    def test_semantics(self):
        for i, j, bad in (
            (0, 1, "2"),
            (0, 2, "50001"),
            (0, 6, "20000"),
            (0, 8, "2"),
            (0, 9, "revoked"),
            (1, 3, "1"),
            (1, 4, "50000"),
            (1, 5, "61000"),
            (1, 7, "60401"),
            (1, 8, "61000"),
            (1, 9, "60399"),
            (1, 10, "busy"),
            (1, 10, "unknown"),
            (1, 11, "2"),
            (1, 12, "0"),
            (1, 13, "1"),
            (1, 14, "19999"),
            (1, 15, "-10"),
            (1, 16, "0"),
            (1, 1, "+0"),
            (2, 2, "1"),
            (4, 2, "0"),
            (4, 3, "1"),
            (6, 1, "1"),
        ):
            body = sample()
            fields = body[i].split()
            fields[j] = bad
            body[i] = " ".join(fields)
            with (
                self.subTest(i=i, j=j),
                self.assertRaises((ArithmeticError, ValueError)),
            ):
                run_wire(body)

    def test_rejection_and_unserved_slots_stay_in_denominator(self):
        b = sample()
        b[1] = b[1].partition(" ok ")[0] + " replaced 0 0 0 0 0 0"
        del b[2]
        b[4] = "F 1 0 2000100"
        d = run_wire(b)
        self.assertEqual((d["scheduled"], d["missed"], d["credited"]), (3, 1, 1))
        self.assertEqual(d["readers"][1]["gap_ns"], 2000000)
        self.assertEqual(d["readers"][1]["longest_lost"], 1)
        b[4] = "F 1 0 1900000"
        with self.assertRaises(ValueError):
            run_wire(b)

    def test_old_live_answer_at_delayed_nominal_replacement(self):
        b = sample()
        s = small().stream
        job = replace(small(), stream=Stream(0, s.end, s.events + (Event(6000, None),)))
        b.insert(1, "P 2 600000 1900000 1910000 1920000 1930000 1940000 0 revoked")
        d = run_wire(b, job)
        self.assertEqual((d["credited"], d["nominal_obsolete"]), (1, 2))
        b[1] = "P 2 600000 600000 611000 612000 613000 614000 0 revoked"
        with self.assertRaises(ArithmeticError):
            run_wire(b, job)

    def test_near_end_and_tied_expiry(self):
        b = sample()
        b[3] = b[3].replace("1393733 1393833", "1999800 2000000")
        b[6] = "F 2 1 2001000"
        self.assertEqual(run_wire(b)["credited"], 2)
        b[3] = b[3].replace("1999800", "1999900")
        with self.assertRaises(ArithmeticError):
            run_wire(b)

    def test_span_is_distinct(self):
        b = sample()
        b[1] = b[1].replace("60400 60500", "1300000 1300100")
        d = run_wire(b)
        self.assertEqual((d["credited"], d["span"]), (3, 2))

    def test_bounds(self):
        for args in (dict(speed=True), dict(period=1), dict(policy=2), dict(stall=1)):
            with self.assertRaises(ValueError):
                replace(small(), **args)
        self.assertEqual(small().tick(0), 1)
        self.assertEqual(small().tick(101), 3)
        self.assertEqual(replace(small(), speed=200).tick(101), 203)
