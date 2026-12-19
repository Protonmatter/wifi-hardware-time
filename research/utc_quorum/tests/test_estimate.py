import unittest
from utc_quorum.estimate import host_key, summarize
from utc_quorum.exchange import SCHEMA, SCHEMA_V1, Sample, build_request, parse_reply, to_ntp
from utc_quorum.quorum import bound, eligible_voters
import struct

T, Q1 = 1_800_000_000_000_000_000, 5_000_000_000
MS = 1_000_000

def v2(**kw):
    base = dict(server="x.test", ip="192.0.2.1", round=0, t1_ns=T, q1_ns=Q1 + 3 * MS, q4_ns=Q1 + 5 * MS,
                t2_ns=T + 4 * MS, t3_ns=T + 4 * MS, t4_ns=T + 5 * MS, ok=True, stratum=1,
                offset_s=.0015, delay_s=.002)
    base.update(kw)
    return Sample(**base)

class Width(unittest.TestCase):
    def test_system_interval_uses_wall_readings_at_both_ends(self):
        # equal clocks; q1 read 3 ms after t1; the causal interval is [-1, 4] ms
        e = summarize("x.test", [v2()] * 3)
        self.assertAlmostEqual(e.offset_s, .0015); self.assertAlmostEqual(e.half_width_s, .0025)
        self.assertLessEqual(e.lo, 0.0); self.assertGreaterEqual(e.hi, 0.0)      # the true offset, 0, is inside
        self.assertAlmostEqual(e.half_width_qpc_s, .001); self.assertFalse(e.legacy_width)

    def test_root_distance_is_added_to_both_widths(self):
        e = summarize("x.test", [v2(root_delay_s=.002, root_disp_s=.001)] * 3)
        self.assertAlmostEqual(e.half_width_s, .0025 + .002)
        self.assertAlmostEqual(e.half_width_qpc_s, .001 + .002)

    def test_v1_sample_keeps_its_recorded_width_and_is_marked_legacy(self):
        s = Sample(schema=SCHEMA_V1, server="x.test", ip="192.0.2.1", round=0, t1_ns=T, ok=True, stratum=1,
                   root_delay_s=.002, root_disp_s=.001, offset_s=.001, delay_s=.010)
        e = summarize("x.test", [s] * 3)
        self.assertAlmostEqual(e.half_width_s, .010 / 2 + .002)
        self.assertEqual(e.half_width_qpc_s, e.half_width_s)
        self.assertTrue(e.legacy_width)

class Selection(unittest.TestCase):
    def test_rejected_exchange_never_wins_selection(self):
        _, origin = build_request(T)
        def reply(t2, t3):
            b = bytearray(48); b[0], b[1] = (4 << 3) | 4, 1; b[12:16] = b"NIST"
            struct.pack_into("!II", b, 24, *origin)
            struct.pack_into("!II", b, 32, *to_ntp(t2)); struct.pack_into("!II", b, 40, *to_ntp(t3))
            return bytes(b)
        kw = dict(server="x.test", ip="192.0.2.1", rnd=0, t1_ns=T, t4_ns=T + 11 * MS, q1_ns=Q1, q4_ns=Q1 + 11 * MS)
        good = [parse_reply(reply(T + 6 * MS, T + 7 * MS), origin, **kw) for _ in range(2)]
        bad = parse_reply(reply(T + 6 * MS, T + 56 * MS), origin, **kw)       # 50 ms inside a 11 ms exchange
        self.assertEqual(bad.error, "negative delay")
        e = summarize("x.test", good + [bad], min_good=2)
        self.assertEqual(e.n, 2)
        self.assertGreater(e.delay_min_s, 0)

    def test_smear_match_ignores_spelling(self):
        self.assertTrue(summarize("TIME.GOOGLE.COM.", [v2()] * 3).smeared)
        self.assertFalse(summarize("x.test", [v2()] * 3).smeared)

class HostKey(unittest.TestCase):
    def test_host_key(self):
        self.assertEqual(host_key("  Time.Google.COM. "), "time.google.com")
        self.assertEqual(host_key("a.b"), "a.b")
        self.assertEqual(host_key("a.b.."), "a.b.")   # one trailing dot only

def backwards(**kw):
    # the wall clock stepped back during the exchange: t4 - t1 = 1 ms but the server held it 2 ms;
    # QPC says 3 ms elapsed, so it passes admission and has the smallest delay_s (1 ms)
    base = dict(t1_ns=T, t4_ns=T + MS, t2_ns=T + 4 * MS, t3_ns=T + 6 * MS, q1_ns=Q1, q4_ns=Q1 + 3 * MS,
                offset_s=0.0, delay_s=.001)
    base.update(kw)
    return v2(**base)

class BackwardsStep(unittest.TestCase):
    def test_backwards_sample_is_left_out_of_selection(self):
        e = summarize("x.test", [v2()] * 3 + [backwards()])
        self.assertLessEqual(e.lo, e.hi)
        self.assertEqual(e.n, 3)
        self.assertAlmostEqual(e.delay_min_s, .002)
        self.assertGreaterEqual(e.half_width_s, 0)

    def test_backwards_sample_counts_as_failed_for_min_good(self):
        self.assertIsNone(summarize("x.test", [v2()] * 2 + [backwards()], min_good=3))

    def test_operator_with_a_backwards_host_votes_with_the_good_host(self):
        bad = summarize("x.nist.gov", [backwards()] * 4)
        good = summarize("y.nist.gov", [v2()] * 3)
        self.assertIsNone(bad)
        voters = eligible_voters([e for e in (bad, good) if e])
        self.assertEqual([e.server for e in voters], ["y.nist.gov"])

    def test_bound_from_summarized_estimates(self):
        far = dict(t2_ns=T + 54 * MS, t3_ns=T + 54 * MS, t4_ns=T + 55 * MS, offset_s=.0515)
        ests = [summarize("a.nist.gov", [v2()] * 3), summarize("b.navy.mil", [v2()] * 3),
                summarize("c.apple.com", [v2(**far)] * 3)]
        lo, hi, pieces = bound(ests)
        self.assertAlmostEqual(lo, -.001); self.assertAlmostEqual(hi, .004); self.assertEqual(pieces, 1)
        self.assertLessEqual(lo, 0.0); self.assertGreaterEqual(hi, 0.0)      # the true offset, 0

if __name__ == "__main__":
    unittest.main()
