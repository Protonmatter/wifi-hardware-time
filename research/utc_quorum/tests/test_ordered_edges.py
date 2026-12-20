"""Independent endpoint enumeration, evidence identity and transfer failures."""

from dataclasses import replace
from itertools import product
from fractions import Fraction
import unittest

from clock_observer import ordered_edges as e
from clock_observer import short_protocol as sp


class IntervalTests(unittest.TestCase):
    def test_shared_bin_endpoint_oracle(self):
        for a, b, da, db in product(
            ("first", "last", "either"), ("first", "last", "either"), range(5), range(5)
        ):

            def points(s, d, kind):
                for k in range(d + 1):
                    for sign in (
                        [1] if kind == "first" else [-1] if kind == "last" else [-1, 1]
                    ):
                        for frac in [0, 1]:
                            yield s + sign * k + frac

            x = list(points(100, da, a))
            y = list(points(500, db, b))
            oracle = [(j - i) * r for i in x for j in y for r in [1000037, 1000039]]
            self.assertEqual(
                e.travel(e.coordinates(100, da, a), e.coordinates(500, db, b)),
                (min(oracle), max(oracle)),
            )

    def test_zero_count_shared_not_generic(self):
        x = e.coordinates(2, 0, "either")
        self.assertEqual(x, (2, 3))
        self.assertEqual(e.duration(50, 0, "either"), e.duration(50, 7, "same"))
        self.assertGreater(
            e.duration(50, 0, "signed")[1], e.duration(50, 0, "either")[1]
        )

    def test_time_skew_and_counts(self):
        base = e.duration(100, 0, "same")
        for mode, factor in (
            ("first", 3),
            ("last", 3),
            ("either", 6),
            ("one_way", 4),
            ("signed", 8),
        ):
            lower, upper = e.duration(100, 3, mode)
            self.assertEqual(upper - base[1], factor * 1000039)
            self.assertEqual(
                base[0] - lower,
                factor * (1000039 if mode in ("one_way", "signed") else 1000037),
            )

    def test_unavailable_or_invalid(self):
        for args in (
            (1, 3, "last"),
            (2**64 - 1, 1, "first"),
            (True, 0, "first"),
            (100, -1, "last"),
            (900, 1, "raw"),
        ):
            with self.assertRaises(ValueError):
                e.coordinates(*args)
        for left, right in [((1, 3), (2, 5)), ((4, 2), (8, 9)), ((0, 1), (2, False))]:
            with self.assertRaises(ValueError):
                e.travel(left, right)

    def test_asymmetric_valuation(self):
        t = (1000, 1050)
        self.assertEqual(e.project(t, (10, 60), (1030, 2000)), (1030, 1110))
        self.assertEqual(e.project(t, (10, 60), (1000, 1010)), (1010, 1010))
        with self.assertRaises(ValueError):
            e.project(t, (10, 60), (998, 1009))
        self.assertTrue(e.accurate((100, 100 + 50_000_000 - 2)))
        self.assertTrue(
            e.accurate((100, 100 + 50_000_000 - 1))
        )  # exact midpoint, half-ps
        self.assertFalse(e.accurate((100, 100 + 50_000_000)))
        self.assertFalse(e.accurate((100, 100 + 49_000_000), 100))
        self.assertTrue(e.accurate((0, 49_999_998), 24_999_999))
        self.assertFalse(e.accurate((0, 49_999_999), 24_999_999))

    def test_asymmetric_read_transfer(self):
        self.assertEqual(e.duration(1000, 3, "first", True), (999 * e.A, 1004 * e.B))
        self.assertEqual(e.duration(1000, 3, "last", True), (996 * e.A, 1001 * e.B))
        self.assertEqual(
            e.duration(1000, 3, "one_way", True), (999 * e.A, 1001 * e.B + 4 * e.B)
        )

    def test_reference_order(self):
        a, b, s = 1123, 1149, 3500
        for k in (Fraction(1000037), Fraction(2000075, 2), Fraction(1000039)):
            for f, g, h in product((0, 1), repeat=3):
                lower = int(k * (a + f)) - 7
                upper = int(k * (b + g)) + 7
                lo, hi = e.opposed(lower, upper, a, b, (s, s + 1))
                self.assertLessEqual(lo, k * (s + h))
                self.assertGreaterEqual(hi, k * (s + h))

    def test_impossible_causal_edge(self):
        for args in [
            (1, 1, 2, 9, (50, 51)),
            (2, 4, 9, 2, (50, 51)),
            (1, 20_000_000, 2, 9, (8, 9)),
        ]:
            with self.assertRaises(ValueError):
                e.opposed(*args)


class ProofTests(unittest.TestCase):
    def setUp(self):
        self.records = e.fixtures()
        self.a, self.b = self.records[:2]

    def test_realistic_series(self):
        self.assertEqual(len(e.admit(self.records, e.EXPECTED)), len(self.records))
        self.assertEqual(
            e.admit(self.records[:2], e.EXPECTED), e.admit(self.records, e.EXPECTED)[:2]
        )

    def test_changing_domain(self):
        for name in vars(e.EXPECTED):
            val = getattr(e.EXPECTED, name)
            changed = replace(e.EXPECTED, **{name: val + 1})
            with self.subTest(name=name), self.assertRaises(ValueError):
                e.admit([self.a, replace(self.b, domain=changed)], e.EXPECTED)
            with self.assertRaises(ValueError):
                replace(e.EXPECTED, **{name: True})

    def test_flags_and_missing(self):
        for i in range(len(sp.PROOFS)):
            bad = replace(self.b.word, flags=sp.REQUIRED ^ (1 << i))
            with self.assertRaises(ValueError):
                e.admit([self.a, replace(self.b, word=bad)], e.EXPECTED)
        for bad in [
            [],
            self.records[1:],
            self.records[::2],
            [self.a, self.a],
            [self.b, self.a],
            self.records[:-1],
        ]:
            with self.assertRaises(ValueError):
                e.admit(bad, e.EXPECTED, expected_count=len(self.records))

    def test_event_identity_and_latch(self):
        for attr, v in [
            ("s1", self.b.word.s2 + 1),
            ("s2", self.b.word.s1 + 4),
            ("tsf", 0),
            ("scope", replace(self.b.word.scope, bank=2)),
            ("echo", 1),
            ("sequence", True),
            ("version", 2),
            ("lo", 0),
            ("verified", self.b.word.lo + 3 * e.HZ),
        ]:
            with self.subTest(attr=attr), self.assertRaises(ValueError):
                e.admit(
                    [self.a, replace(self.b, word=replace(self.b.word, **{attr: v}))],
                    e.EXPECTED,
                )
        for bad in [
            replace(self.b, original=self.a.original),
            replace(self.b, original=True),
            replace(self.b, commit=self.b.word.hi - 1),
            replace(self.b, commit=self.b.word.received + 1),
        ]:
            with self.assertRaises(ValueError):
                e.admit([self.a, bad], e.EXPECTED)

    def test_counterfeit_echo(self):
        old = replace(self.a.word, sequence=1, echo=10001)
        with self.assertRaises(ValueError):
            e.admit([self.a, replace(self.a, word=old)], e.EXPECTED)

    def test_tie_availability(self):
        a, b, target = e.reference_fixture()
        self.assertLess(
            e.paired(a, b, target, e.EXPECTED, b.verified)[0],
            e.paired(a, b, target, e.EXPECTED, b.verified)[1],
        )
        for when in [b.verified - 1, a.stamp + 5 * e.HZ]:
            with self.assertRaises(ValueError):
                e.paired(a, b, target, e.EXPECTED, when)
        for k, v in (
            ("plane", False),
            ("owner", False),
            ("independent", False),
            ("bounded", False),
            ("fresh", False),
            ("event", a.event),
            ("received", b.verified + 1),
            ("domain", replace(b.domain, clock=4)),
        ):
            with self.subTest(field=k), self.assertRaises(ValueError):
                e.paired(a, replace(b, **{k: v}), target, e.EXPECTED, b.verified)

    def test_all_earlier_brackets_and_both_readings(self):
        for shift in (60, 25):
            moved = []
            for i, r in enumerate(self.records):
                drift = shift * i
                changes = {
                    k: getattr(r.word, k) + drift
                    for k in ("lo", "hi", "received", "verified")
                }
                moved.append(
                    replace(r, word=replace(r.word, **changes), commit=r.commit + drift)
                )
            if shift == 25:
                self.assertEqual(len(e.admit(moved[:2], e.EXPECTED)), 2)
            with self.assertRaises(ValueError):
                e.admit(moved, e.EXPECTED)

    def test_all_host_edges(self):
        a, b, t = e.reference_fixture()
        for x, y in (
            (replace(a, received=a.stamp, verified=a.stamp), b),
            (a, replace(b, stamp=t.word.lo - 720)),
            (replace(a, stamp=t.word.lo - 950), b),
        ):
            with self.subTest(variant=(x, y)), self.assertRaises(ValueError):
                e.paired(x, y, t, e.EXPECTED, b.verified)

    def test_counterexample(self):
        cases = e.controls()
        self.assertEqual(cases["common_shift_ps"], 140_000_000)
        self.assertFalse(cases["qualified"])
        self.assertEqual(cases["accepted"], 5)
