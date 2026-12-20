"""The QPC bound, checked against an exact oracle written apart from the implementation.

Second review, finding A: each end of a causal interval must be carried to the evaluation instant
from the counter reading it was observed at (the lower end at q4, the upper end at q1), not from
the exchange's midpoint. Finding B: which host stands for an operator in the bound may not depend
on anything fitted. Every fixture here is synthetic; no packet is sent.
"""
import dataclasses
import itertools
import json
import math
import random
import struct
import tempfile
import unittest
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from unittest import mock

from utc_quorum.clockmodel import RATE_UNKNOWN_PPM, growth_ns
from utc_quorum.estimate import QUANT_NS, Estimate, allowance_ns, operator, summarize
from utc_quorum.exchange import SCHEMA, Sample, build_request, load_run, parse_reply, to_ntp
from utc_quorum.windows import WindowResult, _vote_qpc, conservative_interval, evaluate

S, MS, US = 10**9, 10**6, 10**3
O0 = 1_800_000_000 * S          # UTC minus QPC at counter zero
B = Fraction(RATE_UNKNOWN_PPM, 10**6)
ADDRESS = {"a.nist.gov": "192.0.2.1", "a2.nist.gov": "192.0.2.2", "b.navy.mil": "192.0.2.3",
           "b2.navy.mil": "192.0.2.4", "c.apple.com": "192.0.2.5", "d.example.org": "192.0.2.6",
           "e.example.net": "192.0.2.7"}


def truth(q, ppm=0):
    """UTC at counter reading q, in ns: UTC minus QPC changes by exactly `ppm` parts per million."""
    return O0 + q + (q * ppm) // 10**6


def sample(server, rnd, q1, q4, t2, t3, ppm=0, root_disp=0.0, root_delay=0.0):
    t1, t4 = truth(q1, ppm), truth(q4, ppm)
    return Sample(schema=SCHEMA, server=server, ip=ADDRESS[server], round=rnd, t1_ns=t1, t4_ns=t4,
                  q1_ns=q1, q4_ns=q4, t2_ns=t2, t3_ns=t3, ok=True, stratum=1, root_delay_s=root_delay,
                  root_disp_s=root_disp, offset_s=((t2 - t1) + (t3 - t4)) / 2e9,
                  delay_s=((q4 - q1) - (t3 - t2)) / 1e9)


def exchange(server, rnd, q1, span, dwell=0, up=None, ppm=0, bias=0, root_disp=0.0, root_delay=0.0):
    """One exchange with a server whose stamps are true UTC plus `bias`. The request arrives `up`
    ns of counter time after q1 (default: half of what the dwell leaves) and the reply leaves
    `dwell` ns of counter time later, so causality holds exactly whatever the rate."""
    q4 = q1 + span
    up = (span - dwell) // 2 if up is None else up
    assert 0 <= up and up + dwell <= span, "fixture breaks causality"
    return sample(server, rnd, q1, q4, truth(q1 + up, ppm) + bias, truth(q1 + up + dwell, ppm) + bias,
                  ppm, root_disp, root_delay)


# ---------------------------------------------------------------- the oracle

def oracle_interval(s, x):
    """[lower, upper] for UTC minus QPC at counter instant x from one exchange, as exact fractions
    rounded outward to whole ns: lower from (t3, q4), upper from (t2, q1)."""
    e = Fraction(s.root_delay_s) / 2 + Fraction(s.root_disp_s)
    e = -((-e * 10**9) // 1) + QUANT_NS                       # ceil, then the declared allowance
    grow = lambda d: -((-B * abs(d)) // 1)                    # noqa: E731  ceil
    return int(s.t3_ns - s.q4_ns - e - grow(x - s.q4_ns)), int(s.t2_ns - s.q1_ns + e + grow(x - s.q1_ns))


def oracle_bound(window, x):
    """(lowest end, highest end, pieces) of where a majority of operators' intervals overlap, by
    brute force over every majority-sized group, or None with fewer than three operators."""
    best = {}
    for s in window:                                          # the minimum-delay exchange per server
        if s.ok and (s.server not in best or s.delay_s < best[s.server].delay_s):
            best[s.server] = s
    chosen = {}
    for server in sorted(best):                               # narrowest per operator, first name on a tie
        lo, hi = oracle_interval(best[server], x)
        op = operator(server)
        if op not in chosen or hi - lo < chosen[op][1] - chosen[op][0]:
            chosen[op] = (lo, hi, server)
    if len(chosen) < 3:
        return None
    need = len(chosen) // 2 + 1
    parts = []
    for group in itertools.combinations(chosen.values(), need):
        lo, hi = max(g[0] for g in group), min(g[1] for g in group)
        if lo <= hi:
            parts.append((lo, hi))
    if not parts:
        return None
    merged = []
    for lo, hi in sorted(parts):
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged[0][0], merged[-1][1], len(merged), sorted(c[2] for c in chosen.values())


def windows_of(samples, width=60 * S):
    first = min(s.q1_ns for s in samples)
    out = {}
    for s in samples:
        out.setdefault((s.q1_ns - first) // width, []).append(s)
    return first, out


class Arithmetic(unittest.TestCase):
    def test_growth_is_the_exact_ceiling(self):
        self.assertEqual([growth_ns(d) for d in (0, 1, 9_999, 10_000, 10_001, -10_001, 30 * S)],
                         [0, 1, 1, 1, 2, 2, 3_000_000])
        for d in (1, 7, 12_345, 999_999_999, 10**13 + 1):
            self.assertEqual(growth_ns(d), -((-B * d) // 1))

    def test_allowance_is_root_distance_rounded_up_plus_the_declared_quantisation(self):
        self.assertEqual(allowance_ns(0.0, 0.0), QUANT_NS)
        self.assertEqual(allowance_ns(0.0, 1 / 65536), 15_259 + QUANT_NS)        # 15258.79 ns, rounded up
        self.assertEqual(allowance_ns(3 / 65536, 1 / 65536), 38_147 + QUANT_NS)  # 1.5/65536 s + 1/65536 s

    def test_each_end_grows_from_its_own_reading(self):
        # odd-nanosecond span, a long server dwell, and the instant before, inside and after the exchange
        s = exchange("a.nist.gov", 0, q1=100 * S + 1, span=999_999_999, dwell=999_600_001, root_disp=1 / 65536)
        e = summarize("a.nist.gov", [s, dataclasses.replace(s, round=1, delay_s=1.0), dataclasses.replace(s, round=2, delay_s=1.0)])
        self.assertEqual((e.q_upper_ns, e.q_lower_ns), (s.q1_ns, s.q4_ns))
        allowance = 15_259 + QUANT_NS
        for x in (s.q1_ns - 9 * S - 3, s.q1_ns, s.q1_ns + 400 * MS + 1, s.q4_ns, s.q4_ns + 9 * S + 7):
            with self.subTest(x=x - s.q1_ns):
                lo, hi = conservative_interval(e, x)
                self.assertEqual(lo, s.t3_ns - s.q4_ns - allowance - growth_ns(x - s.q4_ns))
                self.assertEqual(hi, s.t2_ns - s.q1_ns + allowance + growth_ns(x - s.q1_ns))
                self.assertEqual((lo, hi), oracle_interval(s, x))

    def test_the_far_end_gets_the_full_client_span(self):
        # the defect: growing both ends from the midpoint left the far end short by B * span / 2
        s = exchange("a.nist.gov", 0, q1=100 * S, span=S, dwell=999_600_000)
        e = summarize("a.nist.gov", [s] * 3)
        x = s.q4_ns + 9 * S
        from_midpoint = s.t2_ns - s.q1_ns + QUANT_NS + growth_ns(x - (s.q1_ns + s.q4_ns) // 2)
        self.assertEqual(conservative_interval(e, x)[1] - from_midpoint, 50 * US)

    def test_an_estimate_stated_directly_at_an_instant_keeps_both_ends_there(self):
        e = Estimate("a.nist.gov", 1, False, 6, 0.0, 0.001, x_ns=31 * S, o_ns=O0, half_width_qpc_s=0.0015)
        h = half_ns(1.5)
        self.assertIn(h, (1_500_000, 1_500_001))             # the float 0.0015 is a hair above 1.5 ms
        self.assertEqual(conservative_interval(e, 31 * S), (O0 - h, O0 + h))
        self.assertEqual(conservative_interval(e, 1 * S), (O0 - h - 3_000_000, O0 + h + 3_000_000))


def stress(ppm, dwell=999_600_000, shift=0, flat=False):
    """Three correct servers for seven minutes. In minute 5 each server's cleanest exchange takes
    one second of client time, almost all of it server dwell, about 10 s before the minute's
    midpoint (`shift` moves it). Everywhere else the path is 40 ms and symmetric, so the fitted
    rate follows the truth; with `flat` the other paths are 80 to 90 ms and so uneven that every
    midpoint shows one constant offset, so the fitted rate is zero whatever the truth is (the
    second review's construction)."""
    rows = []
    for rnd in range(43):
        for i, server in enumerate(("a.nist.gov", "b.navy.mil", "c.apple.com")):
            target = 320 * S + 900 * MS + i * 1_200 * MS + shift      # the run starts at counter 1 s
            if rnd == 32:
                rows.append(exchange(server, rnd, target, S, dwell, up=20 * US, ppm=ppm))
            elif flat:
                q1 = S + 10 * rnd * S + 200 * i * MS
                q4 = q1 + (80 if rnd % 6 == 0 else 90) * MS
                t = (q1 + q4) // 2 + truth(target, ppm) - target - 180 * US
                assert truth(q1, ppm) <= t <= truth(q4, ppm), "fixture breaks causality"
                rows.append(sample(server, rnd, q1, q4, t, t, ppm))
            else:
                rows.append(exchange(server, rnd, S + 10 * rnd * S + 200 * i * MS, 40 * MS, ppm=ppm))
    return rows


def radius_ns(r):
    """The reported radius in whole ns, rounded up (it is a float already rounded outward, so
    this is the exact radius or 1 ns more)."""
    return math.ceil(r.provable_half_width_s * 1e9)


def half_ns(half_ms):
    """What a half-width given as a float of seconds is taken as: its exact value rounded up."""
    return math.ceil(Fraction(half_ms / 1e3) * 10**9)


class Containment(unittest.TestCase):
    """The truth must lie inside the reported bound whenever every server is right and the
    counter's rate error is inside the declared limit. A quorum must still form."""

    def check(self, rows, ppm, index):
        results, _ = evaluate(rows)
        r = results[index]
        self.assertTrue(r.formed, "a valid window must still form a quorum")
        self.assertEqual(r.claim_level, "L1")
        theta = truth(r.x_ns, ppm) - r.x_ns                       # UTC minus QPC at the evaluation instant
        self.assertLessEqual(r.bound_lo_ns, theta)
        self.assertLessEqual(theta, r.bound_hi_ns)
        self.assertLessEqual(abs(theta - r.o_ns), radius_ns(r))
        self.assertGreaterEqual(radius_ns(r), max(r.o_ns - r.bound_lo_ns, r.bound_hi_ns - r.o_ns))
        self.assertLessEqual(math.floor(r.bound_lo_s * 1e9), theta - r.o_ns)     # the float pair encloses too
        self.assertGreaterEqual(math.ceil(r.bound_hi_s * 1e9), theta - r.o_ns)
        return r, theta

    def test_a_long_server_dwell_with_the_rate_at_either_edge_of_the_limit(self):
        for ppm in (99, -99, 100, -100, 0):
            for flat in (False, True):
                with self.subTest(ppm=ppm, flat=flat):
                    r, theta = self.check(stress(ppm, flat=flat), ppm, 5)
                    first, wins = windows_of(stress(ppm, flat=flat))
                    self.assertEqual((r.bound_lo_ns, r.bound_hi_ns, r.bound_pieces, r.bound_voters),
                                     oracle_bound(wins[5], r.x_ns))

    def test_the_selected_exchange_before_and_after_the_evaluation_instant(self):
        for shift in (0, 19 * S):          # about 10 s before the midpoint, then about 9 s after it
            for ppm in (99, -99):
                for flat in (False, True):
                    with self.subTest(shift=shift, ppm=ppm, flat=flat):
                        self.check(stress(ppm, shift=shift, flat=flat), ppm, 5)

    def test_the_second_review_s_case_crosses_one_millisecond(self):
        # measured before the correction: radius 995.259 us, truth 1001.701 us from the estimate
        r, theta = self.check(stress(99, flat=True), 99, 5)
        self.assertLess(abs(r.rate), 1e-6)                      # the fitted rate sees nothing of the 99 ppm
        self.assertGreater(abs(theta - r.o_ns), 1_000_000)
        self.assertGreater(r.provable_half_width_s, 0.001)
        self.assertLess(r.provable_half_width_s, 0.00105)       # not a blanket widening: 50 us and the allowance

    def test_an_ordinary_exchange_is_widened_by_microseconds_only(self):
        # positive control near the 1 ms line: 40 ms paths, 99 ppm, every window forms and the
        # bound is the oracle's; the endpoint rule costs B * span / 2 = 2 us against the old rule
        rows = [r for r in stress(99) if r.round != 32]
        results, _ = evaluate(rows)
        first, wins = windows_of(rows)
        for r in results:
            with self.subTest(window=r.index):
                self.assertTrue(r.formed)
                self.assertEqual((r.bound_lo_ns, r.bound_hi_ns, r.bound_pieces, r.bound_voters), oracle_bound(wins[r.index], r.x_ns))
                theta = truth(r.x_ns, 99) - r.x_ns
                self.assertTrue(r.bound_lo_ns <= theta <= r.bound_hi_ns)

    def test_through_the_packet_parser_and_the_loader(self):
        rows = []
        for s in stress(99):
            _, origin = build_request(s.t1_ns)
            raw = bytearray(48)
            raw[:2] = bytes([0x24, 1])
            struct.pack_into("!II", raw, 4, 0, 1)                                  # root dispersion 1/65536 s
            struct.pack_into("!8I", raw, 16, *to_ntp(s.t2_ns - S), *origin, *to_ntp(s.t2_ns), *to_ntp(s.t3_ns))
            rows.append(parse_reply(bytes(raw), origin, server=s.server, ip=s.ip, rnd=s.round, t1_ns=s.t1_ns,
                                    t4_ns=s.t4_ns, q1_ns=s.q1_ns, q4_ns=s.q4_ns))
        self.assertTrue(all(r.ok for r in rows))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "run.jsonl"
            path.write_text("".join(json.dumps(asdict(r)) + "\n" for r in rows), encoding="utf-8")
            loaded, warnings = load_run(path)
        self.assertEqual(warnings, [])
        self.check(loaded, 99, 5)


class Oracle(unittest.TestCase):
    """Deterministic pseudo-random runs: several hosts per operator, uneven paths, a rate inside the
    limit that changes sign, an outage, shuffled records. The bound must equal the oracle exactly."""

    HOSTS = ("a.nist.gov", "a2.nist.gov", "b.navy.mil", "b2.navy.mil", "c.apple.com", "d.example.org", "e.example.net")

    def build(self, seed):
        rng = random.Random(seed)
        ppm = rng.choice((-99, -37, 0, 41, 99))
        rows = []
        for rnd in range(49):
            for i, server in enumerate(self.HOSTS):
                if server == "d.example.org" and 180 <= rnd * 10 < 300:      # an outage of two minutes
                    continue
                span = rng.randrange(2 * MS, 80 * MS) | 1                    # odd spans
                dwell = rng.randrange(0, span // 2)
                up = rng.randrange(0, span - dwell + 1)
                rows.append(exchange(server, rnd, 10 * rnd * S + i * 300 * MS + rng.randrange(0, 50 * MS), span, dwell, up,
                                     ppm=ppm, root_disp=rng.randrange(0, 40) / 65536, root_delay=rng.randrange(0, 40) / 65536))
        return ppm, rows

    def test_bounds_equal_the_oracle_and_contain_the_truth(self):
        formed = 0
        for seed in range(12):
            ppm, rows = self.build(seed)
            first, wins = windows_of(rows)
            shuffled = rows[:]
            random.Random(seed + 100).shuffle(shuffled)
            for ordered in (rows, shuffled):
                results, _ = evaluate(ordered)
                for r in results:
                    expect = oracle_bound(wins[r.index], r.x_ns)
                    with self.subTest(seed=seed, window=r.index, shuffled=ordered is shuffled):
                        if not r.formed:
                            continue
                        formed += 1
                        self.assertEqual((r.bound_lo_ns, r.bound_hi_ns, r.bound_pieces, r.bound_voters), expect)
                        theta = truth(r.x_ns, ppm) - r.x_ns
                        self.assertTrue(r.bound_lo_ns <= theta <= r.bound_hi_ns)
                        self.assertLessEqual(abs(theta - r.o_ns), radius_ns(r))
        self.assertGreater(formed, 150, "the fixtures must mostly form quorums")

    def test_a_wrong_minority_cannot_push_the_truth_out(self):
        # two of five operators 30 ms off, in opposite directions: the majority still holds the truth
        for seed in range(4):
            ppm, rows = self.build(seed)
            wrong = {"d.example.org": 30 * MS, "e.example.net": -30 * MS}
            rows = [dataclasses.replace(s, t2_ns=s.t2_ns + wrong[s.server], t3_ns=s.t3_ns + wrong[s.server])
                    if s.server in wrong else s for s in rows]
            for r in evaluate(rows)[0]:
                if r.formed:
                    theta = truth(r.x_ns, ppm) - r.x_ns
                    self.assertTrue(r.bound_lo_ns <= theta <= r.bound_hi_ns, (seed, r.index))


class OperatorCondition(unittest.TestCase):
    """What "a majority of operators are right" has to mean. The narrowest host speaks for its
    operator, so an operator is right only if that host is; one wrong host advertising a small
    root distance makes its whole operator wrong. Found by the independent oracle check: three of
    five hosts right, and a right host at every operator, is not the condition."""

    def rows(self, wrong):
        out = []
        for rnd in range(14):                                     # 130 s: two complete windows
            q1 = S + rnd * 10 * S
            for i, name in enumerate(("a.nist.gov", "a2.nist.gov", "b.navy.mil", "b2.navy.mil", "c.apple.com")):
                narrow = name in ("a2.nist.gov", "b2.navy.mil")
                out.append(exchange(name, rnd, q1 + i * 200 * MS, 10 * MS, bias=30 * MS if name in wrong else 0,
                                    root_disp=0.0 if narrow or name == "c.apple.com" else 0.004))
        return out

    def first(self, wrong):
        r = evaluate(self.rows(wrong))[0][0]
        self.assertTrue(r.formed)
        return r, truth(r.x_ns) - r.x_ns

    def test_control_one_operator_with_a_wrong_narrow_host_is_outvoted(self):
        r, theta = self.first({"b2.navy.mil"})
        self.assertIn("b2.navy.mil", r.bound_voters)              # the wrong host does speak for navy.mil
        self.assertTrue(r.bound_lo_ns <= theta <= r.bound_hi_ns)

    def test_two_operators_each_with_a_wrong_narrow_host_are_a_wrong_majority(self):
        # three of five hosts are right and every operator has a right host; the bound still
        # misses, because two of the three operators are spoken for by a wrong host
        r, theta = self.first({"a2.nist.gov", "b2.navy.mil"})
        self.assertEqual(sorted(r.bound_voters), ["a2.nist.gov", "b2.navy.mil", "c.apple.com"])
        self.assertLess(theta, r.bound_lo_ns)
        self.assertGreater(r.bound_lo_ns - theta, 20 * MS)


def stated(name, x_s, half_ms, o_ns=O0):
    return Estimate(name, 1, False, 6, 0.0, half_ms / 1e3, x_ns=x_s * S, o_ns=o_ns, half_width_qpc_s=half_ms / 1e3)


def vote(observations, rate=0.0, rate_err=1e-6, x_s=31):
    w = WindowResult(index=0, x_ns=x_s * S, timescale="qpc", formed=False, acquiring=False, invalidated="",
                     rate=rate, rate_err=rate_err)
    _vote_qpc(w, observations)
    return w


class Representatives(unittest.TestCase):
    """Finding B: the host that stands for an operator in the bound is chosen from the conservative
    intervals alone. The fitted rate and its spread choose only the point estimate's voters."""

    HOSTS = [("early.a.test", 1, 1), ("near.a.test", 31, 1.5), ("only.b.test", 31, .5), ("only.c.test", 31, 10)]

    def test_the_slope_spread_cannot_change_the_absolute_ends(self):
        # before the correction: +/-4.0 ms at a spread of 1 ppm, +/-1.5 ms at 50 ppm
        seen = []
        for spread in (1e-6, 50e-6):
            w = vote([stated(*h) for h in self.HOSTS], rate_err=spread)
            self.assertTrue(w.formed)
            seen.append((w.bound_lo_ns, w.bound_hi_ns, w.bound_voters))
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(seen[0], (O0 - half_ns(1.5), O0 + half_ns(1.5), ["near.a.test", "only.b.test", "only.c.test"]))

    def test_point_voters_and_bound_voters_are_recorded_apart(self):
        w = vote([stated(*h) for h in self.HOSTS], rate_err=1e-6)
        self.assertEqual(w.point_voters, ["early.a.test", "only.b.test", "only.c.test"])   # fitted: 1 ms + 30 us wins
        self.assertEqual(w.bound_voters, ["near.a.test", "only.b.test", "only.c.test"])    # conservative: 1 ms + 3 ms loses

    def test_the_fitted_rate_moves_the_centre_and_not_the_ends(self):
        # R44, made strict: the radius may follow the centre; the absolute ends may not move at all
        hosts = [("early.a.test", 1, 1), ("near.a.test", 31, 1.5), ("only.b.test", 11, .5), ("only.c.test", 31, 10)]
        ends, centres, radii = set(), set(), set()
        for rate in (0.0, 2e-5, -4e-5):
            w = vote([stated(*h) for h in hosts], rate=rate, rate_err=1e-6)
            self.assertTrue(w.formed)
            ends.add((w.bound_lo_ns, w.bound_hi_ns))
            centres.add(w.o_ns)
            radii.add(radius_ns(w))
            self.assertIn(radius_ns(w) - max(w.o_ns - w.bound_lo_ns, w.bound_hi_ns - w.o_ns), (0, 1))
        self.assertEqual(ends, {(O0 - half_ns(.5) - 2_000_000, O0 + half_ns(.5) + 2_000_000)})
        self.assertEqual(len(centres), 3, "the fixture must move the centre, or the test shows nothing")
        self.assertEqual(len(radii), 3)

    def test_the_order_of_the_hosts_does_not_matter(self):
        ends = {(w.bound_lo_ns, w.bound_hi_ns, tuple(w.bound_voters))
                for order in itertools.permutations(self.HOSTS)
                for w in [vote([stated(*h) for h in order])]}
        self.assertEqual(len(ends), 1)

    def test_a_tie_goes_to_the_host_name_that_sorts_first(self):
        # two hosts of one operator, equally wide at the instant, centred 1 ms apart
        hosts = [stated("z.a.test", 31, 2, O0 + 1_000_000), stated("b.a.test", 31, 2, O0),
                 stated("only.b.test", 31, 2, O0), stated("only.c.test", 31, 2, O0)]
        for order in (hosts, hosts[::-1]):
            w = vote(order)
            self.assertEqual(w.bound_voters, ["b.a.test", "only.b.test", "only.c.test"])
            self.assertEqual((w.bound_lo_ns, w.bound_hi_ns), (O0 - half_ns(2), O0 + half_ns(2)))

    def test_a_host_switch_follows_the_conservative_width(self):
        # as the instant moves away from the early host its conservative interval widens past the near one
        hosts = [stated("early.a.test", 1, 1), stated("near.a.test", 11, 1.5), stated("only.b.test", 11, .5), stated("only.c.test", 11, 10)]
        self.assertEqual(vote(hosts, x_s=5).bound_voters[0], "early.a.test")     # 1 + 0.4 ms against 1.5 + 0.6 ms
        self.assertEqual(vote(hosts, x_s=11).bound_voters[0], "near.a.test")     # 1 + 1.0 ms against 1.5 ms

    def test_disjoint_groups_are_reported_as_pieces_inside_one_enclosing_interval(self):
        hosts = [stated("a.a.test", 31, 1, O0), stated("b.b.test", 31, 1, O0 + 500_000),
                 stated("c.c.test", 31, 1, O0 + 10_000_000), stated("d.d.test", 31, 1, O0 + 10_500_000),
                 stated("e.e.test", 31, 30, O0 + 5_000_000)]
        w = vote(hosts)
        self.assertTrue(w.formed)
        self.assertEqual(w.bound_pieces, 2)
        self.assertEqual((w.bound_lo_ns, w.bound_hi_ns), (O0 + 500_000 - half_ns(1), O0 + 10_000_000 + half_ns(1)))

    def test_evaluate_gives_the_same_ends_whatever_was_fitted(self):
        # two hosts per operator at different distances from the instant, so the centre moves with the rate
        rows = []
        for rnd in range(25):
            for i, server in enumerate(("a.nist.gov", "a2.nist.gov", "b.navy.mil", "b2.navy.mil", "c.apple.com")):
                rows.append(exchange(server, rnd, 10 * rnd * S + i * 900 * MS, (10 + 7 * i) * MS, ppm=20))
        seen = []
        for fitted in [(2e-5, 1e-6), (2e-5, 50e-6), (0.0, 1e-6), (-6e-5, 20e-6)]:
            with mock.patch("utc_quorum.windows.operator_rate", return_value=fitted):
                results, _ = evaluate(rows)
            self.assertTrue(all(r.formed for r in results))
            seen.append([(r.bound_lo_ns, r.bound_hi_ns, r.bound_voters) for r in results])
        self.assertTrue(all(s == seen[0] for s in seen[1:]))


if __name__ == "__main__":
    unittest.main()
