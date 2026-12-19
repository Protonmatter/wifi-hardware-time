import contextlib, dataclasses, io, json, tempfile, unittest
from pathlib import Path
from utc_quorum.compare import compare, compare_runs, contamination, label_warning, wilson
from tests.test_windows import ex


class Compare(unittest.TestCase):
    def test_wilson(self):
        lo, hi = wilson(25, 100)
        self.assertAlmostEqual(lo, 0.175, places=3); self.assertAlmostEqual(hi, 0.343, places=3)

    def test_wilson_of_nothing_is_everything(self):
        self.assertEqual(wilson(0, 0), (0.0, 1.0))

    def test_contamination_is_relative_to_each_servers_best(self):
        ss = [ex("a.nist.gov", i, d) for i, d in enumerate([10, 10.5, 16, 40])] + [ex("b.navy.mil", 9, 44)]
        self.assertEqual(contamination(ss), (2, 5))

    def test_failed_exchanges_are_not_counted(self):
        bad = ex("a.nist.gov", 5, 90); bad.ok = False
        self.assertEqual(contamination([ex("a.nist.gov", 0, 10), bad]), (0, 1))

    def test_small_arms_are_never_called_separated(self):
        a = [ex("a.nist.gov", i, 10) for i in range(50)]
        b = [ex("a.nist.gov", i, 10 if i % 2 else 40) for i in range(50)]
        self.assertFalse(compare(a, b)["separated"]); self.assertTrue(compare(a, b, min_n=50)["separated"])

    def test_compare_reports_both_arms(self):
        a = [ex("a.nist.gov", i, 10) for i in range(50)]
        b = [ex("a.nist.gov", i, 10 if i % 2 else 40) for i in range(50)]
        r = compare(a, b, min_n=50)
        self.assertEqual((r["n_a"], r["rate_a"], r["n_b"], r["rate_b"]), (50, 0.0, 50, 0.5))
        self.assertEqual(set(r), {"rate_a", "ci_a", "n_a", "rate_b", "ci_b", "n_b", "separated"})

    def test_an_arm_with_no_valid_exchange_has_no_rate(self):
        # I8
        bad = ex("a.nist.gov", 5, 90); bad.ok = False
        r = compare([bad], [ex("a.nist.gov", 0, 10)])
        self.assertEqual((r["rate_a"], r["n_a"], r["rate_b"], r["separated"]), (None, 0, 0.0, False))
        self.assertIsNone(compare([], [])["rate_b"])


class Runs(unittest.TestCase):
    """I8: grouping, pooling and the label warning, moved here from compare.py."""

    def test_overall_pools_only_servers_in_both_runs(self):
        a = [ex("a.nist.gov", i, 10) for i in range(50)] + [ex("x.only-a.org", i, 10 if i % 2 else 40) for i in range(50)]
        b = [ex("a.nist.gov", i, 10) for i in range(50)] + [ex("y.only-b.org", i, 10) for i in range(50)]
        rows = compare_runs(a, b, min_n=50)
        self.assertEqual([name for name, _ in rows], ["a.nist.gov", "overall"])
        overall = rows[-1][1]
        self.assertEqual((overall["n_a"], overall["n_b"], overall["rate_a"], overall["separated"]), (50, 50, 0.0, False))

    def test_no_common_server_gives_an_empty_overall(self):
        [(name, overall)] = compare_runs([ex("a.nist.gov", 0, 10)], [ex("b.navy.mil", 0, 10)])
        self.assertEqual(name, "overall")
        self.assertEqual({k: overall[k] for k in compare([], [])}, dict(compare([], []), separated=False))
        self.assertEqual((overall["rate_a"], overall["matched_difference"], overall["matched_ci"]), (None, None, None))


def arm(first, second, rate_1, failed_1=0.0):
    """Two servers: v0 never contaminated, v1 contaminated at `rate_1` (a 12 ms excess) and
    failing at `failed_1`; `first` and `second` valid-or-failed exchanges of each."""
    out = []
    for i, count in enumerate((first, second)):
        every = round(1 / rate_1) if rate_1 else 0
        fail_every = round(1 / failed_1) if failed_1 else 0
        for j in range(count):
            s = ex(f"v{i}.test", 10 * j, 22 if (i == 1 and every and j % every == 0 and j) else 10, rnd=j)
            if i == 1 and fail_every and (j // 2) % fail_every == 0:    # in pairs, so loss is unrelated to contamination
                s.ok = False
            out.append(s)
    return out


class Matched(unittest.TestCase):
    """Second review, P1: the pooled rate moves when only the mix of servers does."""

    def test_a_change_of_mix_alone_is_not_an_effect(self):
        # the reviewer's case: no server changes, the weights swap from 900/300 to 300/900
        result = dict(compare_runs(arm(900, 300, 0.5), arm(300, 900, 0.5)))
        for host in ("v0.test", "v1.test"):
            self.assertAlmostEqual(result[host]["rate_a"], result[host]["rate_b"], places=2)
            self.assertFalse(result[host]["separated"])
        overall = result["overall"]
        self.assertAlmostEqual(overall["rate_a"], 0.125, places=2)      # the raw pooled rates still differ threefold
        self.assertAlmostEqual(overall["rate_b"], 0.375, places=2)
        self.assertTrue(overall["ci_a"][1] < overall["ci_b"][0])         # and their intervals do not overlap
        self.assertAlmostEqual(overall["matched_difference"], 0.0, places=2)
        self.assertFalse(overall["separated"])

    def test_control_a_real_change_in_one_server_is_found_with_an_equal_mix(self):
        overall = dict(compare_runs(arm(600, 600, 0.1), arm(600, 600, 0.5)))["overall"]
        self.assertTrue(overall["separated"])
        self.assertAlmostEqual(overall["matched_difference"], 0.2, places=2)     # half the weight times 0.4
        self.assertGreater(overall["matched_ci"][0], 0.0)

    def test_control_a_real_change_is_found_when_the_mix_changes_too(self):
        result = dict(compare_runs(arm(900, 300, 0.1), arm(300, 900, 0.5)))
        self.assertTrue(result["v1.test"]["separated"])
        self.assertTrue(result["overall"]["separated"])
        self.assertGreater(result["overall"]["matched_ci"][0], 0.0)

    def test_a_real_change_hidden_by_the_mix_is_still_found(self):
        # v1 improves from 50% to 25%, while its share of the run triples: pooled 12.5% -> 18.75% (worse)
        result = dict(compare_runs(arm(900, 300, 0.5), arm(300, 900, 0.25)))
        overall = result["overall"]
        self.assertGreater(overall["rate_b"], overall["rate_a"])        # the pooled rates point the wrong way
        self.assertLess(overall["matched_ci"][1], 0.0)                   # the matched difference points the right way
        self.assertTrue(overall["separated"])

    def test_a_different_loss_rate_is_shown_and_is_not_contamination(self):
        result = dict(compare_runs(arm(600, 600, 0.5), arm(600, 600, 0.5, failed_1=0.5)))
        v1 = result["v1.test"]
        self.assertEqual((v1["sent_a"], v1["failed_a"], v1["sent_b"], v1["failed_b"]), (600, 0, 600, 300))
        self.assertFalse(result["overall"]["separated"])
        self.assertEqual((result["overall"]["sent_b"], result["overall"]["failed_b"]), (1200, 300))

    def test_small_arms_are_never_called_separated(self):
        result = dict(compare_runs(arm(100, 100, 0.1), arm(100, 100, 0.5)))
        self.assertFalse(result["overall"]["separated"])
        self.assertTrue(dict(compare_runs(arm(100, 100, 0.1), arm(100, 100, 0.5), min_n=200))["overall"]["separated"])

    def test_label_warning(self):
        one = [ex("a.nist.gov", i, 10) for i in range(2)]
        self.assertIsNone(label_warning("r.jsonl", one))
        mixed = one + [dataclasses.replace(one[0], label="near")]
        self.assertEqual(label_warning("r.jsonl", mixed), "r.jsonl carries more than one label: ['', 'near']")


def host(name, count, contaminated=0, **changes):
    """`count` valid exchanges with one server, the last `contaminated` of them 12 ms late."""
    return [dataclasses.replace(ex(name, 10 * j, 22 if j >= count - contaminated else 10, rnd=j), **changes)
            for j in range(count)]


class MatchedEvidence(unittest.TestCase):
    """Third review, P1: the minimum is a minimum of the evidence the matched result rests on.
    A server seen in one arm only supports nothing about a difference between the arms."""

    def test_servers_in_one_arm_only_do_not_count_towards_the_minimum(self):
        # the reviewer's case: 420 valid exchanges an arm, 20 of them with a server the other arm has
        a = host("v0.test", 20) + host("only-a.test", 400)
        b = host("v0.test", 20, contaminated=19) + host("only-b.test", 400)
        overall = dict(compare_runs(a, b, min_n=300))["overall"]
        self.assertGreater(overall["matched_ci"][0], 0.0)            # the 20 against 20 do differ
        self.assertFalse(overall["separated"])                       # and 20 is not 300
        self.assertEqual((overall["matched_n_a"], overall["matched_n_b"]), (20, 20))
        self.assertEqual((overall["unmatched_a"], overall["unmatched_b"], overall["excluded_strata"]), (400, 400, 2))
        self.assertEqual(overall["endpoint_changes"], [])

    def test_control_the_same_difference_with_enough_matched_evidence_is_found(self):
        a = host("v0.test", 400) + host("only-a.test", 400)
        b = host("v0.test", 400, contaminated=380) + host("only-b.test", 400)
        overall = dict(compare_runs(a, b, min_n=300))["overall"]
        self.assertTrue(overall["separated"])
        self.assertEqual((overall["matched_n_a"], overall["matched_n_b"], overall["unmatched_a"]), (400, 400, 400))

    def test_a_server_with_nothing_valid_in_one_arm_is_not_matched_evidence(self):
        a = host("v0.test", 20) + host("v1.test", 400)
        b = host("v0.test", 20, contaminated=19) + host("v1.test", 400, ok=False)
        result = dict(compare_runs(a, b, min_n=300))
        self.assertEqual((result["v1.test"]["n_a"], result["v1.test"]["n_b"]), (400, 0))    # shown, as a row
        overall = result["overall"]
        self.assertFalse(overall["separated"])
        self.assertEqual((overall["matched_n_a"], overall["matched_n_b"], overall["unmatched_a"], overall["unmatched_b"]),
                         (20, 20, 400, 0))
        self.assertEqual(overall["excluded_strata"], 1)

    def test_a_server_at_another_address_is_another_path(self):
        a = host("v0.test", 400)
        b = host("v0.test", 400, contaminated=380, ip="192.0.2.77")
        rows = compare_runs(a, b, min_n=300)
        self.assertEqual([name for name, _ in rows], ["overall"])     # nothing is compared like with like
        overall = rows[-1][1]
        self.assertEqual((overall["endpoint_changes"], overall["matched_difference"], overall["separated"]),
                         (["v0.test"], None, False))
        self.assertEqual((overall["matched_n_a"], overall["unmatched_a"], overall["unmatched_b"], overall["excluded_strata"]),
                         (0, 400, 400, 2))
        self.assertEqual((overall["n_a"], overall["n_b"]), (400, 400))  # the pooled description still holds both

    def test_another_interface_is_another_path(self):
        a = host("v0.test", 400, iface="wlan0")
        b = host("v0.test", 400, contaminated=380, iface="wlan1")
        overall = dict(compare_runs(a, b, min_n=300))["overall"]
        self.assertEqual((overall["endpoint_changes"], overall["separated"]), (["v0.test"], False))
        same = dict(compare_runs(a, host("v0.test", 400, contaminated=380, iface="wlan0"), min_n=300))["overall"]
        self.assertEqual((same["endpoint_changes"], same["separated"], same["matched_n_b"]), ([], True, 400))

    def test_a_server_on_two_paths_in_both_arms_is_two_rows(self):
        a = host("v0.test", 300, iface="wlan0") + host("v0.test", 300, iface="wlan1")
        b = host("v0.test", 300, iface="wlan0") + host("v0.test", 300, contaminated=280, iface="wlan1")
        rows = compare_runs(a, b, min_n=300)
        self.assertEqual([name for name, _ in rows], ["v0.test #1", "v0.test #2", "overall"])
        self.assertEqual([r["separated"] for _, r in rows], [False, True, True])
        self.assertEqual((rows[-1][1]["matched_n_a"], rows[-1][1]["excluded_strata"]), (600, 0))

    def test_an_address_spelled_two_ways_is_one_path(self):
        a = host("v0.test", 400, ip="2001:db8::7")
        b = host("v0.test", 400, contaminated=380, ip="2001:0DB8:0000:0000:0000:0000:0000:0007")
        overall = dict(compare_runs(a, b, min_n=300))["overall"]
        self.assertEqual((overall["endpoint_changes"], overall["matched_n_a"]), ([], 400))


class Script(unittest.TestCase):
    def run_main(self, a_text, b_text):
        import compare as script
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.jsonl", Path(d) / "b.jsonl"
            a.write_text(a_text, encoding="utf-8"); b.write_text(b_text, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = script.main([str(a), str(b), "--min-n", "1"])
        return code, out.getvalue()

    def rows(self, n, delay_ms=10):
        return "".join(json.dumps(dict(server="a.nist.gov", ip="192.0.2.1", round=i, t1_ns=10**18 + i * 10**9, ok=True,
                                       stratum=1, leap=0, root_delay_s=0.0, root_disp_s=0.0, offset_s=0.0,
                                       delay_s=delay_ms / 1e3)) + "\n" for i in range(n))

    def test_a_defect_in_either_run_prints_it_and_exits_2(self):
        # I8: no `separated` verdict on a defective run
        for a_text, b_text in [("not json\n" + self.rows(3), self.rows(3)), (self.rows(3), "not json\n" + self.rows(3))]:
            code, shown = self.run_main(a_text, b_text)
            self.assertEqual(code, 2)
            self.assertIn("defect: line 1: malformed line", shown)
            self.assertNotIn("separated", shown)

    def test_clean_runs_are_compared(self):
        code, shown = self.run_main(self.rows(3), self.rows(3))
        self.assertEqual(code, 0)
        self.assertEqual([line.split()[0] for line in shown.splitlines()], ["a.nist.gov", "overall"])
