"""Small host timelines. No app, device or report file is opened."""

from dataclasses import replace
import unittest

from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Window
from clock_observer.placement_states import Sample
from clock_observer import ordered_transfer as ot
from clock_observer.ordered_edges import A, B, US, HZ


def sample(n=0, offset=0, delay=12000, width=2500, life=HZ, epoch=1):
    lo = 100_000 + n * HZ + offset
    q = lo + delay
    stop = min(q + life, lo + 3 * HZ)
    return Sample(
        Window(
            q, stop, Point(lo, lo + width, 5000 + n * 10**6, 1000 + n * 999962), epoch
        ),
        lo + 10,
        lo + width + 5,
    )


def run(rows, **kw):
    return ot.simulate(rows, 1, rows[-1].w.stop + 12, ot.Design(**kw))


class PairTests(unittest.TestCase):
    def test_counter_later_than_receipt_horizon(self):
        a = sample(delay=15000)
        b = sample(5, offset=500, delay=13000)
        b = replace(b, w=replace(b.w, p=replace(b.w.p, soc=b.w.p.soc + 50)))
        p = ot.comparisons([a, b], 5, 3, "either")
        self.assertEqual((p["n"], p["definite_long"], p["possible_long"]), (1, 1, 1))
        self.assertEqual(
            p["low_ps"], A * (5 * 999962 + 50 - 7) - (5 * HZ + 500) * 100000
        )

    def test_empty(self):
        a = sample()
        for b in (sample(1, epoch=2), sample(1, width=2250), sample(6)):
            p = ot.comparisons([a, b], 5, 0, "same")
            self.assertEqual(p["n"], 0)
            self.assertIsNone(p["high_ps"])

    def test_touching_and_unsigned(self):
        self.assertEqual(ot.classify((-50 * US, 50 * US)), "supported")
        self.assertEqual(ot.classify((-51 * US, -50 * US)), "undecided")
        self.assertEqual(ot.classify((50 * US + 1, 52 * US)), "excluded")
        self.assertEqual(ot.classify((-50 * US - 2, -50 * US - 1)), "excluded")
        with self.assertRaises(ValueError):
            ot.classify((1, 0))

    def test_prefix_and_host_conflict(self):
        a, b, c = sample(), sample(1, offset=110), sample(2, offset=-210)
        s = list(ot.prefix([a, b], "either"))
        self.assertEqual(s, list(ot.prefix([a, b, c], "either"))[:2])
        self.assertEqual(s[0], 250 * US)
        self.assertLess(s[1], s[0])
        self.assertEqual(
            list(ot.prefix([a, sample(1, epoch=2)], "either")), [250 * US] * 2
        )
        with self.assertRaises(ValueError):
            list(ot.prefix([a, sample(1, offset=10000)], "same"))


class TransferTests(unittest.TestCase):
    def test_independent_horizon(self):
        a = sample(delay=30000)
        b = sample(5, delay=14000, offset=4000)
        b = replace(b, w=replace(b.w, p=replace(b.w.p, soc=b.w.p.soc + 400)))
        self.assertEqual(ot.host_pairs([a, b])["outside"], 1)
        self.assertEqual(ot.host_pairs([a, sample(5)])["straddle"], 1)
        c = sample(5, delay=31000, offset=-3500)
        c = replace(c, w=replace(c.w, p=replace(c.w.p, soc=c.w.p.soc - 350)))
        d = ot.host_pairs([sample(), c])
        self.assertEqual((d["added"], d["n"]), (1, 1))
        self.assertEqual(d["excluded"], 0)

    def test_exact_cutoff(self):
        x = sample()
        data = ot.limits([x], x.w.q, x.w.stop)
        self.assertEqual(data["last"], HZ // 200)
        self.assertEqual(data["ticks_at"], HZ - HZ // 200)
        self.assertEqual(data["ticks_next"], data["ticks_at"] - 1)
        self.assertEqual(data["ideal100_H"] - data["ideal100_L"], 2500)
        self.assertIsNone(ot.limits([], 1, 101)["last"])

    def test_anchor_lost_exactly_at_stop(self):
        a = sample(life=2)
        b = sample(1)
        x = ot.limits([a, b], a.w.q, b.w.stop)
        self.assertIsNone(x["last"])
        self.assertEqual(x["one_ms"], 0)

    def test_irregular_loss_accounting(self):
        rows = [sample(i, life=HZ - 3000) for i in range(6)]
        d = ot.limits(rows, 0, rows[-1].w.stop + 25)
        self.assertEqual(
            d["unobserved"]
            + d["calibration_loss"]
            + d["validation_loss"]
            + d["one_ms"],
            rows[-1].w.stop + 25,
        )
        for lag in (0, 1):
            self.assertEqual(
                run(rows, validation=lag, selected=False, refresh=4)["sample"]["ticks"],
                d["one_ms" if lag else "zero_ms"],
            )

    def test_one_tick_before_limit(self):
        for budget in (100, 250):
            for p in (5 * US, 5 * US + 1, 5 * US - 1):
                t = ot.deadline(7, p, budget)
                self.assertLess((t - 8) * 20 + p + 25500000, budget * US)
                self.assertGreaterEqual((t - 7) * 20 + p + 25500000, budget * US)

    def test_first_point_and_denominator(self):
        x = sample()
        m = run([x])
        self.assertEqual(m["sample"]["ticks"], HZ - 10000)
        for k in ("sample", "current100", "current250"):
            self.assertEqual(m[k]["ticks"] + m[k]["refused"], m["total"])
        self.assertEqual(m["sample"]["gap"], x.w.q + 10000 - 1)

    def test_eligibility(self):
        x = sample(width=2850)
        self.assertEqual(run([x])["ties"], 0)
        self.assertEqual(run([x], selected=False)["ties"], 1)

    def test_reset(self):
        xs = [sample(0), sample(1, epoch=2)]
        self.assertEqual(run(xs)["ties"], 2)

    def test_five_second_and_new_tie(self):
        a = sample(delay=30000)
        b = sample(5, delay=12000)
        self.assertEqual(run([a, b])["denied"], {"expired": 1})
        self.assertEqual(run([a, b], refresh=4)["sample"]["count"], 2)
        self.assertEqual(run([a, sample(5, delay=30000)])["ties"], 2)

    def test_missing_refresh_and_stale(self):
        rows = [sample(0), sample(1), sample(5), sample(6), sample(10)]
        m = run(rows, miss=2)
        self.assertEqual(m["sample"]["count"], 3)
        self.assertEqual(m["denied"], {"missing": 2})
        self.assertEqual(run([sample(delay=3 * HZ - 8, life=2)])["sample"]["ticks"], 0)

    def test_no_resurrection_or_backfill(self):
        x = sample(0, life=10000)
        m = run([x, sample(1)])
        self.assertEqual(m["denied"], {"validation": 1, "missing": 1})
        self.assertEqual(run([x], validation=0)["sample"]["ticks"], 10000)

    def test_placement_is_distinct_from_use(self):
        xs = [sample(0), sample(4)]
        m = run(xs, error=20)
        self.assertEqual(m["sample"]["count"], 1)
        self.assertEqual(m["current100"]["count"], 2)
        self.assertEqual(m["denied"], {"width": 1})

    def test_same_tie_count_cost(self):
        for mode, surcharge in [
            ("same", 0),
            ("first", 2 * B),
            ("either", 4 * B),
            ("signed", 4 * B),
        ]:
            self.assertEqual(
                ot.radius(ot.Design(mode=mode, point="S"), 0)[0], 5 * US + surcharge
            )
        self.assertEqual(ot.radius(ot.Design(mode="either"), 0), (5 * US, 0))

    def test_bad_proposals(self):
        for kv in (
            dict(selected=1),
            dict(validation=True),
            dict(mode="bad"),
            dict(error=-1),
            dict(refresh=0),
            dict(point="AP"),
            dict(miss=True),
        ):
            with self.assertRaises(ValueError):
                ot.Design(**kv)
        with self.assertRaises(ValueError):
            run([sample(1), sample(1)])

    def test_inconsistent_timing_cannot_receive_credit(self):
        with self.assertRaises(ValueError):
            run([sample(), sample(1, offset=10000)])
        # Agreement on each adjacent pair does not ensure a common history.
        with self.assertRaises(ValueError):
            run([sample(i, offset=1500 * i) for i in range(3)])

    def test_duration_without_rows(self):
        v = ot.simulate([], 40, 400, ot.Design())
        self.assertEqual(v["sample"]["gap"], 360)
        self.assertEqual(v["sample"]["refused"], 360)

    def test_all_ages_against_direct_oracle(self):
        rows = [sample(i, life=35000) for i in range(4)]
        result = run(rows)
        for lim in [100, 250]:
            ticks = 0
            for i, x in enumerate(rows):
                p = 5 * US + (i * 999962 + 7 * 1000038 if i else 0)
                ticks += sum(
                    20 * (j - x.w.p.lo) + p + 25500000 < lim * US
                    for j in range(x.w.q + 10000, x.w.stop)
                )
            self.assertEqual(ticks, result["current" + str(lim)]["ticks"])
