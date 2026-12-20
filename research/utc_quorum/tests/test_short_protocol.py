from dataclasses import replace
import unittest

from clock_observer import short_protocol as gate
from clock_observer.lag_events import bracket, UNIT


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.rows = gate.generated(12, 200000)
        self.a = self.rows[4]

    def test_aperture(self):
        self.assertEqual(gate.aperture(0), (0, 1000039))
        self.assertEqual(gate.aperture(3), (2000074, 4000156))
        self.assertLess(gate.aperture(3)[1], 5000000)
        self.assertGreater(gate.aperture(4)[1], 5000000)
        self.assertTrue(gate.valid(self.a, gate.SCOPE, 4))
        with self.assertRaises(ValueError):
            gate.aperture(False)

    def test_cutoff(self):
        self.assertEqual(gate.cutoff(0), 365657)
        for d in range(5):
            n = gate.cutoff(d)
            self.assertLess(gate.width(n, d), 200 * UNIT)
            self.assertGreaterEqual(gate.width(n + 1, d), 200 * UNIT)
            self.assertLess(gate.width(182828 * 2, 0), 200 * UNIT)
        self.assertGreater(gate.width(182829 * 2, 0), 200 * UNIT)
        self.assertLess(gate.cutoff(3), 365657)
        self.assertEqual(gate.safe_positions(731315, 0), 731314)
        self.assertEqual(gate.safe_positions(731316, 0), 731314)

    def test_identity_failures(self):
        x = self.a
        for changes in (
            dict(version=2),
            dict(sequence=5),
            dict(echo=x.echo + 1),
            dict(received=x.hi - 1),
            dict(verified=x.received - 1),
            dict(s2=x.s1 - 1),
            dict(s2=x.s1 + 20),
            dict(s1=False),
            dict(tsf=-1),
            dict(hi=x.lo),
            dict(scope=replace(gate.SCOPE, link=2)),
        ):
            self.assertFalse(gate.valid(replace(x, **changes), gate.SCOPE, 4))
        for i in range(gate.REQUIRED.bit_length()):
            self.assertFalse(
                gate.valid(replace(x, flags=gate.REQUIRED ^ (1 << i)), gate.SCOPE, 4)
            )

    def test_uniform_stale(self):
        stale = replace(gate.SCOPE, generation=2)
        r = gate.assess(
            [replace(x, scope=stale) for x in self.rows], gate.SCOPE, 200000
        )
        self.assertEqual(r["screened"], 0)
        self.assertEqual(r["unavailable"], 12)

    def test_bin_touch(self):
        self.assertEqual(gate.bin_test(10 * UNIT, 11 * UNIT, 9), "touch")
        self.assertEqual(gate.bin_test(10 * UNIT + 1, 11 * UNIT, 9), "miss")
        self.assertEqual(gate.bin_test(10 * UNIT, 11 * UNIT, 10), "contains")
        self.assertEqual(gate.bin_test(9 * UNIT, 11 * UNIT, 11), "touch")

    def test_lag_translation_independent_of_target(self):
        a, c, b = self.rows[3:6]
        low, hi = gate.interval(a, c, b)
        expected = bracket(b.s1 - a.s1, b.tsf - a.tsf, c.s1 - a.s1)
        self.assertEqual((low - a.tsf * UNIT, hi - a.tsf * UNIT), expected)
        self.assertEqual((low, hi), gate.interval(a, replace(c, tsf=5), b))
        wider = gate.interval(
            replace(a, s2=a.s1 + 1), replace(c, s2=c.s1 + 1), replace(b, s2=b.s1 + 1)
        )
        self.assertTrue(wider[0] < low < hi < wider[1])

    def test_missing_does_not_shrink_denominator(self):
        seq = list(self.rows)
        seq[5] = None
        v = gate.assess(seq, gate.SCOPE, 200000)
        self.assertEqual((v["scheduled"], v["screened"], v["unavailable"]), (12, 3, 9))
        self.assertFalse(v["engineering_screen"])

    def test_pulse_cannot_be_hidden(self):
        a = gate.generated(3200, 180000)
        v = gate.assess(a, gate.SCOPE, 180000)
        self.assertTrue(v["engineering_screen"])
        self.assertFalse(v["qualified"])
        a[55] = replace(a[55], tsf=a[55].tsf - 100)
        v = gate.assess(a, gate.SCOPE, 180000)
        self.assertGreater(v["violations"], 0)
        self.assertGreater(v["quarantine"], 0)
        self.assertFalse(v["engineering_screen"])
        a[57] = None
        self.assertGreater(gate.assess(a, gate.SCOPE, 180000)["violations"], 0)

    def test_watermark(self):
        a = gate.generated(3200, 180000)
        v = gate.assess(a, gate.SCOPE, 180000)
        self.assertGreater(v["p99_ticks"], 3600000)
        w = gate.assess(
            [replace(x, verified=x.received + 600000) for x in a], gate.SCOPE, 180000
        )
        self.assertFalse(w["engineering_screen"])
        d = gate.assess(
            [replace(x, verified=x.received + 30000000) for x in a], gate.SCOPE, 180000
        )
        self.assertEqual(d["screened"], 0)

    def test_ordering_and_authority(self):
        a = gate.generated(3200, 180000)
        self.assertFalse(gate.assess(a[1:], gate.SCOPE, 180000)["engineering_screen"])
        with self.assertRaises(ValueError):
            gate.assess(a, gate.SCOPE, False)
        self.assertFalse(
            gate.assess(gate.generated(3200, 500000), gate.SCOPE, 500000)[
                "engineering_screen"
            ]
        )

    def test_latency_target_is_not_overridable(self):
        slots = gate.generated(3200, 180000)
        delayed = [replace(x, verified=x.received + 600000) for x in slots]
        self.assertFalse(gate.assess(delayed, gate.SCOPE, 500000)["engineering_screen"])
        compressed = [
            replace(
                x,
                lo=i * 100,
                hi=i * 100 + 20,
                received=i * 100 + 25,
                verified=i * 100 + 50,
            )
            for i, x in enumerate(slots)
        ]
        self.assertFalse(
            gate.assess(compressed, gate.SCOPE, 180000)["engineering_screen"]
        )

    def test_stale_support_invalidates_all_uses(self):
        a = list(self.rows)
        a[5] = replace(a[5], verified=a[5].lo + 30000000)
        r = gate.assess(a, gate.SCOPE, 200000)
        self.assertEqual((r["screened"], r["invalid"]["stale"]), (3, 1))
        a[5] = None
        self.assertEqual(gate.assess(a, gate.SCOPE, 200000)["invalid"]["missing"], 1)

    def test_host_disjoint_even_if_words_agree(self):
        a = gate.generated(3200, 180000)
        b = [replace(x, s1=x.s1 * 2, s2=x.s2 * 2, tsf=x.tsf * 2) for x in a]
        result = gate.assess(b, gate.SCOPE, 180000)
        self.assertFalse(result["engineering_screen"])
        self.assertGreater(result["invalid"]["schedule"], 0)
