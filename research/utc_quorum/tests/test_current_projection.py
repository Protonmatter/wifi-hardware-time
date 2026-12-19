"""Independent exhaustive checks of B14.11A time projection and expiration."""

from __future__ import annotations
from fractions import Fraction as F
import random
import unittest
from clock_observer import current_projection as cp


class ProjectionTests(unittest.TestCase):
    def test_signed_floor_sum(self):
        rng = random.Random(1101)
        for _ in range(800):
            n, m = rng.randrange(150), rng.randrange(1, 100)
            a, b = rng.randint(-1000, 1000), rng.randint(-(10**20), 10**20)
            self.assertEqual(
                cp.floor_sum(n, m, a, b), sum((a * i + b) // m for i in range(n))
            )

    def test_rounding_flicker_exact_over_every_tick(self):
        rng = random.Random(1102)
        saw_flicker = False
        for _ in range(120):
            begin = 10**14 + rng.randint(0, 1000)
            limit = rng.choice(cp.LIMITS)
            origin = rng.randrange(-(10**18), 10**18)
            width = limit * 2 * 10**6 - rng.randint(-2000, 1_005_000)
            b = cp.Band(origin - 99980 * begin, origin + width - 100020 * begin)
            end = begin + 300
            exact = []
            guard = mid = 0
            for t in range(begin, end):
                lo, hi = b.values(t)
                nearest = (lo + hi + 10**6) // 2_000_000
                radius = max(hi - nearest * 10**6, nearest * 10**6 - lo)
                self.assertEqual(b.integer_radius(t), radius)
                exact.append(int(radius < limit * 10**6))
                mid += int(hi - lo < 2 * limit * 10**6)
                guard += int(hi - lo + 10**6 < 2 * limit * 10**6)
            saw_flicker |= any(a < c for a, c in zip(exact, exact[1:]))
            self.assertEqual(cp.support(b, begin, end, limit), (mid, sum(exact), guard))
        self.assertTrue(saw_flicker)

    def test_strict_equality_at_target(self):
        self.assertEqual(cp.support(cp.Band(-(10**8), 10**8), 0, 1, 100), (0, 0, 0))
        self.assertEqual(
            cp.support(cp.Band(1 - 10**8, 10**8 - 1), 0, 1, 100), (1, 1, 0)
        )
        # An open interval of length exactly one may include no integer.
        self.assertEqual(
            cp.support(cp.Band(-99 * 10**6, 100 * 10**6), 0, 1, 100), (1, 0, 0)
        )
        self.assertEqual(
            cp.support(cp.Band(-99 * 10**6 + 1, 100 * 10**6 + 1), 0, 1, 100), (1, 1, 0)
        )
        with self.assertRaises(ValueError):
            cp.support(cp.Band(3, 1), 0, 1, 100)

    def test_single_anchor_formula_and_integer_placement(self):
        x = cp.Anchor(10**12, 10**12 + 2111, 10**15)
        for width in [None, 0, 10000, 25000, 50000]:
            band = x.band(width)
            t = x.upper + 34567
            p = F(x.upper - x.lower, 20) if width is None else F(width, 1000)
            age = F(2 * t - x.lower - x.upper, 20)
            self.assertEqual(
                F(band.width(t), 2_000_000), F(51, 2) + p + age * F(200, 10**6)
            )
            self.assertEqual(band.width(t + 100000) - band.width(t), 4_000_000)
        with self.assertRaises(ValueError):
            x.band(200000)

    def test_explicit_no_jump_witness_histories(self):
        # Backtrack endpoint times to give two feasible center paths,
        # then compare their current predictions with the full envelope.
        xs = [
            cp.Anchor(10000000 * i, 10000000 * i + 3000, 10**15 + i * 1_000_030)
            for i in range(12)
        ]
        prefix = [cp.Witness.first(xs[0])]
        band = xs[0].band()
        for x in xs[1:]:
            prefix.append(prefix[-1].extend(x))
            band = band.merge(x)
        end = xs[-1].upper + 50000
        actual = []
        for v, rate in ((prefix[-1].end, 99980), (prefix[-1].start, 100020)):
            chosen = [v]
            for j in range(len(xs) - 2, -1, -1):
                difference = F(xs[j + 1].tsf - xs[j].tsf) * 10**6
                t = max(prefix[j].start, chosen[-1] - difference / 99980)
                self.assertLessEqual(
                    t, min(prefix[j].end, chosen[-1] - difference / 100020)
                )
                chosen.append(t)
            times = list(reversed(chosen))
            for j, (t, x) in enumerate(zip(times, xs, strict=True)):
                self.assertTrue(x.lower <= t <= x.upper)
                if j:
                    slope = (x.tsf - xs[j - 1].tsf) * 10**6 / (t - times[j - 1])
                    self.assertTrue(99980 <= slope <= 100020)
            actual.append(xs[-1].tsf * 10**6 + 500000 + (end - v) * rate)
        self.assertEqual(tuple(actual), prefix[-1].extremes(end))
        self.assertEqual(actual[1] - actual[0] + 51_000_000, band.width(end))

    def test_mutating_future_cannot_change_an_earlier_answer(self):
        a = cp.Update(1200, cp.Anchor(2, 1050, 300))
        b = cp.Update(11200, cp.Anchor(10002, 11050, 1300))
        for suffix in ([b], [cp.Update(11000, None)], []):
            spans, _ = cp.sweep(0, 20000, [a, *suffix])
            self.assertEqual(spans[0].band.values(5000), a.sample.band().values(5000))
        with self.assertRaises(ValueError):
            cp.Update(1049, a.sample)
        with self.assertRaises(ValueError):
            cp.sweep(0, 20000, [b, a])
        with self.assertRaises(ValueError):
            cp.sweep(0, 20000, [a, cp.Update(1600, cp.Anchor(1001, 1550, 300))])

    def test_session_start_expiry_revocation_and_tail(self):
        a = cp.Update(200, cp.Anchor(100, 120, 2000))
        b = cp.Update(1700, cp.Anchor(1600, 1650, 2150))
        result = cp.evaluate(0, 3000, [a, cp.Update(500, None), b], 1000)
        self.assertEqual((result["exposed"], result["unavailable"]), (1200, 1800))
        self.assertEqual(result["thresholds"]["100"]["midpoint"], 1200)
        result = cp.evaluate(0, 3000, [a, b], 1000)
        self.assertEqual(result["exposed"], 1800)
        self.assertEqual(result["expiries"], 2)
        empty = cp.evaluate(0, 3000, [a], 100)
        self.assertEqual(empty["exposed"], 0)
        self.assertEqual(empty["expired_on_arrival"], 1)

    def test_unavailable_or_indeterminate_are_not_impossible(self):
        u = cp.Update(1000, cp.Anchor(1, 1000, 1))
        r = cp.evaluate(0, 3000, [u])
        self.assertEqual(r["unavailable"], 1000)
        self.assertEqual(r["thresholds"]["100"]["impossible_no_jump"], 0)
        # Strictly after a capture window a signed step may extend a
        # feasible history. A simultaneous step is not claimed at closure.
        e = cp.Update(1600, cp.Anchor(1, 1600, 100))
        s = cp.evaluate(0, 1650, [e])["thresholds"]["100"]
        self.assertEqual(
            (s["impossible_no_jump"], s["impossible_one_future_step"], s["unresolved"]),
            (0, 49, 1),
        )

    def test_expiry_is_not_a_capture_order_reset(self):
        a = cp.Update(9, cp.Anchor(1, 9, 20))
        b = cp.Update(11, cp.Anchor(8, 10, 21))
        with self.assertRaises(ValueError):
            cp.sweep(1, 100, [a, b], 10)
        spans, stats = cp.sweep(1, 100, [a], 10)
        self.assertEqual((spans[0].stop, stats["expiries"]), (11, 1))
        early = cp.Update(9, cp.Anchor(7, 9, 20, 1))
        self.assertEqual(cp.sweep(1, 100, [early], 10)[0][0].stop, 11)
        self.assertEqual(cp.sweep(1, 11, [early], 10)[1]["expiries"], 0)

    def test_incompatible_anchor_latches_and_reset_restores(self):
        a = cp.Update(120, cp.Anchor(110, 120, 3000))
        b = cp.Update(10120, cp.Anchor(10110, 10120, 16000))
        c = cp.Update(20120, cp.Anchor(20110, 20120, 17000))
        spans, stats = cp.sweep(0, 22000, [a, b, c])
        self.assertEqual((stats["conflicts"], len(spans)), (1, 1))
        spans, stats = cp.sweep(0, 22000, [a, b, cp.Update(19000, None), c])
        self.assertEqual(len(spans), 2)
        self.assertNotEqual(spans[0].epoch, spans[-1].epoch)

    def test_witness_can_fail_while_jump_model_is_valid(self):
        first = cp.Update(5, cp.Anchor(0, 5, 1000))
        second = cp.Update(10005, cp.Anchor(10000, 10005, 2010))
        s = cp.evaluate(0, 15000, [first, second])
        self.assertEqual((s["conflicts"], s["witness_losses"]), (0, 1))
        self.assertEqual(s["witness_ticks"], 10000)
