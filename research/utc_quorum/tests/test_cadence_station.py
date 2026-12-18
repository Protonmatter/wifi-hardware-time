"""Every event tick counts, including boundary, startup, outage and tail ticks."""

from random import Random
import unittest

from clock_observer import station_cadence as c


def brute(timeline, p, rate, deadline):
    use = [[], [], []]
    for q in range(timeline.start, timeline.end):
        a = d = u = False
        for epoch in timeline.epochs:
            if q >= epoch.stop:
                continue

            def good(t):
                return (25_500 + p) * 10**6 + rate * (p + 100 * abs(q - t)) < 10**11

            a |= any(x.ready <= q and good(x.at) for x in epoch.tags)
            for x in epoch.tags:
                before = any(
                    y.at * 100 + p <= 100 * q and y.ready <= x.ready for y in epoch.tags
                )
                after = x.at * 100 - p > 100 * q
                if before and after:
                    ok = any(y.ready <= x.ready and good(y.at) for y in epoch.tags)
                    u |= ok
                    d |= ok and x.ready - q <= deadline
        for bucket, v in zip(use, (a, d, u)):
            bucket.append(v)

    def count(bits):
        longest = run = 0
        for b in bits:
            run = 0 if b else run + 1
            longest = max(longest, run)
        return sum(bits), longest

    return list(map(count, use))


class Budget(unittest.TestCase):
    def test_strict_age_and_inverse_boundaries(self):
        self.assertEqual(c.reach(25_000, 200), 2_474_749)
        self.assertEqual(c.reach(75_000, 2), -1)
        for p in (0, 10_000, 25_000, 40_000, 50_000):
            for r in c.RATES:
                n = c.reach(p, r)
                self.assertLessEqual(p, c.max_placement(n, r))
                self.assertGreater(p, c.max_placement(n + 1, r))
                self.assertGreaterEqual(c.max_rate(n, p), r)
                self.assertLess(c.max_rate(n + 1, p), r)
        self.assertIsNone(c.max_rate(0, 0))
        for x in (False, -1, 0.1):
            with self.assertRaises(ValueError):
                c.reach(x, 200)
            with self.assertRaises(ValueError):
                c.reach(0, x)

    def test_fifteen_hz_no_drift_or_half_tick(self):
        delta = [c.tick(i + 1, 15) - c.tick(i, 15) for i in range(15)]
        self.assertEqual(sum(delta), c.HZ)
        self.assertEqual(set(delta), {666666, 666667})
        with self.assertRaises(ValueError):
            c.tick(1, True)
        with self.assertRaises(ValueError):
            c.tick(1, 3)

    def test_known_exact_grid_transitions(self):
        for hz in c.FREQUENCIES:
            x = c.ideal(hz, 25_000, 200)
            self.assertEqual(x["immediate"]["all"], hz >= 5)
            self.assertEqual(x["settled"]["all"], hz >= 4)
            self.assertEqual(x["retrospective"]["all"], hz >= 4)
        self.assertFalse(c.ideal(1, 0, 2)["settled"]["all"])
        self.assertTrue(c.ideal(1, 0, 2)["retrospective"]["all"])
        self.assertFalse(c.ideal(40, 125_000, 2)["immediate"]["all"])

    def test_integer_coverage_threshold(self):
        self.assertEqual(c.coverage([(5, 5)], 0, 10)["longest_gap_ticks"], 10)
        self.assertEqual(
            c.coverage([(0, 2), (6, 6), (9, 10)], 0, 10)["longest_gap_ticks"], 7
        )
        for ticks, expected in ((994, False), (995, True), (996, True)):
            m = c.coverage([(0, ticks)], 0, 1000)
            self.assertEqual(m["meets_995"], expected)
            self.assertEqual(m["longest_gap_ticks"], 1000 - ticks)
        m = c.coverage([(-10, 2), (3, 7), (4, 9), (10, 25)], 0, 15)
        self.assertEqual((m["supported_ticks"], m["longest_gap_ticks"]), (13, 1))


class Delivery(unittest.TestCase):
    def test_independent_every_tick(self):
        rng = Random(145)
        for i in range(14):
            p = rng.choice([0, 100, 300])
            tags = []
            now = 5
            for _ in range(8):
                tags.append(c.Anchor(now, now + rng.randrange(3, 430)))
                now += rng.randrange(490, 1450)
            deadline = rng.randrange(0, 1700)
            t = c.Timeline(
                0,
                now + 4,
                (
                    c.Epoch(tuple(tags[:4]), tags[4].at - 1),
                    c.Epoch(tuple(tags[4:]), now + 4),
                ),
            )
            # Accelerated synthetic growth makes the age boundary active in a tiny test.
            r = rng.randrange(600_000, 999_999)
            actual = c.evaluate(t, p, r, deadline)
            expected = brute(t, p, r, deadline)
            for name, w in zip(c.LANES, expected):
                self.assertEqual(
                    (
                        actual[name]["supported_ticks"],
                        actual[name]["longest_gap_ticks"],
                    ),
                    w,
                )

    def test_deadline_equality_and_terminal_tail(self):
        t = c.Timeline(0, 31, (c.Epoch((c.Anchor(0, 0), c.Anchor(20, 25)), 31),))
        m = c.evaluate(t, 0, 200, 10)
        self.assertEqual(m["settled"]["supported_ticks"], 5)
        self.assertEqual(m["retrospective"]["supported_ticks"], 20)
        self.assertEqual(m["immediate"]["supported_ticks"], 31)
        self.assertEqual(c.evaluate(t, 0, 200, 9)["settled"]["supported_ticks"], 4)

    def test_gap_discards_stale_return(self):
        gap = c.HZ // 10
        t, n = c.schedule(
            10, [c.Service(10), c.Service(2 * gap + 1), c.Service(10)], True
        )
        self.assertEqual((n["busy"], n["discarded"], n["slots"]), (2, 1, 5))
        self.assertEqual([e.stop for e in t.epochs], [2 * gap, 5 * gap])
        self.assertEqual(sum(len(e.tags) for e in t.epochs), 2)
        self.assertEqual(c.evaluate(t, 0, 2)["retrospective"]["supported_ticks"], 0)

    def test_rejection_known_only_at_return(self):
        gap = c.HZ // 10
        t, n = c.schedule(
            10, [c.Service(0), c.Service(23, ok=False), c.Service(1)], True
        )
        self.assertEqual(t.epochs[0].stop, gap + 23)
        self.assertEqual(
            c.evaluate(t, 0, 2)["immediate"]["supported_ticks"], 2 * gap + 22
        )
        self.assertEqual(n["rejected"], 1)

    def test_shared_holes_and_busy_not_counted_twice(self):
        gap = c.HZ // 10
        _, n = c.schedule(10, [c.Service(gap * 3 + 1), c.Service(10, skipped=2)], True)
        self.assertEqual((n["busy"], n["inherited"], n["slots"]), (1, 2, 5))
        _, n = c.schedule(10, [c.Service(gap * 3 + 1), c.Service(10, skipped=2)], False)
        self.assertEqual((n["busy"], n["inherited"], n["slots"]), (3, 0, 5))
        _, n = c.schedule(10, [c.Service(gap), c.Service(1)], True)
        self.assertEqual(n["busy"], 0)

    def test_malformed_and_empty(self):
        for cost in (
            c.Service(-1),
            c.Service(True),
            c.Service(100, ok=1),
            c.Service(0, skipped=-1),
        ):
            with self.assertRaises(ValueError):
                c.schedule(1, [cost], False)
        with self.assertRaises(ValueError):
            c.schedule(2, [], False)
        for e in (
            c.Epoch((c.Anchor(0, 1), c.Anchor(1, 0)), 10),
            c.Epoch((c.Anchor(1, 10),), 10),
            c.Epoch((c.Anchor(1, 2), c.Anchor(2, 3)), 10),
        ):
            with self.assertRaises(ValueError):
                c.evaluate(c.Timeline(0, 10, (e,)), 100, 200)
        m = c.evaluate(c.Timeline(0, 10, ()), 0, 200)
        self.assertEqual(m["immediate"]["longest_gap_ticks"], 10)
