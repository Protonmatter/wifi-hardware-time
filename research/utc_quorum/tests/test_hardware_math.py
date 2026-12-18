"""Design-only reference budgets. No timing calls."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer import hardware as h
from clock_observer.model import NS


def terms(source=50_000, bias=0):
    return {
        "source": dict(radius_ns=source, residual_bias_ns=bias),
        "transfer": dict(radius_ns=0, residual_bias_ns=0),
        "calibration": dict(radius_ns=0, residual_bias_ns=0),
    }


DOMAIN = h.Domain("source", "timer", 1)
EVENT = (10, 11)
A = h.Mark(DOMAIN, "server-tx", 1, 9, NS, True)
B = h.Mark(DOMAIN, "server-rx", 2, 12, NS + 100_000, True)
LEFT = replace(A, kind="cross", stamp=1_001)
RIGHT = replace(B, kind="cross", stamp=101_001)
PULSE = h.Latch(DOMAIN, 1_000, NS + 1_000, "input", True)


class Designs(unittest.TestCase):
    def test_two_transactions_inclusive_and_odd(self):
        r = h.enclose(EVENT, A, B, terms())
        self.assertEqual((r.source, r.radius, r.fits), (50_000, 100_000, True))
        z = h.enclose(EVENT, A, replace(B, stamp=B.stamp + 1), terms())
        self.assertEqual((z.association, z.radius, z.fits), (50_001, 100_001, False))

    def test_distinct_source_and_route_caps_no_bias_cancellation(self):
        t = terms(50_000, -1)
        t["transfer"]["residual_bias_ns"] = 1
        z = h.enclose(EVENT, A, replace(B, stamp=A.stamp + 2), t)
        self.assertEqual((z.source, z.radius, z.fits), (50_001, 50_003, False))
        for bad in ({}, terms(True), terms(-1), terms(99, False)):
            with self.assertRaises(ValueError):
                h.enclose(EVENT, A, B, bad)

    def test_fresh_direct_and_invalid_brackets(self):
        a, b = replace(A, kind="device"), replace(B, kind="device")
        self.assertTrue(h.enclose(EVENT, a, b, terms()).fits)
        for key, value in (
            ("domain", replace(DOMAIN, epoch=2)),
            ("domain", replace(DOMAIN, counter="other")),
            ("domain", replace(DOMAIN, source="other")),
            ("fresh", False),
            ("fresh", 1),
            ("boundary", 11),
            ("sequence", 1),
            ("sequence", False),
            ("stamp", A.stamp),
            ("stamp", 1.5),
            ("kind", "arrival"),
            ("kind", "server-rx"),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                h.enclose(EVENT, a, replace(b, **{key: value}), terms())
        for event in (
            (9, 10),
            (11, 10),
            (10, True),
            (10, 11, 1000),
            (10,),
            {0: 10, 1: 11},
            (),
        ):
            with self.assertRaises(ValueError):
                h.enclose(event, A, B, terms())
        for x, y in ((A, replace(B, sequence=1)), (B, A), (LEFT, RIGHT)):
            with self.assertRaises(ValueError):
                h.enclose(EVENT, x, y, terms())

    def test_full_hardware_aperture_tick_rate_and_rounding(self):
        z = h.latched(EVENT, LEFT, RIGHT, PULSE, F(1), 0, terms())
        self.assertEqual((z.association, z.holdover, z.radius), (50_000, 1, 100_001))
        self.assertFalse(z.fits)
        z = h.latched(EVENT, LEFT, RIGHT, PULSE, F(1), 1, terms(49_998))
        self.assertEqual((z.radius, z.fits), (100_000, True))
        z = h.latched(
            EVENT,
            LEFT,
            RIGHT,
            replace(PULSE, next_tick=3 * NS + 1000),
            F(1, 3),
            1,
            terms(10_000),
        )
        self.assertEqual((z.association, z.holdover), (16_667, 1))

    def test_reject_wrong_edge_or_epoch_and_stale_cross(self):
        for latch in (
            replace(PULSE, domain=replace(DOMAIN, counter="alt")),
            replace(PULSE, tick=1_002),
            replace(PULSE, next_tick=RIGHT.stamp),
            replace(PULSE, next_tick=2 * NS + PULSE.tick),
            replace(PULSE, direction="output"),
            replace(PULSE, locked=False),
            replace(PULSE, locked=1),
        ):
            with self.assertRaises(ValueError):
                h.latched(EVENT, LEFT, RIGHT, latch, F(1), 1, terms())
        for left in (A, replace(LEFT, fresh=False), replace(LEFT, boundary=10)):
            with self.assertRaises(ValueError):
                h.latched(EVENT, left, RIGHT, PULSE, F(1), 0, terms())

    def test_two_independent_margins_and_noninteger_elapsed_growth(self):
        self.assertEqual(h.margins(5 * NS, 5000, 5000, 0, 390_000), (0, 0))
        self.assertEqual(h.margins(5 * NS, 5000, 5001, 0, 390_000), (-1, 0))
        self.assertEqual(h.margins(5 * NS + 1, 5000, 5001, 0, 390_000), (0, -1))
        for sign in (1, -1):
            self.assertEqual(
                h.margins(120 * NS, 100_000, 100_000, sign * 40_000, 160_000), (0, 0)
            )
            self.assertEqual(
                h.margins(120 * NS, 100_000, 100_000, sign * 40_001, 160_001), (-1, -1)
            )
        for i, bad in enumerate((0, True, -1, False, 1.5)):
            args = [NS, 1, 1, 0, 1]
            args[i] = bad
            with self.assertRaises(ValueError):
                h.margins(*args)
