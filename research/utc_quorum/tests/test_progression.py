"""Small independent dense graphs and direct all-pairs enumeration."""

from fractions import Fraction as F
import itertools
import random
import unittest

from clock_observer.joint_fit import Point
from clock_observer import progression as p


def oracle(rows, r, j, mode):
    # Unscaled rational graph with separate vertices for the measured instants.
    n = len(rows) * 2 + 1
    d = [[F(0) if i == k else F(10**50) for i in range(n)] for k in range(n)]

    def edge(i, k, t):
        d[i][k] = min(d[i][k], t)

    for i, b in enumerate(rows):
        k = i * 2 + 1
        for v in (k, k + 1):
            edge(0, v, b.hi * 100000)
            edge(v, 0, -b.lo * 100000)
        if mode != "host":
            s = 10000000 if mode == "skew10" else 0
            edge(k, k + 1, s)
            edge(k + 1, k, s)
        for a, x in enumerate(rows[:i]):
            v = 2 * a + 1
            t = b.tsf - x.tsf
            edge(v, k, F((t + 1 + j) * 10**12, 1000000 - r))
            edge(k, v, -F((t - 1 - j) * 10**12, 1000000 + r))
            if mode != "host":
                ds = b.soc - x.soc
                g = 7 if mode == "either3" else 1
                edge(v + 1, k + 1, (ds + g) * 1000039)
                edge(k + 1, v + 1, -(ds - g) * 1000037)
    for k in range(n):
        for i in range(n):
            for v in range(n):
                d[i][v] = min(d[i][v], d[i][k] + d[k][v])
    return all(d[i][i] >= 0 for i in range(n))


def series(seed):
    rnd = random.Random(seed)
    output = []
    host = soc = 0
    for _ in range(6):
        ds = rnd.choice([998700, 1999924, 60000000, 59997720, 80000000])
        host += round(ds * 10.00038)
        soc += ds
        output.append(
            Point(host - 150, host + 180, host // 10 + rnd.randrange(-95, 96), soc)
        )
    return output


def direct(rows, r, m):
    dp = [0] * len(rows)
    groups = {k: [] for k in p.GROUPS}
    for i, b in enumerate(rows):
        for a, x in enumerate(rows[:i]):
            lo = (b.lo - x.hi) * 100000
            hi = (b.hi - x.lo) * 100000
            kind = (
                "short"
                if hi <= 2 * 10**12
                else "long"
                if lo >= 60 * 10**12
                else "middle"
                if lo > 2 * 10**12 and hi < 60 * 10**12
                else "straddle"
            )
            if m != "host":
                n = b.soc - x.soc
                k = 7 if m == "either3" else 1
                g = 20000000 if m == "skew10" else 0
                lo = max(lo, (n - k) * 1000037 - g)
                hi = min(hi, (n + k) * 1000039 + g)
            need = max(
                F(0),
                b.tsf - x.tsf - 1 - F(hi * (1000000 + r), 10**12),
                F(lo * (1000000 - r), 10**12) - b.tsf + x.tsf - 1,
            )
            v = int(need * 10**12)
            groups[kind].append(v)
            dp[i] = max(dp[i], dp[a] + v)
    return groups, dp[-1]


class LawTests(unittest.TestCase):
    def test_exact_envelope(self):
        for seed, r, m in itertools.product(range(9), p.RATES, p.MODES):
            data = series(seed)
            g, t = direct(data, r, m)
            stats = p.pairs(data, r, m)
            for k, items in g.items():
                self.assertEqual(stats["groups"][k]["n"], len(items))
                self.assertEqual(stats["groups"][k]["need"], max(items, default=0))
            self.assertEqual(stats["variation"], t)
            self.assertEqual(stats["need"], max(max(v, default=0) for v in g.values()))
            k = stats["witness"]
            if k:
                self.assertEqual(
                    p.required(data[k[0] - 1], data[k[1] - 1], r, m), stats["need"]
                )

    def test_independent_dense(self):
        for m, seed in itertools.product(p.MODES, range(6)):
            rows = series(seed)
            r = seed * 8
            j = p.min_jump([rows], r, m, p.pairs(rows, r, m)["need"])
            for trial in (j, max(j - 1, 0), 25):
                self.assertEqual(
                    p.feasible([rows], r, trial, m), oracle(rows, r, trial, m)
                )
            self.assertTrue(p.feasible([rows], r, j, m))
            if j:
                self.assertFalse(p.feasible([rows], r, j - 1, m))

    def test_pairwise_false_pass(self):
        # Exact nominal S scale for this synthetic counterexample.
        data = [
            Point(10 * low, 10 * h, t, s)
            for low, h, t, s in [
                (10, 12, 0, 0),
                (113, 115, 100, 100),
                (213, 216, 200, 202),
            ]
        ]
        fit = p.Law(0, 0, "simultaneous", soc_ps=(10**6, 10**6))
        self.assertTrue(fit.advance(data[0]))
        self.assertTrue(fit.advance(data[1]))
        self.assertFalse(fit.advance(data[2]))
        for a, b in itertools.combinations(data, 2):
            joint = p.Law(0, 0, "simultaneous", soc_ps=(10**6, 10**6))
            self.assertTrue(joint.advance(a) and joint.advance(b))

    def test_no_cross_epoch(self):
        parts = [series(8)[:1], series(1)[:1]]
        self.assertEqual(p.frontier(parts, 0, "host")["joint_us"], 0)
        self.assertEqual(p.min_rate(parts, 0, "host"), 0)

    def test_extrapolation_changes_both_ends(self):
        a = Point(10, 10, 500, 11)
        for j in [0, 9, 25, 91]:
            model = p.Law(0, j, "host")
            self.assertTrue(model.advance(a))
            band = model.bound(20)
            self.assertEqual(
                (band.lo, band.hi),
                ((501 - j) * 10**6 * band.scale, (502 + j) * 10**6 * band.scale),
            )

    def test_large_jump_valid_before_construction(self):
        fit = p.Law(0, 100, "host")
        self.assertTrue(fit.advance(Point(0, 0, 0, 0)))
        self.assertTrue(fit.advance(Point(10000, 10000, 1100, 1000)))
        v = fit.bound(10010)
        self.assertLessEqual(v.lo, v.hi)

    def test_straddlers_and_equality(self):
        a = Point(1, 1, 1, 1)
        for gap, k in [(20000000, "short"), (600000000, "long"), (20000001, "middle")]:
            b = Point(gap + 1, gap + 1, 1 + gap // 10, gap // 10)
            self.assertEqual(p.pairs([a, b], 0, "host")["groups"][k]["n"], 1)
        b = Point(20000000, 20000003, 2000001, 2000001)
        self.assertEqual(p.pairs([a, b], 0, "host")["groups"]["straddle"]["n"], 1)

    def test_invalid(self):
        for args in [
            (True, 0, "host"),
            (4, False, "host"),
            (2, 4, "no"),
            (2, -1, "host"),
        ]:
            with self.assertRaises(ValueError):
                p.Law(*args)
        with self.assertRaises(ValueError):
            p.pairs(series(0)[::-1], 0, "host")
        with self.assertRaises(ValueError):
            p.pairs([], 0, "host")
