import dataclasses, json, tempfile, unittest
from pathlib import Path
from utc_quorum.exchange import SCHEMA, SCHEMA_V1, Sample
from utc_quorum.estimate import summarize
from utc_quorum.report import (LIMITS, acceptance_lines, agreement_lines, clip_invalidation, exploratory, invalidation,
                               is_exploratory, is_insufficient, legacy_widths, load_conditions, poll_period,
                               result_payload, run_reasons, run_start_ns, run_summary, server_rows)
from utc_quorum.windows import WindowResult

S = 10**9

def smp(server="a.nist.gov", rnd=0, t_s=0.0, ok=True, delay_s=0.01, schema=SCHEMA_V1):
    t, d = int(t_s * S), int(delay_s * S)
    v2 = schema == SCHEMA
    return Sample(server=server, ip="192.0.2.1", round=rnd, t1_ns=10**18 + t, t4_ns=10**18 + t + d if v2 else 0,
                  ok=ok, schema=schema, q1_ns=t + 5 * 10**12 if v2 else 0, q4_ns=t + 5 * 10**12 + d if v2 else 0,
                  delay_s=delay_s)

def snap(t_s, state="connected", link="aa"):
    return dict(t_ns=10**18 + int(t_s * S), q_ns=5 * 10**12 + int(t_s * S), state=state, link_id=link,
                band="5 GHz", channel=36)

class Period(unittest.TestCase):
    def test_manifest_wins(self):
        self.assertEqual(poll_period([smp(rnd=0), smp(rnd=1, t_s=10)], {"period_s": 4.0}), 4.0)

    def test_fallback_is_the_median_spacing_of_rounds_first_exchanges(self):
        rows = [smp(rnd=0, t_s=0), smp("b.x.org", 0, 1), smp(rnd=1, t_s=10), smp(rnd=2, t_s=21), smp(rnd=3, t_s=30)]
        self.assertEqual(poll_period(rows, None), 10.0)

    def test_one_round_has_no_period(self):
        self.assertIsNone(poll_period([smp(rnd=0), smp("b.x.org", 0, 1)], None))

class Invalid(unittest.TestCase):
    def test_gap_and_link_change_on_the_system_timescale(self):
        rows = [smp(rnd=i, t_s=t) for i, t in enumerate([0, 10, 20, 30, 40, 130, 140, 150])]
        snaps = [snap(0), snap(60), snap(100, link="bb"), snap(150, link="bb")]
        inv, unreadable = invalidation(rows, snaps, 10.0, 60.0)
        # Revision 2 (P15): the 40-130 s gap invalidates every window it overlaps, 0 included.
        # I4: the link change (between the 60 s and 100 s snapshots) is a span too; in window 1 it
        # competes with the gap, which started earlier (40 s), so window 1 is a gap.
        self.assertEqual((inv, unreadable), ({0: "gap", 1: "gap", 2: "gap"}, 0))

    def test_a_link_change_invalidates_every_window_between_the_two_snapshots(self):
        # I4: snapshots at 30 s and 200 s differ: windows 0 to 3 are all suspect
        rows = [smp(rnd=i, t_s=10 * i) for i in range(40)]
        snaps = [snap(30), snap(200, link="bb"), snap(260, link="bb")]
        self.assertEqual(invalidation(rows, snaps, 10.0, 60.0),
                         ({0: "link_changed", 1: "link_changed", 2: "link_changed", 3: "link_changed"}, 0))

    def test_a_snapshot_without_the_time_key_is_unreadable(self):
        # I4: on the system timescale the key is t_ns; a snapshot lacking it is counted, not read
        rows = [smp(rnd=i, t_s=10 * i) for i in range(12)]
        missing = {k: v for k, v in snap(40, link="bb").items() if k != "t_ns"}
        self.assertEqual(invalidation(rows, [snap(0), missing, snap(80)], 10.0, 60.0), ({}, 1))

    def test_unreadable_snapshots_are_dropped_not_read_as_a_change(self):
        rows = [smp(rnd=i, t_s=10 * i) for i in range(12)]
        snaps = [snap(0), snap(40, state=None, link=None), snap(80)]
        self.assertEqual(invalidation(rows, snaps, 10.0, 60.0), ({}, 1))

    def test_qpc_run_uses_qpc_times_and_finds_clock_steps(self):
        rows = [smp(rnd=i, t_s=10 * i, schema=SCHEMA) for i in range(12)]
        for i in (8, 9):                                                          # wall clock stepped 50 ms
            rows[i] = dataclasses.replace(rows[i], t1_ns=rows[i].t1_ns + 50_000_000, t4_ns=rows[i].t4_ns + 50_000_000)
        snaps = [snap(0), snap(30, link="bb")]
        inv, _ = invalidation(rows, snaps, 10.0, 60.0)
        self.assertEqual(inv, {0: "link_changed", 1: "clock_step"})

    def test_no_period_means_no_gap_check(self):
        rows = [smp(rnd=0, t_s=0), smp(rnd=0, t_s=500)]
        self.assertEqual(invalidation(rows, [], None, 60.0), ({}, 0))

class Tables(unittest.TestCase):
    def test_contamination_is_measured_against_the_servers_best(self):
        rows = [smp(delay_s=0.010), smp(delay_s=0.0105), smp(delay_s=0.020), smp(ok=False, delay_s=0.0)]
        self.assertEqual(server_rows(rows), [("a.nist.gov", 4, 1, 1 / 3)])

    def test_acceptance_lines_name_the_profile_and_keep_the_row_layout(self):
        args = (dict(a_min=0.99, b_max_ms=None), dict(a_min=0.995, b_max_ms=2.0),
                dict(a_min="FAIL", b_max_ms="no data"))
        lines = acceptance_lines(*args, profile_id="p/v1", declared_utc="2026-12-16T22:48:44Z", exploratory=False)
        self.assertEqual(lines[0], "\nacceptance profile p/v1, declared 2026-12-16T22:48:44Z")
        self.assertEqual(lines[1], "  a_min                      measured    0.9900   limit   0.995   FAIL")
        self.assertEqual(lines[2], "  b_max_ms                   measured         -   limit     2.0   no data")
        self.assertEqual(len(lines), 3)

    def test_exploratory_adds_a_second_header_line(self):
        lines = acceptance_lines(dict(a_min=0.99), dict(a_min=0.995), dict(a_min="FAIL"),
                                 profile_id="p/v1", declared_utc="2026-12-16T22:48:44Z", exploratory=True)
        self.assertEqual(lines[1], "exploratory: the profile was declared after this run started")
        self.assertTrue(lines[2].startswith("  a_min"))

    def test_agreement_lines_name_the_bound_and_the_overlap(self):
        def w(i, members, radius, overlap):
            return WindowResult(index=i, x_ns=0, timescale="qpc", formed=True, acquiring=False, invalidated="",
                                members=members, voters=3, provable_half_width_s=radius, offset_s=0.0, span_s=0.0005,
                                overlap_half_width_s=overlap, claim_level="L1")
        rs = [w(0, ["a", "b", "c"], 0.007, 0.003), w(1, ["a", "b"], 0.008, 0.002),
              WindowResult(index=2, x_ns=0, timescale="qpc", formed=False, acquiring=False, invalidated="gap")]
        lines = agreement_lines(rs, skip_acquiring=False)
        self.assertEqual(lines[0], "quorum formed in 2/3 windows; operators outvoted: 1")
        self.assertEqual(lines[2], "bound radius (majority-compatible) ms:  p50 7.000  max 8.000")
        self.assertEqual(lines[3], "tightest overlap half-width (not a bound) ms:  p50 2.000  max 3.000")
        self.assertEqual(lines[4], "all voters agreeing in 1 of 2 formed windows")
        self.assertTrue(lines[5].startswith("quorum median offset ms:"))

    def test_conditions_file_skips_bad_lines_with_a_warning(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.jsonl"
            p.write_text(json.dumps(snap(0)) + "\n{broken\n", encoding="utf-8")
            snaps, warnings = load_conditions(p)
            self.assertEqual((len(snaps), len(warnings)), (1, 1))
            self.assertEqual(load_conditions(Path(d) / "none.jsonl"), ([], []))

DECLARED = "2026-12-16T22:48:44Z"
DECLARED_NS = 1_797_461_324 * S   # 2026-12-16T22:48:44Z

class Exploratory(unittest.TestCase):
    def test_profile_declared_after_the_start_is_exploratory(self):
        self.assertTrue(exploratory(DECLARED, DECLARED_NS - 30 * 60 * S))
        self.assertFalse(exploratory(DECLARED, DECLARED_NS + 86400 * S))

    def test_a_run_that_starts_at_the_declaration_is_not_exploratory(self):
        self.assertFalse(exploratory(DECLARED, DECLARED_NS))
        self.assertTrue(exploratory(DECLARED, DECLARED_NS - 1))

    def test_declared_time_must_end_in_z(self):
        with self.assertRaises(ValueError):
            exploratory("2026-12-16T22:48:44", DECLARED_NS)

    def test_run_start_is_the_manifest_time_else_the_first_exchange(self):
        rows = [smp(t_s=5)]
        self.assertEqual(run_start_ns(rows, {"started_utc": "2026-12-16T22:48:44Z"}), DECLARED_NS)
        self.assertEqual(run_start_ns(rows, None), rows[0].t1_ns)
        self.assertEqual(run_start_ns(rows, {"started_utc": "garbage"}), rows[0].t1_ns)
        self.assertEqual(run_start_ns(rows, {}), rows[0].t1_ns)

class Reasons(unittest.TestCase):
    """I3: run preconditions, and what makes a result exploratory."""
    BASE = dict(declared_late=False, window_s=60.0, judged=30, min_windows=30, qpc=False, readable_snapshots=0)

    def reasons(self, **kw):
        return run_reasons(**{**self.BASE, **kw})

    def test_a_run_meeting_every_precondition_has_no_reasons(self):
        self.assertEqual(self.reasons(), [])
        self.assertEqual(self.reasons(qpc=True, readable_snapshots=1), [])

    def test_each_reason(self):
        self.assertEqual(self.reasons(declared_late=True), ["exploratory: the profile was declared after this run started"])
        self.assertEqual(self.reasons(window_s=30.0), ["exploratory: window is not the declared 60 s"])
        self.assertEqual(self.reasons(judged=29), ["insufficient evidence: 29 judged windows, minimum 30"])
        self.assertEqual(self.reasons(qpc=True), ["link continuity was not checked"])

    def test_exploratory_and_insufficient_are_told_apart(self):
        both = self.reasons(declared_late=True, window_s=30.0, judged=2, qpc=True)
        self.assertEqual(len(both), 4)
        self.assertTrue(is_exploratory(both) and is_insufficient(both))
        self.assertFalse(is_insufficient(self.reasons(declared_late=True, window_s=30.0)))
        self.assertFalse(is_exploratory(self.reasons(judged=2, qpc=True)))
        self.assertTrue(is_insufficient(self.reasons(qpc=True)))


class Payload(unittest.TestCase):
    def test_limits_reasons_and_legacy_widths_are_recorded(self):
        # I10, I3
        self.assertEqual(LIMITS[:2], ["conditions are sampled once per 60 s; a change of association between two "
                                      "snapshots would not be seen",
                                      "one host, one network, one access point: the result does not generalise"])
        # second review: every result also states what its bound is conditional on, and that agreement is not UTC
        self.assertEqual(len(LIMITS), 4)
        self.assertIn("100 ppm", LIMITS[2])
        self.assertIn("agreement among servers is not accuracy against UTC", LIMITS[3])
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "r.jsonl"; run.write_text("{}\n", encoding="utf-8")
            p = result_payload(run_path=run, profile_id="p/v1",
                               profile=dict(declared_utc="x", timescale="system", skip_acquiring=False, criteria={}),
                               window_s=60.0, measured={}, verdicts={}, n_windows=2, n_formed=2, n_tail=0, invalid={},
                               unreadable=0, warnings=[], code={}, exploratory=False, outcome=3, judged_windows=2,
                               min_windows=30, reasons=["insufficient evidence: 2 judged windows, minimum 30"],
                               legacy_widths=True)
        self.assertEqual((p["limits"], p["legacy_widths"], p["judged_windows"], p["min_windows"]), (LIMITS, True, 2, 30))
        self.assertEqual(p["reasons"], ["insufficient evidence: 2 judged windows, minimum 30"])

    def test_legacy_widths_means_a_successful_v1_exchange(self):
        self.assertTrue(legacy_widths([smp()]))
        self.assertFalse(legacy_widths([smp(schema=SCHEMA)]))
        self.assertFalse(legacy_widths([smp(ok=False)]))


class Clipping(unittest.TestCase):
    def test_indices_at_or_beyond_the_complete_windows_are_dropped(self):
        inv = {0: "gap", 58: "link_changed", 59: "gap", 61: "gap"}
        self.assertEqual(clip_invalidation(inv, 59), {0: "gap", 58: "link_changed"})
        self.assertEqual(clip_invalidation({}, 0), {})
        self.assertEqual(clip_invalidation({0: "gap"}, 0), {})

def run_of_three():
    """Three operators; each one's minimum-delay exchange (delay 10 ms) is at 0, 100 and 2500 s."""
    def three(server, offset, best_t):
        rows = [smp(server, 0, best_t, delay_s=0.01), smp(server, 1, best_t + 7, delay_s=0.02),
                smp(server, 2, best_t + 14, delay_s=0.03)]
        rows[0].offset_s = offset
        for r in rows[1:]:
            r.offset_s = offset + 0.0005
        for r in rows:
            r.stratum = 1
        return rows
    return {"a.nist.gov": three("a.nist.gov", 0.001, 0), "b.usno.navy.mil": three("b.usno.navy.mil", 0.002, 100),
            "c.cloudflare.com": three("c.cloudflare.com", 0.003, 2500)}

class WholeRunSummary(unittest.TestCase):
    def setUp(self):
        self.samples = run_of_three()
        self.ests = [e for e in (summarize(n, self.samples[n]) for n in self.samples) if e]
        self.lines = run_summary(self.ests, self.samples)

    def test_members_bound_overlap_span_and_the_closing_caveat(self):
        self.assertEqual(self.lines[0], "quorum of 3: a.nist.gov, b.usno.navy.mil, c.cloudflare.com")
        # intervals +/- 5 ms about 1, 2, 3 ms: two of three agree on [-3, 7] ms. I9: taken at different
        # times, so this is not a bound and carries no radius
        self.assertEqual(self.lines[1], "  overlap region of each voter's best exchange: [-3.000, +7.000] ms "
                                        "(taken up to 2500.0 s apart; not a bound at any one instant)")
        self.assertEqual(self.lines[2], "  tightest overlap (not a bound): [-2.000, +6.000] ms")
        self.assertEqual(self.lines[3], "  selected exchanges span 2500.0 s of the run")
        self.assertEqual(self.lines[4], "  this summary compares exchanges taken at different times; "
                                        "use analyze.py for per-window results")

    def test_old_wording_is_gone(self):
        text = "\n".join(self.lines)
        self.assertNotIn("provable", text)
        self.assertNotIn("agreement:", text)
        self.assertNotIn("majority-compatible", text)
        self.assertNotIn("radius", text)

    def test_the_selected_exchange_is_the_smallest_delay_among_usable_ones(self):
        self.samples["a.nist.gov"][1].delay_s = 0.001      # now this later exchange is the selected one
        ests = [summarize(n, self.samples[n]) for n in self.samples]
        lines = run_summary(ests, self.samples)
        # a's selection moved from 0 s to 7 s, so the span is 2500 - 7
        self.assertIn("  selected exchanges span 2493.0 s of the run", lines)

    def test_declined_quorum(self):
        two = {k: v for k, v in list(self.samples.items())[:2]}
        ests = [summarize(n, two[n]) for n in two]
        self.assertEqual(run_summary(ests, two)[0], "quorum: declined (too few eligible operators, or no majority overlap)")

if __name__ == "__main__":
    unittest.main()
