import tempfile, unittest
from pathlib import Path
import hashlib
import json
from utc_quorum.acceptance import (MIN_AGREEING, MIN_WINDOWS, PROFILES, below_minimum, judge, judged_windows, measure,
                                   min_agreeing, outcome, rank, store_result, write_result)
from utc_quorum.windows import WindowResult

def W(i, formed=True, span=0.0005, acquiring=False, biases=None, members=("a", "b", "c")):
    return WindowResult(index=i, x_ns=0, timescale="system", formed=formed, acquiring=acquiring, invalidated="",
                        members=list(members) if formed else [], voters=3, provable_half_width_s=0.005,
                        o_ns=None, offset_s=0.0 if formed else None, span_s=span if formed else None,
                        biases_s=biases or {}, rate=None, claim_level="L1" if formed else "none", half_width_cal_s=None)

class Acceptance(unittest.TestCase):
    def test_v1_profile_is_exactly_as_declared(self):
        p = PROFILES["wht/utc-quorum-acceptance-v1"]
        self.assertEqual(p["criteria"], dict(quorum_coverage_min=0.995, span_under_1ms_min=0.95,
                                             span_max_ms=2.0, voter_bias_range_max_ms=0.5))
        self.assertEqual((p["timescale"], p["skip_acquiring"]), ("system", False))
        self.assertEqual(p["declared_utc"], "2026-12-16T22:48:44Z")
        # the digest every result under this profile carries: the profile holds these keys and no other
        self.assertEqual(hashlib.sha256(json.dumps(p, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                         "6562d47e6df667025bb57eacd09b2de82efc111165953f8b0bfa614188d2df7a")



    def test_outcome(self):
        self.assertEqual(outcome({"a": "PASS", "b": "PASS"}), 0)
        self.assertEqual(outcome({"a": "PASS", "b": "FAIL", "c": "no data"}), 1)
        self.assertEqual(outcome({"a": "PASS", "b": "no data"}), 3)
        self.assertEqual(outcome({"a": "PASS", "b": "not declared"}), 3)
        self.assertEqual(outcome({}), 3)

    def test_an_unmet_precondition_makes_a_pass_3_but_leaves_a_fail_1(self):
        # I3
        self.assertEqual(MIN_WINDOWS, 30)
        self.assertEqual(outcome({"a": "PASS", "b": "PASS"}, insufficient=True), 3)
        self.assertEqual(outcome({"a": "PASS", "b": "FAIL"}, insufficient=True), 1)
        self.assertEqual(outcome({"a": "PASS"}, insufficient=False), 0)

    def test_judged_windows_counts_what_the_profile_judges(self):
        rs = [W(0, acquiring=True), W(1, acquiring=True), W(2), W(3, formed=False)]
        self.assertEqual((judged_windows(rs, skip_acquiring=False), judged_windows(rs, skip_acquiring=True)), (4, 2))

    def test_operator_outage_declines_and_counts(self):
        m = measure([W(0), W(1, formed=False)], skip_acquiring=False)
        self.assertEqual((m["quorum_coverage_min"], m["span_under_1ms_min"]), (0.5, 0.5))
        self.assertAlmostEqual(m["span_max_ms"], 0.5, places=9)

    def test_acquiring_windows_leave_the_denominator_only_when_declared(self):
        rs = [W(0, formed=False, acquiring=True), W(1)]
        self.assertEqual(measure(rs, skip_acquiring=True)["quorum_coverage_min"], 1.0)
        self.assertEqual(measure(rs, skip_acquiring=False)["quorum_coverage_min"], 0.5)

    def test_voter_bias_range_is_the_widest_voter(self):
        rs = [W(i, biases={"a": 0.0001 * i, "b": 0.0}) for i in range(10)]
        self.assertAlmostEqual(measure(rs, skip_acquiring=False)["voter_bias_range_max_ms"], 0.9, places=6)

    def test_nothing_to_compute_from_is_none(self):
        self.assertEqual(set(measure([], skip_acquiring=False).values()), {None})
        m = measure([W(0, formed=False)], skip_acquiring=False)
        self.assertEqual((m["quorum_coverage_min"], m["span_max_ms"], m["voter_bias_range_max_ms"]), (0.0, None, None))

    def test_judge(self):
        v = judge(dict(a_min=0.99, b_max_ms=3.0, c_min=None, d_max_ms=1.0), dict(a_min=0.995, b_max_ms=3.0, c_min=0.5, d_max_ms=None))
        self.assertEqual(v, dict(a_min="FAIL", b_max_ms="PASS", c_min="no data", d_max_ms="not declared"))

    def test_judge_walks_the_union_of_keys(self):
        v = judge(dict(only_measured=1.0), dict(only_declared_min=0.5))
        self.assertEqual(v, dict(only_measured="not declared", only_declared_min="no data"))
        self.assertEqual(list(v), ["only_measured", "only_declared_min"])

    def test_rank_is_nearest_rank(self):
        self.assertEqual((rank([1, 2, 3, 4], 0.5), rank(list(range(1, 101)), 0.99), rank([5], 0.99)), (2, 99, 5))

    def test_result_files_are_never_overwritten_with_different_content(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"; write_result(p, {"a": 1}); write_result(p, {"a": 1})
            with self.assertRaises(FileExistsError):
                write_result(p, {"a": 2})

    def test_a_result_appears_whole_or_not_at_all(self):
        # Second review, P1: a write interrupted part-way used to leave a partial file under the
        # final name, which the next run then took for "a different result already exists".
        import os
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.json"
            with mock.patch("os.fsync", side_effect=OSError("power lost")), self.assertRaises(OSError):
                write_result(p, {"a": 1})
            self.assertEqual(os.listdir(d), [])                 # no partial result, no stray temporary file
            write_result(p, {"a": 1})                           # control: the same write then succeeds
            self.assertEqual(os.listdir(d), ["r.json"])
            self.assertEqual(p.read_text(encoding="utf-8"), '{\n  "a": 1\n}\n')
            with self.assertRaises(FileExistsError):
                write_result(p, {"a": 2})
            self.assertEqual((os.listdir(d), p.read_text(encoding="utf-8")), (["r.json"], '{\n  "a": 1\n}\n'))

    def test_outcome_zero_is_a_qualifying_pass_only(self):
        from utc_quorum.acceptance import outcome
        good = dict(a="PASS", b="PASS")
        self.assertEqual(outcome(good), 0)
        self.assertEqual(outcome(good, exploratory=True), 3)
        self.assertEqual(outcome(good, insufficient=True), 3)
        self.assertEqual(outcome(dict(good, c="FAIL"), exploratory=True, insufficient=True), 1)
        self.assertEqual(outcome(dict(good, c="no data")), 3)
        self.assertEqual(outcome({}), 3)

    def test_different_result_goes_beside_the_first_under_a_hash_name(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "results"
            first, alt1 = store_result(out, "run1", "wht/x-v1", {"a": 1})
            same, alt2 = store_result(out, "run1", "wht/x-v1", {"a": 1})
            other, alt3 = store_result(out, "run1", "wht/x-v1", {"a": 2})
            self.assertEqual((first.name, alt1, same, alt2), ("run1.x-v1.json", False, first, False))
            self.assertTrue(alt3 and other != first)
            self.assertRegex(other.name, r"^run1\.x-v1\.[0-9a-f]{8}\.json$")
            self.assertEqual(first.read_text(encoding="utf-8"), '{\n  "a": 1\n}\n')
            self.assertEqual(len(list(out.iterdir())), 2)

if __name__ == "__main__":
    unittest.main()


class AgreeingMinimum(unittest.TestCase):
    """Third review, P0 for Experiment A: a majority of three operators is two. A window in which
    two agree and the third is 40 ms away forms, and is not three operators agreeing."""

    TWO = dict(members=("a", "b"))

    def test_the_declared_v1_profile_names_no_minimum_and_keeps_majority_scores(self):
        self.assertIsNone(min_agreeing(PROFILES["wht/utc-quorum-acceptance-v1"]))
        rs = [W(0, **self.TWO), W(1, **self.TWO)]
        self.assertEqual(measure(rs, skip_acquiring=False), measure(rs, skip_acquiring=False, min_agreeing=None))
        self.assertEqual(measure(rs, skip_acquiring=False)["quorum_coverage_min"], 1.0)
        self.assertEqual(below_minimum(rs, skip_acquiring=False, min_agreeing=None), 0)

    def test_a_qpc_profile_that_names_none_requires_three(self):
        self.assertEqual(MIN_AGREEING, 3)
        qpc = dict(PROFILES["wht/utc-quorum-acceptance-v1"], timescale="qpc")
        self.assertEqual(min_agreeing(qpc), 3)

    def test_a_profile_declares_its_own_minimum(self):
        base = PROFILES["wht/utc-quorum-acceptance-v1"]
        self.assertEqual(min_agreeing(dict(base, timescale="qpc", min_agreeing=4)), 4)
        self.assertEqual(min_agreeing(dict(base, timescale="qpc", min_agreeing=2)), 2)   # a declared majority diagnostic
        self.assertEqual(min_agreeing(dict(base, min_agreeing=3)), 3)
        for bad in (1, 0, -3, True, 3.0, "3", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                min_agreeing(dict(base, min_agreeing=bad))

    def test_a_window_below_the_minimum_counts_against_every_share(self):
        rs = [W(0), W(1, **self.TWO), W(2), W(3)]
        m = measure(rs, skip_acquiring=False, min_agreeing=3)
        self.assertEqual((m["quorum_coverage_min"], m["span_under_1ms_min"]), (0.75, 0.75))
        self.assertEqual(below_minimum(rs, skip_acquiring=False, min_agreeing=3), 1)

    def test_the_worst_span_and_the_bias_range_come_from_windows_that_meet_the_minimum(self):
        # two operators 0.1 ms apart with a third outvoted is not a 0.1 ms agreement of three
        rs = [W(0, span=0.0001, biases={"a": 0.0, "b": 0.0001}, **self.TWO)]
        m = measure(rs, skip_acquiring=False, min_agreeing=3)
        self.assertEqual((m["quorum_coverage_min"], m["span_under_1ms_min"], m["span_max_ms"], m["voter_bias_range_max_ms"]),
                         (0.0, 0.0, None, None))
        rs = [W(0, span=0.0001, **self.TWO), W(1, span=0.0007)]
        self.assertAlmostEqual(measure(rs, skip_acquiring=False, min_agreeing=3)["span_max_ms"], 0.7, places=9)
        self.assertAlmostEqual(measure(rs, skip_acquiring=False, min_agreeing=2)["span_max_ms"], 0.7, places=9)

    def test_an_acquiring_window_the_profile_skips_is_not_counted_below(self):
        rs = [W(0, acquiring=True, **self.TWO), W(1)]
        self.assertEqual(below_minimum(rs, skip_acquiring=True, min_agreeing=3), 0)
        self.assertEqual(below_minimum(rs, skip_acquiring=False, min_agreeing=3), 1)
        self.assertEqual(below_minimum([W(0, formed=False)], skip_acquiring=False, min_agreeing=3), 0)   # unformed: counted as unformed
