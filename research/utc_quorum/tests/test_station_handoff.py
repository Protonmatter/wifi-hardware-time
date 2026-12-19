"""Exact station handoff controls. No device or application clock."""

from dataclasses import replace
from fractions import Fraction
from itertools import permutations
import random
import unittest

from clock_observer import station_handoff as h


def fixture():
    def e(k, t, *values):
        return h.Event(k, t, 11, 1, *values)

    return (
        e(h.BEGIN, 1000, 4294967313, 7, 42, 20001000),
        e(h.TERMINAL, 1800, 1, 1, 1, 1),
        e(h.REPORT, 2000, 55000, 4294967313, 42, 0),
        e(h.SOC, 2100, 53000, 1200, 1600, 0),
        e(h.DELAY, 2200, 2000, -4000, 4000, 1000),
        e(h.MARK, 2300),
        e(h.GATE, 2400, h.REQUIRED, 7, 10000000, 0),
        e(h.READ, 2500, 7, h.CURRENT, 42, 0),
    )


def trace(i, **kw):
    data = list(fixture())
    data[i] = replace(data[i], **kw)
    return tuple(data)


class Handoff(unittest.TestCase):
    def test_known_placement_and_cost(self):
        self.assertEqual(
            h.decide(fixture()), h.Result("control", False, 140000, 25000, 252635000)
        )
        self.assertEqual(h.decide(trace(4, c=4001)).reason, "placement")
        self.assertEqual(h.decide(trace(4, b=-4001)).reason, "placement")
        self.assertEqual(h.decide(trace(4, b=500, c=500)).center_ns, 140500)
        self.assertEqual(h.decide(trace(4, b=-500, c=-500)).center_ns, 139500)

    def test_archive_cannot_accept_forged_evidence(self):
        self.assertEqual(
            h.decide(fixture(), archive=True), h.Result("unqualified", False)
        )
        self.assertEqual(h.decide(trace(6, a=0), archive=True).reason, "late")

    def test_terminal_ownership_independent_of_outcome(self):
        p = fixture()
        cancel = h.Event(h.CANCEL, 1200, 11, 1)
        self.assertEqual(h.decide([p[0], cancel]), h.Result("cancel", True))
        self.assertEqual(h.decide([p[0], cancel, p[1]]), h.Result("cancel", False))
        for bad in [
            replace(p[1], seq=2),
            replace(p[1], epoch=3),
            replace(p[1], at=1001),
            replace(p[1], a=0),
        ]:
            self.assertEqual(h.decide([p[0], cancel, bad]), h.Result("cancel", True))
        self.assertEqual(h.decide(trace(1, a=2)), h.Result("terminal", False))
        self.assertEqual(h.decide(trace(1, a=0)), h.Result("terminal", True))
        self.assertEqual(h.decide(p[:1]), h.Result("incomplete", True))

    def test_source_domain_and_full_token(self):
        for i, kw in [
            (0, dict(a=0)),
            (3, dict(d=1)),
            (6, dict(d=1)),
            (2, dict(b=17)),
            (2, dict(c=43)),
            (2, dict(epoch=12)),
            (5, dict(seq=2)),
            (4, dict(a=2001)),
            (7, dict(c=43)),
        ]:
            self.assertNotEqual(h.decide(trace(i, **kw)).reason, "control")
        self.assertEqual(h.decide(trace(2, b=17)).reason, "identity")

    def test_every_proof_is_mandatory(self):
        for flag in h.PROOFS.values():
            self.assertEqual(h.decide(trace(6, a=h.REQUIRED ^ flag)).reason, "proof")
        for field in "bcd":
            self.assertEqual(h.decide(trace(1, **{field: 0})).reason, "terminal")
        for flag in (1, 2, 4, 8):
            self.assertNotEqual(
                h.decide(trace(7, b=h.CURRENT ^ flag)).reason, "control"
            )

    def test_expiry_replacement_and_strict_limit(self):
        for i, kw in [
            (0, dict(d=2500)),
            (6, dict(c=2500)),
            (6, dict(c=2400)),
            (7, dict(a=6)),
            (6, dict(b=4)),
        ]:
            self.assertNotEqual(h.decide(trace(i, **kw)).reason, "control")
        self.assertEqual(h.decide(trace(6, c=2501)).reason, "control")
        tick = 1400 + 2474750
        self.assertEqual(h.decide(trace(7, at=tick - 1)).reason, "control")
        self.assertEqual(h.decide(trace(7, at=tick)).reason, "budget")

    def test_invalid_brackets_and_stale_samples(self):
        for i, kw in [
            (3, dict(b=1000)),
            (3, dict(c=2100)),
            (3, dict(b=1601)),
            (4, dict(b=-19000)),
            (4, dict(c=39000)),
            (4, dict(d=-1)),
            (4, dict(b=4010)),
        ]:
            self.assertNotEqual(h.decide(trace(i, **kw)).reason, "control")

    def test_branch_permutations_and_ties(self):
        t = fixture()
        good = 0
        for order in permutations(t[1:6]):
            events = (t[0], *(replace(e, at=2200) for e in order), *t[6:])
            good += h.decide(events).reason == "control"
        # R,S,D and terminal,mark may interleave freely at an equal tick.
        self.assertEqual(good, 10)

    def test_revoke_after_gate_and_duplicate(self):
        p = fixture()
        for k in (h.LOSS, h.RESET, h.CANCEL):
            self.assertNotEqual(
                h.decide((*p[:7], h.Event(k, 2400, 11, 1), p[7])).reason, "control"
            )
        for i in range(len(p)):
            v = (*p[:i], p[i], *p[i:])
            self.assertNotEqual(h.decide(v).reason, "control")
            self.assertNotEqual(h.decide(p[:i] + p[i + 1 :]).reason, "control")

    def test_processing_mark_does_not_replace_delay(self):
        t = fixture()
        v = (*t[:4], replace(t[5], at=2150), t[4], *t[6:])
        self.assertEqual(h.decide(v).reason, "control")
        self.assertNotEqual(h.decide(v[:5] + v[6:]).reason, "control")
        self.assertNotEqual(h.decide(trace(3, at=1999)).reason, "control")

    def test_overflow_and_unknown_input(self):
        t = fixture()
        self.assertEqual(h.decide(t * 3), h.Result("overflow", True))
        self.assertEqual(h.decide(t[2:3]).reason, "orphan")
        for v in [(), trace(2, at=True), trace(3, b=1 << 62), trace(4, kind=99)]:
            with self.assertRaises(ValueError):
                h.decide(v)

    def test_odd_interval_uses_the_farther_endpoint(self):
        result = h.decide(trace(4, c=3999))
        self.assertEqual(result, h.Result("control", False, 139999, 25000, 252635001))

    def test_rational_oracle(self):
        rng = random.Random(147)
        for _ in range(3000):
            low = rng.randint(-12000, 0)
            high = rng.randint(0, 12000)
            extra = rng.randint(0, 1500)
            p = list(trace(4, b=low, c=high, d=extra))
            p[-1] = replace(p[-1], at=rng.randint(2500, 3200000))
            left = 120000 + low - extra
            right = 160000 + high + extra
            middle = (left + right) // 2
            half = max(middle - left, right - middle)
            # The symmetric hull of an odd width extends one ns below left.
            bound = 25500 + half + Fraction(p[-1].at * 100 - (middle - half), 5000)
            ans = h.decide(p)
            if half > 25000 or bound >= 100000:
                self.assertNotEqual(ans.reason, "control")
                self.assertEqual(ans.center_ns, 0)
            else:
                self.assertEqual(
                    (ans.center_ns, ans.placement_ns, ans.radius_units),
                    (middle, half, bound * 5000),
                )
