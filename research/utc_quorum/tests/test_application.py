"""Independent application-clock admission, arithmetic and publication tests."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer import application as a
from verification import application_fixture as fixture

NS = 10**9
DOMAIN = a.Domain("session", "boot", 1, 10_000_000, "synthetic")
X = 400 * NS


def clock():
    return a.Clock(DOMAIN, fixture.ROSTER)


def trained():
    engine = clock()
    for j in range(33):
        x = X + (j - 32) * 5 * NS
        engine.advance(DOMAIN, j, x, fixture.packets(j, x))
    return engine


class Projection(unittest.TestCase):
    def test_pairwise_overlap_cannot_hide_an_impossible_trajectory(self):
        for gap in (False, True):
            engine = trained()
            s = engine.advance(
                DOMAIN, 33, X + NS, fixture.packets(33, X + NS, bias=250000)
            )
            self.assertNotEqual(s.state, "invalid")
            if gap:
                engine.advance(DOMAIN, 34, X + NS + 1000, ())
            s = engine.advance(
                DOMAIN,
                34 + int(gap),
                X + 2 * NS,
                fixture.packets(34, X + 2 * NS, bias=500000),
            )
            self.assertEqual(s.state, "invalid")

    def test_event_during_publication_cannot_see_future_state(self):
        e = trained()
        b = a.Board(DOMAIN)
        times = iter((X + 100, X + 300))
        b.publish(e.current, lambda: next(times))
        self.assertEqual(b.lookup(DOMAIN, X + 200).status, "unpublished")
        self.assertEqual(b.lookup(DOMAIN, X + 300).status, "tracking")

    def test_first_invalid_nanosecond(self):
        self.assertEqual(a.lifetime(135960, F(0)), 2640400001)
        for slope in (F(0), F(1, 50000), F(-1, 50000), F(-1, 10000)):
            d = a.lifetime(135960, slope)
            self.assertLessEqual(a.guard(135960, slope, d - 1), a.CAP)
            self.assertGreater(a.guard(135960, slope, d), a.CAP)
        self.assertEqual(a.lifetime(a.CAP + 1, F(0)), 0)

    def test_raw_facts_and_adverse_truth(self):
        e = trained()
        s = e.current
        self.assertEqual(s.rate, F(1, 50000))
        self.assertEqual(s.state, "tracking")
        for elapsed in (0, 1, 9999, 10000, s.expiry - X - 1):
            value = a.project(s, X + elapsed)
            truth = s.pieces[0][0] - a.growth(elapsed)
            self.assertGreaterEqual(value.radius, abs(value.offset - truth))
            self.assertLessEqual(value.radius, value.guard)
        self.assertLess(s.expiry - X, 3 * NS)

    def test_missing_never_refreshes(self):
        e = trained()
        prior = e.current
        s = e.advance(DOMAIN, 33, X + NS, ())
        self.assertEqual(s.state, "holdover")
        self.assertEqual(s.expiry, prior.expiry)
        self.assertEqual(s.anchor, prior.anchor)
        self.assertEqual(e.advance(DOMAIN, 34, X + 4 * NS, ()).state, "stale")

    def test_repeat_support_fails_closed(self):
        for corrupt in (
            "repeat",
            "late",
            "new_address",
            "different_boot",
            "unknown",
            "bool",
        ):
            e = trained()
            items = list(fixture.packets(33, X + 5 * NS))
            domain = DOMAIN
            if corrupt == "repeat":
                items = list(fixture.packets(32, X))
            if corrupt == "late":
                items[0] = replace(items[0], available=X + 5 * NS + 1)
            if corrupt == "new_address":
                items[0] = replace(items[0], address="192.0.2.124")
            if corrupt == "different_boot":
                domain = replace(DOMAIN, boot="other")
            if corrupt == "bool":
                items[1] = replace(items[1], stratum=True)
            with self.subTest(corrupt=corrupt), self.assertRaises(ValueError):
                e.advance(
                    domain,
                    33,
                    X + 5 * NS,
                    tuple(items),
                    continuous=corrupt != "unknown",
                )
            self.assertEqual(e.current.state, "invalid")

    def test_board_contention_replacement_expiry(self):
        e = trained()
        b = a.Board(DOMAIN)
        v = b.publish(e.current, lambda: X + 100)
        self.assertEqual(b.lookup(DOMAIN, X).status, "unpublished")
        with b.lock:
            self.assertEqual(b.lookup(DOMAIN, X + 200).status, "busy")
        r = b.lookup(DOMAIN, X + 200)
        self.assertEqual(r.status, "tracking")
        self.assertEqual(b.validate(r, v.snapshot.expiry), "expired")
        self.assertEqual(b.validate(r, X + 300), "ok")
        b.publish(e.advance(DOMAIN, 33, X + 1000, ()), lambda: X + 1100)
        self.assertEqual(b.validate(r, X + 1300), "replaced")
        b.revoke()
        self.assertEqual(b.lookup(DOMAIN, X + 1400).status, "revoked")
