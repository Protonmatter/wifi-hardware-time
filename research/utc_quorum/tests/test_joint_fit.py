"""Full-history rational oracle, independent of the projected integer solver."""

from fractions import Fraction as F
import random
import unittest

from clock_observer.joint_fit import Fit, Point, Policy, Envelope


def oracle(rows: list[Point], policy: Policy, centers: bool, q: int):
    # Distances bound target minus source, in ordinary host microseconds.
    n = 1 + 2 * len(rows)
    dist = [[F(0 if i == j else 10**60) for j in range(n)] for i in range(n)]

    def edge(i, j, w):
        dist[i][j] = min(dist[i][j], w)

    slow = 1 - F(policy.rate, 10**6)
    fast = 1 + F(policy.rate, 10**6)
    for i, p in enumerate(rows):
        x = 2 * i + 1
        for v in (x, x + 1):
            edge(0, v, F(p.hi, 10))
            edge(v, 0, F(-p.lo, 10))
        if policy.skew_ns is not None:
            a, b = policy.skew_ns
            edge(x, x + 1, F(b, 1000))
            edge(x + 1, x, F(-a, 1000))
        for k, old in enumerate(rows[:i]):
            u = 2 * k + 1
            dt, ds = p.tsf - old.tsf, p.soc - old.soc
            jt, js = (0, 0) if centers else (26, 1)
            edge(u, x, (dt + jt) / slow)
            edge(x, u, -(dt - jt) / fast)
            edge(u + 1, x + 1, F(policy.soc_ps[1] * (ds + js), 10**6))
            edge(x + 1, u + 1, F(-policy.soc_ps[0] * (ds - js), 10**6))
    for k in range(n):
        for i in range(n):
            for j in range(n):
                edge(i, j, dist[i][k] + dist[k][j])
    if any(dist[i][i] < 0 for i in range(n)):
        return None
    slack_low, h = (F(1, 2), F(1, 2)) if centers else (F(-25), F(26))
    lo = max(
        p.tsf + slack_low + slow * (F(q, 10) - dist[0][2 * i + 1])
        for i, p in enumerate(rows)
    )
    hi = min(
        p.tsf + h + fast * (F(q, 10) + dist[2 * i + 1][0]) for i, p in enumerate(rows)
    )
    return lo * 10**6, hi * 10**6


class JointTests(unittest.TestCase):
    def test_direct_every_prefix(self):
        gen = random.Random(20261219)
        good = bad = 0
        for i in range(78):
            policy = Policy(
                gen.choice((0, 33, 100, 200, 999)),
                gen.choice((None, (0, 0), (-1250, 2300), (-4000, -1000), (1500, 1500))),
                gen.choice(((999800, 1000200), (1000037, 1000039))),
            )
            t = 10000
            data = []
            for j in range(5):
                t += gen.randrange(200, 1200)
                d = gen.randrange(0, 8) if i % 3 else 0
                data.append(
                    Point(
                        10 * t - gen.randint(1, 80),
                        10 * t + gen.randint(1, 80),
                        t + gen.randint(-d, d),
                        t + gen.randint(-d, d),
                    )
                )
            for centers in (True, False):
                model = Fit(policy, centers=centers)
                for j, p in enumerate(data, 1):
                    q = p.hi + gen.randint(1, 12000)
                    expected = oracle(data[:j], policy, centers, q)
                    self.assertEqual(model.advance(p), expected is not None)
                    if expected is None:
                        bad += 1
                        with self.assertRaises(ValueError):
                            model.bound(q)
                        break
                    good += 1
                    v = model.bound(q)
                    self.assertEqual((F(v.lo, v.scale), F(v.hi, v.scale)), expected)
        self.assertGreater(good, 300)
        self.assertGreater(bad, 40)

    def test_three_points_nonadjacent_conflict(self):
        # SoC times 0,11,22 µs vs words 0,10,20. Adjacent tests spend the same bin twice.
        rows = [Point(i * 110, i * 110, 11 * i, 10 * i) for i in range(3)]
        law = Policy(0, (0, 0), (1000000, 1000000))
        for j in [0, 1]:
            f = Fit(law)
            self.assertTrue(all(f.advance(x) for x in rows[j : j + 2]))
        f = Fit(law)
        self.assertEqual([f.advance(x) for x in rows], [True, True, False])
        with self.assertRaises(ValueError):
            f.advance(Point(330, 330, 33, 30))

    def test_centers_do_not_decide_full_model(self):
        law = Policy(0, (0, 0), (1000000, 1000000))
        for center in (True, False):
            f = Fit(law, centers=center)
            self.assertTrue(f.advance(Point(0, 0, 0, 0)))
            self.assertEqual(f.advance(Point(110, 110, 11, 10)), not center)

    def test_up_to_uint64_and_shift(self):
        U = 2**64 - 1000000
        for k in [0, U]:
            fit = Fit(Policy(0, (0, 0), (1000000, 1000000)), centers=True)
            for t in (100, 2300, 4500):
                self.assertTrue(
                    fit.advance(Point(k + t, k + t + 2050, k + t // 10, k + t // 10))
                )
            v = fit.bound(k + 7000)
            self.assertEqual(F(v.hi - v.lo, v.scale), 205_000_000)
            self.assertEqual(F(v.hi, v.scale), (k + 700) * 10**6 + 500000)

    def test_skew_sign(self):
        for sign in (1, -1):
            f = Fit(
                Policy(0, (sign * 3000, sign * 3000), (1000000, 1000000)), centers=True
            )
            self.assertTrue(f.advance(Point(0, 100, 0, 0)))
            v = f.bound(200)
            self.assertEqual(F(v.lo, v.scale), (135 if sign > 0 else 105) * 100000)
            self.assertEqual(F(v.hi, v.scale), (205 if sign > 0 else 175) * 100000)

    def test_relaxation_and_zero_skew(self):
        bands = []
        for cap in ((0, 0), (-1000, 1000), (-5000, 5000), None):
            f = Fit(Policy(200, cap))
            self.assertTrue(f.advance(Point(1000, 1200, 0, 0)))
            self.assertTrue(f.advance(Point(10001100, 10001300, 999900, 999962)))
            bands.append(f.bound(10001500))
        for a, b in zip(bands, bands[1:]):
            self.assertTrue(b.lo <= a.lo <= a.hi <= b.hi)
        self.assertLess(bands[0].hi - bands[0].lo, bands[-1].hi - bands[-1].lo)

    def test_reject_invalid_model(self):
        for args in [
            (True,),
            (-1,),
            (10**6,),
            (1, (1, -1)),
            (1, (False, 0)),
            (1, None, (0, 1)),
            (1, None, (22, 21)),
        ]:
            with self.assertRaises(ValueError):
                Policy(*args)
        for args in [(1, 0, 0, 1), (0, 1, True, 0), (0, 1, 2**64, 1), (0, 1, 0, -1)]:
            with self.assertRaises(ValueError):
                Point(*args)

    def test_order_and_empty(self):
        for p in [Point(1, 3, 3, 4), Point(5, 6, 2, 4), Point(5, 6, 4, 1)]:
            f = Fit(Policy())
            with self.assertRaises(ValueError):
                f.bound(3)
            f.advance(Point(0, 2, 2, 2))
            with self.assertRaises(ValueError):
                f.bound(1)
            with self.assertRaises(ValueError):
                f.advance(p)

    def test_rounding_strict(self):
        gen = random.Random(87)
        for _ in range(300):
            scale = gen.randint(1, 10000)
            g = gen.choice((0, 1, 100, 19999, 20000)) * scale
            limit = 100 * 10**6 * scale
            left = gen.randint(-(10**14), 10**14)
            right = left + 2 * limit - gen.randint(-20000, 3000000) * scale
            ticks = gen.randint(1, 72)
            v = Envelope(left, right, scale, g)
            ref = [0, 0, 0]
            for i in range(ticks):
                lo = left + i * (100000 * scale - g)
                hi = right + i * (100000 * scale + g)
                unit = 10**6 * scale
                integer = (lo + hi + unit) // (2 * unit) * unit
                ref[0] += hi - lo < 2 * limit
                ref[1] += max(integer - lo, hi - integer) < limit
                ref[2] += hi - lo + unit < 2 * limit
            self.assertEqual(v.counts(100, ticks), tuple(ref))
        self.assertEqual(Envelope(0, 200000000, 1, 0).counts(100, 7), (0, 0, 0))
        self.assertEqual(Envelope(0, 199000000, 1, 0).counts(100, 7), (7, 6, 0))
        self.assertEqual(Envelope(0, 199999999, 1, 0).counts(100, 0), (0, 0, 0))
