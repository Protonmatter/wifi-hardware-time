"""Independent pair constraints and chronology for the Q-only screen."""

from dataclasses import replace
import random
import unittest

from clock_observer import placement_states as st
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Window, HZ


def observations(n=125):
    return [
        st.Sample(
            Window(
                i * HZ + 300000,
                (i + 1) * HZ + 300000,
                Point(i * HZ + 100, i * HZ + 2500, 10**6 * (i + 1), 999962 * (i + 1)),
                1,
            ),
            i * HZ + 500,
            i * HZ + 4000,
        )
        for i in range(n)
    ]


def direct(data, z, s, one):
    d = [[0 if i == j else 10**50 for j in range(9)] for i in range(9)]
    p = 25 * 10**6
    for j, b in enumerate(data):
        g = 1 if one else b.state() + 1
        k = b.mark(z)
        d[0][g] = min(d[0][g], b.w.p.hi * 100000 - k + p)
        d[g][0] = min(d[g][0], k - b.w.p.lo * 100000 + p)
        for a in data[:j]:
            i = 1 if one else a.state() + 1
            ds = b.w.p.soc - a.w.p.soc
            dz = k - a.mark(z)
            d[i][g] = min(d[i][g], 1000039 * (ds + 1) - dz + 2 * (25 + s) * 10**6)
            d[g][i] = min(d[g][i], dz - 1000037 * (ds - 1) + 2 * (25 + s) * 10**6)
    return st.consistent(d)


class StateTests(unittest.TestCase):
    def test_cycle(self):
        self.assertFalse(st.consistent([[0, 2, 9], [9, 0, 2], [-5, 9, 0]]))
        self.assertTrue(st.consistent([[0, 2, 9], [9, 0, 2], [-4, 9, 0]]))

    def test_direct_pairs(self):
        gen = random.Random(14207)
        for _ in range(60):
            data = []
            for i, r in enumerate(observations(9)):
                bound = r.w.p.lo + gen.choice([2240, 2340, 3310, 4050])
                x = replace(r.w.p, hi=bound, soc=r.w.p.soc + gen.randrange(70))
                data.append(
                    st.Sample(
                        replace(r.w, p=x), x.lo + 100, bound + gen.choice([-10, 1])
                    )
                )
            for z in st.MARKS:
                for s in (0, 10):
                    for one in (True, False):
                        self.assertEqual(
                            st.graph(data, z, s, one), direct(data, z, s, one)
                        )

    def test_exact_guard(self):
        a = observations(2)
        self.assertTrue(st.graph(a, "L", 0, False))
        self.assertEqual(st.maximum(a, "L", None), 0)
        a[-1] = replace(
            a[-1], w=replace(a[-1].w, p=replace(a[-1].w.p, soc=a[-1].w.p.soc + 65))
        )
        self.assertFalse(st.graph(a, "L", 0, False))
        self.assertTrue(st.graph(a, "L", 10, False))
        self.assertGreater(st.maximum(a, "L", None), 50000000)
        self.assertEqual(st.maximum(a, "L", HZ - 1), 0)

    def test_rolling_matches_brute(self):
        seq = observations(90)
        seq = [
            replace(x, command=x.command + ((i * 376) % 900)) for i, x in enumerate(seq)
        ]
        for h in (None, HZ, 30 * HZ):
            expected = max(
                st.maximum([a, b], "C", None)
                for i, b in enumerate(seq)
                for a in seq[:i]
                if h is None or b.w.q - a.w.q <= h
            )
            self.assertEqual(st.maximum(seq, "C", h), expected)

    def test_marks_do_not_use_later_observations(self):
        x = observations(1)[0]
        other = replace(
            x, w=replace(x.w, stop=x.w.stop + 1000, p=replace(x.w.p, tsf=3, soc=9000))
        )
        self.assertEqual((x.state(), x.features()), (other.state(), other.features()))
        self.assertEqual(x.mark("mid"), 130000000)
        with self.assertRaises(ValueError):
            replace(x, io=x.w.q + 1)
        with self.assertRaises(ValueError):
            x.mark("unknown")

    def test_boundary_width(self):
        s = observations(1)[0]
        for width, bin_id in [
            (2250, 0),
            (2251, 1),
            (2750, 1),
            (2751, 2),
            (4000, 2),
            (4001, 3),
        ]:
            a = replace(s, w=replace(s.w, p=replace(s.w.p, hi=100 + width)))
            self.assertEqual(a.state() // 2, bin_id)

    def test_interval_conservation(self):
        seq = observations(8)
        end = seq[-1].w.stop + 100
        a = st.exposure(seq, 0, end, [False] * 8)
        self.assertEqual(a["longest"], end)
        b = st.exposure(seq, 0, end, [True] * 8)
        self.assertEqual((b["longest"], b["selected_ticks"]), (300000, 8 * HZ))
        self.assertEqual(b["refused_ticks"], 300100)
        with self.assertRaises(ValueError):
            st.exposure(seq[::-1], 0, end, [True] * 8)

    def test_incoming_and_reversal(self):
        rows = observations()
        mid = rows[80]
        rows[80] = replace(
            mid, w=replace(mid.w, p=replace(mid.w.p, tsf=mid.w.p.tsf - 70))
        )
        states = st.signals(rows)
        self.assertIsNone(states[60])
        self.assertEqual(states[80], -70)
        self.assertEqual(st.reversal(rows, 80), 70)
        self.assertEqual(st.signals(rows[:81]), states[:81])
        self.assertIsNone(st.reversal(rows[:81], 80))
        rows[81] = replace(rows[81], w=replace(rows[81].w, epoch=2))
        self.assertIsNone(st.reversal(rows, 80))

    def test_empty_state_refused(self):
        data = observations(3)
        self.assertEqual(st.maximum([], "U", None), 0)
        v = st.summary(data, 0, data[-1].w.stop)
        self.assertEqual(sum(x["selected"] for x in v["states"]), 3)
        self.assertEqual(v["trigger"]["known"], 0)
        self.assertEqual(v["trigger"]["retained"]["selected_ticks"], 0)

    def test_individual_conflicts(self):
        data = observations(80)
        src = [
            replace(x, command=x.command + (i * 73) % 1700) for i, x in enumerate(data)
        ]
        for n in (None, 30 * HZ):
            checks = st.conflicts(src, "C", n)
            values = [
                st.maximum([a, b], "C", None)
                for i, b in enumerate(src)
                for a in src[:i]
                if n is None or b.w.q - a.w.q <= n
            ]
            self.assertEqual(
                checks,
                [
                    len(values),
                    sum(d > 50000000 for d in values),
                    sum(d > 70000000 for d in values),
                ],
            )

    def test_no_early_credit(self):
        a = observations(4)
        late = st.delayed(a, 0, 5 * HZ, [True, True, False, True])
        self.assertEqual(late["selected_ticks"], HZ)
        self.assertEqual(late["longest"], 5 * HZ - a[1].w.stop)
