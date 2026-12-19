import dataclasses, re, unittest
from unittest import mock
from utc_quorum.clockmodel import RATE_UNKNOWN, pooled_rate
from utc_quorum.exchange import SCHEMA, Sample
from utc_quorum.windows import cut, evaluate, window_origin

S, RATE, O0 = 1_000_000_000, 2e-5, 10**18
_ADDRESSES: dict = {}

def address(server):
    """A distinct documentation address per server name (second review, finding B: every fixture
    here used to put all its operators at 192.0.2.1, which is one source, not three). A server
    given as an address literal is at that address."""
    if server[:1].isdigit():
        return server
    return _ADDRESSES.setdefault(server, f"198.51.100.{len(_ADDRESSES) + 1}")

def ex(server, t_s, delay_ms, bias_ns=0, wall_shift_ns=0, stratum=1, drift=0.0, rnd=0):
    q1 = int(t_s * S); d = int(delay_ms * 1e6); x = q1 + d // 2
    utc = x + O0 + round((RATE + drift) * x) + bias_ns   # server time at the exchange midpoint
    return Sample(schema=SCHEMA, server=server, ip=address(server), round=rnd, label="", iface="",
                  t1_ns=q1 + O0 + wall_shift_ns, t4_ns=q1 + d + O0 + wall_shift_ns, q1_ns=q1, q4_ns=q1 + d,
                  t2_ns=utc, t3_ns=utc, ok=True, error="", stratum=stratum, leap=0, refid="X",
                  root_delay_s=0.0, root_disp_s=0.0, offset_s=0.0, delay_s=d / 1e9)

def run(windows=8, wall_shift_after=None, drift=None):
    drift = drift or {}
    out = []
    for w in range(windows):
        shift = 50_000_000 if wall_shift_after is not None and w > wall_shift_after else 0
        # each operator's cleanest exchange falls at a different second of the window
        for server, bias, best in [("a.nist.gov", 0, 0), ("b.navy.mil", 300_000, 25), ("c.apple.com", 600_000, 50)]:
            for sec in (0, 25, 50):
                out.append(ex(server, w * 60 + sec, 10 if sec == best else 30, bias, shift,
                              drift=drift.get(server, 0.0)))
    out.append(ex("a.nist.gov", windows * 60, 10))     # closes the last window
    return sorted(out, key=lambda s: s.q1_ns)

def aligned(best, windows=2):
    """Like run(), but every operator's cleanest exchange falls at second `best` of the window."""
    out = [ex(server, w * 60 + sec, 10 if sec == best else 30, bias)
           for w in range(windows) for sec in (0, 25, 50)
           for server, bias in [("a.nist.gov", 0), ("b.navy.mil", 300_000), ("c.apple.com", 600_000)]]
    return sorted(out + [ex("a.nist.gov", windows * 60, 10)], key=lambda s: s.q1_ns)

class Rate(unittest.TestCase):
    def test_per_server_bias_cancels(self):
        line = lambda bias: [(x, O0 + round(RATE * x) + bias) for x in (0, 60 * S, 120 * S)]
        self.assertAlmostEqual(pooled_rate({"a": line(0), "b": line(700_000)}), RATE, places=9)

    def test_too_little_data_gives_none(self):
        self.assertIsNone(pooled_rate({"a": [(0, O0)]}))

class Windows(unittest.TestCase):
    def test_cut_returns_complete_windows_and_tail(self):
        complete, tail = cut(run(windows=2), 60.0)
        self.assertEqual((len(complete), len(tail)), (2, 1))

    def test_a_span_of_more_than_100000_windows_is_refused_before_allocating(self):
        # I1: the check comes before the window list is built
        samples = run(windows=2)
        far = dataclasses.replace(samples[-1], q1_ns=samples[-1].q1_ns + 100_001 * 60 * S,
                                  q4_ns=samples[-1].q4_ns + 100_001 * 60 * S)
        with self.assertRaisesRegex(ValueError, "100000 windows"):
            cut(samples + [far], 60.0)
        with self.assertRaisesRegex(ValueError, "100000 windows"):
            evaluate(samples + [far])
        ok = dataclasses.replace(far, q1_ns=samples[-1].q1_ns + 99_990 * 60 * S, q4_ns=samples[-1].q4_ns + 99_990 * 60 * S)
        self.assertEqual(len(cut(samples + [ok], 60.0)[0]), 99_992)

    def test_cut_refuses_a_v2_sample_with_no_qpc_reading(self):
        samples = run(windows=2)
        samples[3] = dataclasses.replace(samples[3], q1_ns=0, q4_ns=0, ok=False)
        with self.assertRaisesRegex(ValueError, re.escape(samples[3].server)):
            cut(samples, 60.0)

    def test_detrended_span_is_the_bias_difference_only(self):
        results, _ = evaluate(run())
        self.assertEqual([r.acquiring for r in results], [True] * 5 + [False] * 3)
        for r in results[5:]:
            self.assertTrue(r.formed); self.assertEqual(r.timescale, "qpc")
            self.assertAlmostEqual(r.span_s, 0.0006, delta=2e-5)   # undetrended it would be about 0.0016
            self.assertAlmostEqual(r.rate, RATE, delta=5e-7)

    def test_wall_clock_step_does_not_change_qpc_result(self):
        a, _ = evaluate(run()); b, _ = evaluate(run(wall_shift_after=5))
        self.assertEqual([r.span_s for r in a], [r.span_s for r in b])

    def test_v1_runs_fall_back_to_the_system_timescale(self):
        v1 = [dataclasses.replace(s, schema="wht/ntp-exchange-v1", q1_ns=0, q4_ns=0, t2_ns=0, t3_ns=0) for s in run()]
        results, _ = evaluate(v1)
        self.assertTrue(all(r.timescale == "system" and not r.acquiring for r in results))

    def test_invalid_window_is_kept_and_marked(self):
        results, _ = evaluate(run(), invalid={6: "gap"})
        self.assertEqual((results[6].formed, results[6].invalidated, len(results)), (False, "gap", 8))

    def test_rate_is_not_carried_across_an_invalidated_window(self):
        # Revision 2 (P8, P15): after an invalidated window the rate and its history are discarded.
        results, _ = evaluate(run(), invalid={3: "gap"})
        self.assertEqual((results[4].rate, results[4].rate_err), (None, None))
        self.assertEqual((results[5].rate, results[5].rate_err), (None, None))   # C1: two points are not enough
        self.assertAlmostEqual(results[6].rate, RATE, delta=5e-7)   # three fresh windows over 120 s give it back

    def test_a_server_that_cannot_vote_cannot_move_the_result(self):
        # monitor: stratum 3, sampled at 5, 30 and 55 s of each minute, 200 ppm of extra drift
        monitor = [ex("mon.example.org", w * 60 + sec, 20, 1_000_000, stratum=3, drift=200e-6)
                   for w in range(8) for sec in (5, 30, 55)]
        base, _ = evaluate(run()); both, _ = evaluate(sorted(run() + monitor, key=lambda s: s.q1_ns))
        self.assertEqual(len(base), len(both))
        for a, b in zip(base, both):
            self.assertEqual((a.rate, a.rate_err, a.span_s, a.o_ns, a.members, a.provable_half_width_s),
                             (b.rate, b.rate_err, b.span_s, b.o_ns, b.members, b.provable_half_width_s))

    def test_an_address_literal_server_cannot_move_the_result(self):
        # I12: stratum 1 but given as an address: never a voter, never in the rate
        literal = [ex("192.0.2.50", w * 60 + sec, 20, 1_000_000, drift=200e-6) for w in range(8) for sec in (5, 30, 55)]
        base, _ = evaluate(run()); both, _ = evaluate(sorted(run() + literal, key=lambda s: s.q1_ns))
        for a, b in zip(base, both):
            self.assertEqual((a.rate, a.voters, a.o_ns, a.members, a.provable_half_width_s),
                             (b.rate, b.voters, b.o_ns, b.members, b.provable_half_width_s))

    def test_evaluation_instant_is_the_window_midpoint(self):
        samples = run()
        origin, width = window_origin(samples), 60 * S
        results, _ = evaluate(samples)
        self.assertEqual([r.x_ns for r in results], [origin + r.index * width + width // 2 for r in results])
        for best in (0, 50):                             # whichever samples won
            samples = aligned(best)
            origin = window_origin(samples)
            results, _ = evaluate(samples)
            self.assertEqual([r.x_ns for r in results], [origin + r.index * width + width // 2 for r in results])

    def test_moved_intervals_grow_with_the_rate_error(self):
        # one operator 10 ppm off: the stated error is 10 ppm once there is a rate (C1: three points
        # over 120 s, so from window 2)
        off, _ = evaluate(run(drift={"c.apple.com": 10e-6}))
        self.assertEqual([r.rate_err is None for r in off], [True, True] + [False] * 6)
        for b in off[2:]:
            self.assertAlmostEqual(b.rate_err, 10e-6, delta=1e-9)
            self.assertTrue(b.formed)
        # C1: the error widens the moved intervals (the deepest overlap), never the bound
        got = {}
        for err in (1e-6, 50e-6):
            with mock.patch("utc_quorum.windows.operator_rate", return_value=(RATE, err)):
                got[err] = evaluate(run())[0]
        for a, b in zip(got[1e-6], got[50e-6]):
            self.assertGreater(b.overlap_half_width_s, a.overlap_half_width_s)
            self.assertEqual(b.provable_half_width_s, a.provable_half_width_s)

    def test_without_a_rate_intervals_grow_by_the_unknown_allowance(self):
        # Second review, finding A. This test used to expect growth from the exchange midpoint
        # (x = 5 ms): 5 ms + RATE_UNKNOWN * 29.995 s = 7.9995 ms. Each end now grows from its own
        # reading, so the far (upper) end, observed at q1 = 0, grows over the full 30 s, and each
        # end carries the declared 1 us quantisation allowance: 5 ms + 1 us + 3 ms = 8.001 ms.
        from utc_quorum.estimate import QUANT_NS
        r = evaluate(aligned(0))[0][0]
        self.assertIsNone(r.rate)
        q1 = 0                                           # every operator's best exchange: q1 = 0, delay 10 ms
        unmoved = 0.005                                  # delay / 2, root distance 0, the median member central
        expected = unmoved + QUANT_NS / 1e9 + RATE_UNKNOWN * abs(r.x_ns - q1) / 1e9
        self.assertAlmostEqual(r.provable_half_width_s, expected, delta=1e-12)
        self.assertAlmostEqual(expected, 0.008001, delta=1e-12)
        self.assertGreater(expected, unmoved + RATE_UNKNOWN * abs(r.x_ns - 5_000_000) / 1e9)   # the old rule was shorter

    def test_break_discards_the_rate_and_restarts_acquisition(self):
        # C2: only the run's first windows are `acquiring`; those after a break are `reacquiring`,
        # which is information only (the invalidated window itself is neither)
        r, _ = evaluate(run(windows=14), invalid={6: "gap"})
        self.assertIsNone(r[6].rate); self.assertIsNone(r[7].rate)
        self.assertTrue(all(w.reacquiring for w in r[7:12]))
        self.assertFalse(any(w.reacquiring for w in r[:7] + r[12:]))
        self.assertFalse(any(w.acquiring for w in r[6:]))
        self.assertTrue(all(w.acquiring for w in r[:5])); self.assertFalse(r[5].acquiring)

    def test_invalidated_windows_stay_in_the_denominator_when_acquiring_is_skipped(self):
        # C2, the reviewer's check: 30 windows, 4 invalidated, a profile that skips acquiring windows
        from utc_quorum.acceptance import measure
        results, _ = evaluate(run(windows=30), invalid={7: "link_changed", 13: "gap", 19: "gap", 25: "clock_step"})
        judged = [r for r in results if not r.acquiring]
        self.assertEqual(len(judged), 25)
        self.assertEqual([r.index for r in judged], list(range(5, 30)))
        coverage = measure(results, skip_acquiring=True)["quorum_coverage_min"]
        self.assertAlmostEqual(coverage, 21 / 25)
        self.assertLess(coverage, 1.0)

    def test_window_claim_is_none_or_l1(self):
        # invalidated and unformed windows "none"; formed windows "L1"; never "L2"
        samples = [s for s in run() if not (120 * S <= s.q1_ns < 180 * S and s.server != "a.nist.gov")]
        results, _ = evaluate(samples, invalid={6: "gap"})
        self.assertFalse(results[2].formed)
        self.assertEqual([r.claim_level for r in results], ["L1", "L1", "none", "L1", "L1", "L1", "none", "L1"])
        self.assertTrue(all(r.formed == (r.claim_level == "L1") for r in results))
        v1 = [dataclasses.replace(s, schema="wht/ntp-exchange-v1", q1_ns=0, q4_ns=0, t2_ns=0, t3_ns=0) for s in run()]
        self.assertEqual({r.claim_level for r in evaluate(v1, invalid={2: "gap"})[0]}, {"L1", "none"})

    def test_bound_contains_the_estimate_and_is_never_tighter_than_the_overlap(self):
        v1 = [dataclasses.replace(s, schema="wht/ntp-exchange-v1", q1_ns=0, q4_ns=0, t2_ns=0, t3_ns=0,
                                  offset_s=s.server.startswith("b") * 0.0004) for s in run()]
        for samples in (run(), run(drift={"c.apple.com": 10e-6}), v1):
            for r in evaluate(samples)[0]:
                self.assertTrue(r.formed)
                self.assertGreaterEqual(r.bound_pieces, 1)
                self.assertLessEqual(r.bound_lo_s, 0.0); self.assertGreaterEqual(r.bound_hi_s, 0.0)
                self.assertEqual(r.provable_half_width_s, max(-r.bound_lo_s, r.bound_hi_s))
                self.assertGreaterEqual(r.provable_half_width_s, r.overlap_half_width_s)
                self.assertGreater(r.overlap_half_width_s, 0.0)

    def test_an_estimate_with_a_negative_half_width_is_left_out(self):
        # a server advertising a negative root distance supports no interval; the run still evaluates
        samples = [dataclasses.replace(s, root_disp_s=-0.01) if s.server == "c.apple.com" and 180 * S <= s.q1_ns < 240 * S
                   else s for s in run()]
        results, _ = evaluate(samples)
        self.assertEqual((results[3].voters, results[3].formed), (2, False))
        self.assertTrue(results[4].formed)

    def test_successful_sample_without_qpc_times_is_refused(self):
        # ok sample with q1_ns == 0 and q4_ns == 0 -> ValueError
        samples = run(windows=2)
        samples[4] = dataclasses.replace(samples[4], q1_ns=0, q4_ns=0)
        self.assertTrue(samples[4].ok)
        with self.assertRaisesRegex(ValueError, re.escape(samples[4].server)):
            evaluate(samples)


def common_drift(windows=10):
    """Three correct operators whose midpoints share one error, -4.7 ms in window 0 rising to
    +4.7 ms in window 9, inside +/-5 ms intervals (delay 10 ms). Every operator's best exchange
    is at second 0 of its window, 30 s before the window's midpoint."""
    out = []
    for w in range(windows):
        err = round(-4_700_000 + 9_400_000 * w / (windows - 1))
        for server in ("a.nist.gov", "b.navy.mil", "c.apple.com"):
            for sec in (0, 25, 50):
                out.append(ex(server, w * 60 + sec, 10 if sec == 0 else 30, err))
    out.append(ex("a.nist.gov", windows * 60, 10))
    return sorted(out, key=lambda s: s.q1_ns)


def truth_ns(x_ns):
    """UTC minus QPC at x_ns in the fixtures above (bias 0, drift 0)."""
    return O0 + round(RATE * x_ns)


class Bound(unittest.TestCase):
    def test_a_common_drifting_error_cannot_push_the_truth_out_of_the_bound(self):
        # C1, the reviewer's first check: the fitted rate is wrong by the error's drift and the
        # operators agree, so its stated error is the floor; the bound must still hold.
        results, _ = evaluate(common_drift())
        self.assertIsNotNone(results[-1].rate)
        for r in results:
            with self.subTest(window=r.index):
                self.assertTrue(r.formed)
                off = (truth_ns(r.x_ns) - r.o_ns) / 1e9      # truth minus the point estimate
                self.assertLessEqual(r.bound_lo_s, off)
                self.assertLessEqual(off, r.bound_hi_s)

    def test_the_bound_does_not_depend_on_the_fitted_rate(self):
        # C1 (d): b's best exchange is at the window midpoint, so the point estimate (b, the median
        # member) does not move with the rate; neither may the radius, whatever the rate and its error.
        def samples():
            out = []
            for w in range(4):
                for server, bias, best in [("a.nist.gov", 0, 0), ("b.navy.mil", 300_000, 30), ("c.apple.com", 600_000, 55)]:
                    for sec in sorted({0, 30, 55, best}):
                        q1 = w * 60 + sec - (0.005 if sec == 30 else 0)    # x = q1 + 5 ms: exactly 30 s
                        out.append(ex(server, q1, 10 if sec == best else 30, bias))
            return sorted(out + [ex("a.nist.gov", 240, 10)], key=lambda s: s.q1_ns)
        radii = []
        for fitted in [(RATE, 1e-6), (RATE, 50e-6), (0.0, 1e-6), (4e-5, 20e-6)]:
            with mock.patch("utc_quorum.windows.operator_rate", return_value=fitted):
                results, _ = evaluate(samples())
            self.assertTrue(all(r.formed and r.rate == fitted[0] for r in results))
            self.assertTrue(all(r.members == ["a.nist.gov", "b.navy.mil", "c.apple.com"] for r in results))
            radii.append([r.provable_half_width_s for r in results])
        for other in radii[1:]:
            for a, b in zip(radii[0], other):
                self.assertAlmostEqual(a, b, delta=1e-12)


class Origin(unittest.TestCase):
    def test_origin_is_where_cut_starts(self):
        from utc_quorum.windows import timescale_of, window_origin
        v2 = run(windows=2)
        self.assertEqual((window_origin(v2), timescale_of(v2)), (min(s.q1_ns for s in v2), "qpc"))
        v1 = [dataclasses.replace(s, schema="wht/ntp-exchange-v1", q1_ns=0, q4_ns=0) for s in v2]
        self.assertEqual((window_origin(v1), timescale_of(v1)), (min(s.t1_ns for s in v1), "system"))
        self.assertEqual(window_origin([]), 0)
