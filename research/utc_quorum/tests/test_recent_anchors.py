"""Synthetic timing tests, including strict expiry and adversarial anchors."""

from dataclasses import replace
import unittest

from clock_observer import recent_anchors as a
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Window


def window(i, width=2500, offset=0, delay=25000, delta=0, epoch=1):
    center = i * 10000380 + 10_000
    lo = center - width // 2 + offset
    q = lo + delay
    return Window(
        q,
        q + 10000000,
        Point(lo, lo + width, i * 1000038 + 2000 + delta, 50000 + i * 1000000),
        epoch,
    )


def series():
    v = [window(i, width=100 if i == 0 else 2500) for i in range(6)]
    return [replace(x, stop=y.q) for x, y in zip(v, v[1:])] + v[-1:]


class AnchorTests(unittest.TestCase):
    def test_expiry_cut(self):
        rows = series()
        cut = rows[0].p.lo + 3 * a.HZ
        pieces = list(a.pieces(rows, 25, "simultaneous", 0))
        old = next(p for p in pieces if p.stop == cut)
        new = next(p for p in pieces if p.start == cut)
        self.assertEqual((len(old.active), len(new.active)), (3, 2))
        self.assertEqual(old.active[0], rows[0].p)
        self.assertEqual(new.active[0], rows[1].p)
        self.assertLess(new.full.hi - new.full.lo, new.recent.hi - new.recent.lo)
        self.assertEqual(new.recent, a.fitted(rows[1:3], 25, "simultaneous").bound(cut))

    def test_no_revival(self):
        rows = series()
        rows[0] = replace(rows[0], stop=rows[0].q + 100)
        v = list(a.pieces(rows, 25, "host", 100))
        self.assertEqual(v[0].active, (rows[1].p,))
        self.assertEqual(v[0].start, rows[1].q + 100)
        self.assertEqual(v[0].full, v[0].latest)

    def test_validation_past_older_expiry(self):
        r = series()
        cut = r[0].p.lo + 3 * a.HZ
        r[2] = replace(r[2], stop=cut - 1000)
        p = r[3].p
        r[3] = replace(
            r[3],
            q=cut - 1000,
            p=Point(p.lo - 1000038, p.hi - 1000038, p.tsf - 100004, p.soc - 100000),
        )
        z = next(v for v in a.pieces(r, 25, "simultaneous", 1000) if v.start == cut)
        self.assertEqual(z.active[0], r[1].p)

    def test_reset(self):
        rows = series()
        rows[2:] = [replace(x, epoch=2) for x in rows[2:]]
        z = next(p for p in a.pieces(rows, 25, "host", 0) if p.start == rows[2].q)
        self.assertEqual(len(z.active), 1)
        self.assertEqual(z.full, z.latest)

    def test_prefix_invariance(self):
        rows = series()
        before = list(a.pieces(rows, 25, "either3", 0))
        rows[-1] = replace(rows[-1], p=replace(rows[-1].p, tsf=rows[-1].p.tsf + 3))
        q = rows[-1].q
        self.assertEqual(
            [v for v in before if v.stop <= q],
            [v for v in a.pieces(rows, 25, "either3", 0) if v.stop <= q],
        )

    def test_conflict(self):
        rows = series()
        rows[1] = replace(rows[1], p=replace(rows[1].p, tsf=rows[1].p.tsf + 400))
        with self.assertRaises(ValueError):
            list(a.pieces(rows, 25, "simultaneous", 0))

    def test_past_counter_guard(self):
        z = series()
        for q in [0, 10000]:
            summary = a.replay(z, 0, z[-1].stop + 40, 25, "simultaneous", q)
            self.assertEqual(
                summary["unavailable"] + summary["exposed"], z[-1].stop + 40
            )
            for cap in ("100", "250", "500"):
                nums = [summary[k][cap]["ticks"] for k in ("latest", "recent", "full")]
                self.assertEqual(nums, sorted(nums))
                self.assertLessEqual(summary["recent"][cap]["guard"], nums[1])
        with self.assertRaises(ValueError):
            a.replay(z, 0, z[-1].stop - 1, 25, "host", 0)

    def test_direct_grid(self):
        z = series()[:3]
        z[-1] = replace(z[-1], stop=z[-1].q + 123)
        p = list(a.pieces(z, 25, "simultaneous", 0))[-1]
        n = p.stop - p.start
        for m in (100, 250, 500):
            ref = sum(
                p.recent.hi - p.recent.lo + 2 * i * p.recent.growth
                < 2 * m * a.US * p.recent.scale
                for i in range(n)
            )
            self.assertEqual(p.recent.below(2 * m * a.US * p.recent.scale, n), ref)

    def test_cross_timestep(self):
        rows = series()
        broken = replace(rows[0], stop=rows[0].p.lo + 3 * a.HZ + 1)
        with self.assertRaises(ValueError):
            list(a.pieces([broken], 25, "host", 0))
        with self.assertRaises(ValueError):
            list(a.pieces(rows, True, "host", 0))

    def test_generated_fault(self):
        self.assertTrue(a.fault()["excluded_truth"])
        self.assertEqual(a.fault()["outside_ticks"], 2225000)

    def test_last_passing_tick(self):
        self.assertEqual(
            a.last_passing([10000, 10000], 20000, 10000),
            dict(last=50, at=19900, next=19898, exact=True, one_ms=0),
        )
        self.assertEqual(a.last_passing([995, 995], 2000, 1000)["last"], 0)
        self.assertIsNone(a.last_passing([890], 1000, 900)["last"])
        self.assertFalse(a.last_passing([1, 10000], 10001, 1)["exact"])
        with self.assertRaises(ValueError):
            a.last_passing([11], 10, 11)

    def test_counterfactual_clipping(self):
        z = series()
        d = a.replay(z, 0, z[-1].stop, 25, "simultaneous", 0)["deadline"]
        real = a.replay(z, 0, z[-1].stop, 25, "simultaneous", 10000)
        for k in ("ticks", "guard"):
            self.assertEqual(d[k]["one_ms"], real["recent"]["500"][k])
