import dataclasses, json, socket, struct, tempfile, unittest
from unittest import mock
from pathlib import Path
from utc_quorum.exchange import SCHEMA, Sample, build_request, client_rule_violation, defects, load_run, parse_reply, query, to_ntp

T1, Q1 = 1_800_000_000_000_000_000, 5_000_000_000
KW = dict(server="x", ip="192.0.2.1", rnd=0, t1_ns=T1, t4_ns=T1 + 11_000_000, q1_ns=Q1, q4_ns=Q1 + 11_000_000)

def reply(origin, t2, t3, *, stratum=1, li=0, mode=4, refid=b"NIST", size=48):
    b = bytearray(48)
    b[0], b[1] = (li << 6) | (4 << 3) | mode, stratum
    b[12:16] = refid
    struct.pack_into("!II", b, 24, *origin)
    struct.pack_into("!II", b, 32, *to_ntp(t2))
    struct.pack_into("!II", b, 40, *to_ntp(t3))
    return bytes(b[:size])

class Parse(unittest.TestCase):
    def test_midpoint_and_bound(self):
        # true offset +2 ms; 4 ms out, 1 ms inside the server, 6 ms back
        _, origin = build_request(T1)
        t2 = T1 + 6_000_000
        s = parse_reply(reply(origin, t2, t2 + 1_000_000), origin, **KW)
        self.assertTrue(s.ok); self.assertEqual(s.schema, SCHEMA)
        self.assertAlmostEqual(s.offset_s, 0.001, places=8)
        self.assertAlmostEqual(s.delay_s, 0.010, places=8)
        self.assertLessEqual(abs(s.offset_s - 0.002), s.delay_s / 2)
        self.assertLessEqual(abs(s.t2_ns - t2), 1)
        self.assertEqual((s.q1_ns, s.q4_ns), (Q1, Q1 + 11_000_000))

    def test_rejections(self):
        _, origin = build_request(T1)
        t2 = T1 + 6_000_000
        zero_tx = bytearray(reply(origin, t2, t2)); zero_tx[40:48] = bytes(8)
        cases = [(reply((1, 2), t2, t2), "origin mismatch"), (reply(origin, t2, t2, stratum=0, refid=b"RATE"), "kiss-o'-death RATE"),
                 (reply(origin, t2, t2, li=3), "server unsynchronized"), (reply(origin, t2, t2, stratum=16), "server unsynchronized"),
                 (reply(origin, t2, t2, mode=5), "not a server reply"), (reply(origin, t2, t2, size=47), "short reply"),
                 (bytes(zero_tx), "zero transmit time")]
        for data, error in cases:
            with self.subTest(error):
                s = parse_reply(data, origin, **KW)
                self.assertFalse(s.ok); self.assertEqual(s.error, error)

class Load(unittest.TestCase):
    V1 = dict(server="x", ip="192.0.2.1", round=0, t1_ns=T1, ok=True, error="", stratum=1, leap=0,
              refid="NIST", root_delay_s=0.0, root_disp_s=0.0, offset_s=0.001, delay_s=0.01)

    def test_v1_rows_load_with_zero_qpc(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"; p.write_text(json.dumps(self.V1) + "\n", encoding="utf-8")
            samples, warnings = load_run(p)
        self.assertEqual(samples[0].schema, "wht/ntp-exchange-v1")
        self.assertEqual((samples[0].q1_ns, warnings), (0, []))

    def test_truncated_last_line_is_skipped_with_warning(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"; p.write_text(json.dumps(self.V1) + '\n{"server": "x", "ip"', encoding="utf-8")
            samples, warnings = load_run(p)
        self.assertEqual(len(samples), 1); self.assertEqual(len(warnings), 1); self.assertIn("line 2", warnings[0])

    def test_blank_lines_are_skipped_silently(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"; p.write_text(json.dumps(self.V1) + "\n\n" + json.dumps(dict(self.V1, round=1)) + "\n\n", encoding="utf-8")   # I11: rows must differ
            samples, warnings = load_run(p)
        self.assertEqual((len(samples), warnings), (2, []))

class Query(unittest.TestCase):
    def test_failed_query_carries_the_attempt_time(self):
        with mock.patch.object(socket.socket, "connect", side_effect=OSError("unreachable")):
            s = query("x", "192.0.2.1", 0, 0.1)
        self.assertIs(s.ok, False)
        self.assertGreater(s.q1_ns, 0)
        self.assertGreater(s.t1_ns, 0)

class ClientRules(unittest.TestCase):
    def test_violations(self):
        self.assertIsNotNone(client_rule_violation(3.9, 3))
        self.assertIsNotNone(client_rule_violation(10, 13))

    def test_allowed(self):
        self.assertIsNone(client_rule_violation(4, 12))
        self.assertIsNone(client_rule_violation(10, 1))


class Admission(unittest.TestCase):
    def setUp(self):
        _, self.origin = build_request(T1)
        self.t2 = T1 + 6_000_000

    def test_zero_receive_time_is_rejected(self):
        data = bytearray(reply(self.origin, self.t2, self.t2 + 1_000_000))
        data[32:40] = bytes(8)
        s = parse_reply(bytes(data), self.origin, **KW)
        self.assertFalse(s.ok); self.assertEqual(s.error, "zero receive time")

    def test_server_times_out_of_order_are_rejected(self):
        s = parse_reply(reply(self.origin, self.t2, self.t2 - 1_000_000), self.origin, **KW)
        self.assertFalse(s.ok); self.assertEqual(s.error, "server timestamps out of order")

    def test_negative_delay_is_rejected(self):
        s = parse_reply(reply(self.origin, self.t2, self.t2 + 50_000_000), self.origin, **KW)   # q4 - q1 = 11 ms
        self.assertFalse(s.ok); self.assertEqual(s.error, "negative delay")

    def test_negative_root_delay_or_dispersion_is_rejected(self):
        # I11: root delay and dispersion are read as signed 16.16
        for offset in (4, 8):
            with self.subTest(field="root delay" if offset == 4 else "root dispersion"):
                data = bytearray(reply(self.origin, self.t2, self.t2 + 1_000_000))
                struct.pack_into("!i", data, offset, -65536)          # -1 s
                s = parse_reply(bytes(data), self.origin, **KW)
                self.assertFalse(s.ok); self.assertEqual(s.error, "negative root distance")
        data = bytearray(reply(self.origin, self.t2, self.t2 + 1_000_000))
        struct.pack_into("!ii", data, 4, 32768, 65536)                 # 0.5 s and 1 s
        s = parse_reply(bytes(data), self.origin, **KW)
        self.assertTrue(s.ok); self.assertEqual((s.root_delay_s, s.root_disp_s), (0.5, 1.0))

    def test_equal_processing_and_elapsed_time_is_allowed(self):
        s = parse_reply(reply(self.origin, self.t2, self.t2 + 11_000_000), self.origin, **KW)
        self.assertTrue(s.ok)

class Period(unittest.TestCase):
    def test_bad_period_is_refused(self):
        for p in (float("nan"), float("inf"), 0, -1):
            with self.subTest(p=p):
                self.assertIsInstance(client_rule_violation(p, 3), str)
        self.assertIsNone(client_rule_violation(10, 10))

class Defects(unittest.TestCase):
    def good(self, **kw):
        row = dataclasses.asdict(Sample(server="x", ip="192.0.2.1", round=0, t1_ns=T1, ok=True, stratum=1,
                                        t2_ns=T1 + 6_000_000, t3_ns=T1 + 7_000_000, t4_ns=T1 + 11_000_000,
                                        q1_ns=Q1, q4_ns=Q1 + 11_000_000, offset_s=0.001, delay_s=0.010))
        row.update(kw)
        return row

    def load(self, *rows, tail=""):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            p.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows) + "\n" + tail, encoding="utf-8")
            return load_run(p)

    def test_clean_v2_file_has_no_defects(self):
        samples, warnings = self.load(self.good(), self.good(round=1))   # I11: rows must differ
        self.assertEqual((len(samples), warnings), (2, []))

    def test_successful_row_without_raw_times_is_a_defect(self):
        bad = self.good(); del bad["q1_ns"]
        samples, warnings = self.load(self.good(), bad)
        self.assertEqual(len(samples), 1)
        self.assertEqual(len(defects(warnings)), 1)
        self.assertTrue(defects(warnings)[0].startswith("defect: line 2: "))

    def test_zero_raw_time_is_a_defect(self):
        samples, warnings = self.load(self.good(t2_ns=0))
        self.assertEqual((len(samples), len(defects(warnings))), (0, 1))

    def test_failed_row_needs_no_raw_times(self):
        failed = {"server": "x", "ip": "192.0.2.1", "round": 1, "t1_ns": T1, "ok": False,
                  "error": "timeout", "schema": SCHEMA}
        samples, warnings = self.load(failed)
        self.assertEqual((len(samples), warnings), (1, []))

    def test_v1_row_without_raw_times_is_not_a_defect(self):
        samples, warnings = self.load(Load.V1)
        self.assertEqual((len(samples), warnings), (1, []))

    def test_unknown_schema_is_a_defect(self):
        samples, warnings = self.load(self.good(schema="wht/ntp-exchange-v9"))
        self.assertEqual((len(samples), len(defects(warnings))), (0, 1))
        self.assertIn("line 1", warnings[0])

    def test_two_schemas_in_one_file_is_a_defect(self):
        samples, warnings = self.load(self.good(), dict(Load.V1, round=1))
        self.assertEqual(len(defects(warnings)), 1)
        self.assertNotIn("line", warnings[0])

    def test_malformed_interior_line_is_a_defect_but_a_truncated_last_line_is_not(self):
        samples, warnings = self.load(self.good(), '{"server": "x", "ip"', self.good(round=1))
        self.assertEqual(len(samples), 2); self.assertEqual(len(defects(warnings)), 1)
        self.assertIn("line 2", warnings[0])
        samples, warnings = self.load(self.good(), tail='{"server": "x", "ip"')
        self.assertEqual((len(samples), len(warnings), defects(warnings)), (1, 1, []))

    def test_derived_fields_are_recomputed_from_raw_times(self):
        samples, warnings = self.load(self.good(offset_s=0.002))      # stored offset wrong by 1 ms
        self.assertEqual(len(samples), 1)
        self.assertAlmostEqual(samples[0].offset_s, 0.001, places=9)
        self.assertAlmostEqual(samples[0].delay_s, 0.010, places=9)
        self.assertEqual(len(defects(warnings)), 1)

    def test_stored_delay_wrong_is_recomputed_too(self):
        samples, warnings = self.load(self.good(delay_s=0.020))
        self.assertAlmostEqual(samples[0].delay_s, 0.010, places=9)
        self.assertEqual(len(defects(warnings)), 1)

    def test_non_finite_number_is_a_defect(self):
        line = json.dumps(self.good()).replace('"delay_s": 0.01', '"delay_s": NaN')
        self.assertIn("NaN", line)
        samples, warnings = self.load(line)
        self.assertEqual((len(samples), len(defects(warnings))), (0, 1))

    def test_defect_warnings_do_not_echo_the_line(self):
        _, warnings = self.load(self.good(server="SECRET-HOST", schema="wht/ntp-exchange-v9"))
        self.assertTrue(all("SECRET-HOST" not in w and "v9" not in w for w in warnings))

    def test_a_time_far_outside_the_run_is_a_defect_and_not_loaded(self):
        # I1: one q1_ns of 1e24 implied 1.7e13 windows
        week = 7 * 86400 * 10**9
        samples, warnings = self.load(self.good(), self.good(round=1), self.good(round=2, q1_ns=10**24, q4_ns=10**24 + 11_000_000))
        self.assertEqual(len(samples), 2)
        self.assertEqual(defects(warnings), ["defect: line 3: time far outside the run"])
        # v1 rows are placed by t1_ns; exactly 7 days away is still inside
        v1 = [dict(Load.V1, round=i) for i in range(3)]
        v1[2]["t1_ns"] = T1 + week
        samples, warnings = self.load(*v1)
        self.assertEqual((len(samples), warnings), (3, []))
        v1[2]["t1_ns"] = T1 + week + 1
        samples, warnings = self.load(*v1)
        self.assertEqual((len(samples), defects(warnings)), (2, ["defect: line 3: time far outside the run"]))

    def test_wrong_json_types_are_defects(self):
        # I2: these used to load and crash the analysis later
        for change, message in [(dict(ok="yes"), "ok is not a boolean"), (dict(ok=1), "ok is not a boolean"),
                                (dict(stratum=1.0), "stratum is not an integer"), (dict(leap="0"), "leap is not an integer"),
                                (dict(stratum=True), "stratum is not an integer"),
                                (dict(t1_ns="1800000000000000000"), "t1_ns is not an integer"),   # second review: exact types
                                (dict(root_delay_s=None), "root_delay_s is not a number"),
                                (dict(delay_s=[0.01]), "delay_s is not a number")]:
            with self.subTest(change=change):
                samples, warnings = self.load(self.good(**change), self.good(round=1))
                self.assertEqual(len(samples), 1)
                self.assertEqual(defects(warnings), [f"defect: line 1: {message}"])
        v1 = dict(Load.V1, delay_s="0.01")
        samples, warnings = self.load(v1)
        self.assertEqual((samples, defects(warnings)), ([], ["defect: line 1: delay_s is not a number"]))

    def test_defects_filters_by_prefix(self):
        self.assertEqual(defects(["defect: a", "line 3 skipped", "defect: line 2: b"]), ["defect: a", "defect: line 2: b"])


class ReplayAdmission(unittest.TestCase):
    good, load = Defects.good, Defects.load

    def check(self, row, error):
        samples, warnings = self.load(row)
        self.assertEqual(len(samples), 1)
        self.assertIs(samples[0].ok, False)
        self.assertEqual(samples[0].error, error)
        self.assertEqual(len(warnings), 1)
        self.assertIn("line 1: rejected on replay: " + error, warnings[0])
        self.assertEqual(defects(warnings), [])

    def test_replay_rejects_out_of_order_server_times(self):
        self.check(self.good(t2_ns=T1 + 7_000_000, t3_ns=T1 + 6_000_000, offset_s=0.0015, delay_s=0.0), "server timestamps out of order")

    def test_replay_rejects_negative_delay(self):
        self.check(self.good(t3_ns=T1 + 56_000_000, offset_s=0.0, delay_s=-0.040), "negative delay")

    def test_replay_rejects_what_capture_rejects(self):
        # I11
        for change, error in [(dict(stratum=0), "stratum outside 1 to 15"), (dict(stratum=16), "stratum outside 1 to 15"),
                              (dict(leap=3), "server unsynchronized"),
                              (dict(root_delay_s=-0.001), "negative root distance"),
                              (dict(root_disp_s=-0.001), "negative root distance")]:
            with self.subTest(change=change):
                self.check(self.good(**change), error)
                self.check(dict(Load.V1, **change), error)
        self.check(dict(Load.V1, delay_s=-0.001), "negative delay")

    def test_a_failed_row_is_not_judged_on_admission(self):
        samples, warnings = self.load(self.good(ok=False, stratum=0, error="timeout"))
        self.assertEqual((len(samples), warnings, samples[0].error), (1, [], "timeout"))

    def test_a_repeated_row_is_a_defect_and_not_loaded(self):
        # I11: same (server, round, t1_ns), whatever else differs
        samples, warnings = self.load(self.good(), self.good(round=1), self.good(offset_s=0.001, stratum=2))
        self.assertEqual(len(samples), 2)
        self.assertEqual(defects(warnings), ["defect: line 3: duplicate row"])
        # Second review, finding C: this test used to expect a row with the same server and round
        # but another t1_ns to load as a third exchange. That let a file with every reply in round 0
        # pass as 187 rounds. One server has one exchange per round: the third row is now a defect.
        samples, warnings = self.load(Load.V1, dict(Load.V1, server="y"), dict(Load.V1, t1_ns=T1 + 1))
        self.assertEqual(len(samples), 2)
        self.assertEqual(defects(warnings), ["defect: line 3: second row for one server, interface and round"])
        samples, warnings = self.load(Load.V1, dict(Load.V1, server="y"), dict(Load.V1, round=1, t1_ns=T1 + 1))
        self.assertEqual((len(samples), warnings), (3, []))
