"""Second review, finding C (replay evidence): what a run file must hold before it is judged.

A missing measurement must never be replaced by a default: a v1 file with every `offset_s`
removed used to load as perfect agreement at zero. One server has one exchange per round, and
round numbers follow time. Each refusal has a well-formed control beside it.
"""
import json
import tempfile
import unittest
from pathlib import Path

from utc_quorum.exchange import SCHEMA, defects, load_run, truncated

T1 = 1_800_000_000 * 10**9
V1 = dict(server="x.test", ip="192.0.2.1", round=0, t1_ns=T1, ok=True, error="", stratum=1, leap=0,
          refid="TEST", root_delay_s=0.0, root_disp_s=0.0, offset_s=0.001, delay_s=0.01)
V2 = dict(V1, schema=SCHEMA, t2_ns=T1 + 6_000_000, t3_ns=T1 + 7_000_000, t4_ns=T1 + 11_000_000,
          q1_ns=10**12, q4_ns=10**12 + 11_000_000, delay_s=0.010)
FAILED = dict(server="x.test", ip="192.0.2.1", round=0, t1_ns=T1, ok=False, error="TimeoutError")


def load(*rows, tail=""):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "r.jsonl"
        p.write_text("".join((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows) + tail, encoding="utf-8")
        return load_run(p)


def without(row, key):
    return {k: v for k, v in row.items() if k != key}


class Required(unittest.TestCase):
    def test_control_complete_rows_load_clean(self):
        for rows in ([V1, dict(V1, round=1, t1_ns=T1 + 10**10)], [V2, dict(V2, round=1)], [FAILED], [dict(FAILED, schema=SCHEMA, q1_ns=5)]):
            samples, warnings = load(*rows)
            self.assertEqual((len(samples), warnings), (len(rows), []))

    def test_a_successful_v1_row_must_carry_every_measurement_it_is_judged_on(self):
        for key in ("offset_s", "delay_s", "stratum", "leap", "root_delay_s", "root_disp_s"):
            with self.subTest(missing=key):
                samples, warnings = load(without(V1, key), dict(V1, round=1))
                self.assertEqual(len(samples), 1)
                self.assertEqual(defects(warnings), [f"defect: line 1: successful row without {key}"])

    def test_a_successful_v2_row_must_carry_its_quality_fields(self):
        for key in ("stratum", "leap", "root_delay_s", "root_disp_s"):
            with self.subTest(missing=key):
                samples, warnings = load(without(V2, key))
                self.assertEqual((samples, defects(warnings)), ([], [f"defect: line 1: successful row without {key}"]))
        # derived fields are recomputed from the raw times, so a v2 row need not store them
        samples, warnings = load(without(without(V2, "offset_s"), "delay_s"))
        self.assertEqual((len(samples), warnings), (1, []))
        self.assertAlmostEqual(samples[0].delay_s, 0.010, places=9)

    def test_every_row_must_say_where_and_when(self):
        for key in ("server", "ip", "round", "t1_ns", "ok"):
            for row in (V1, FAILED):
                with self.subTest(missing=key, ok=row["ok"]):
                    samples, warnings = load(without(row, key))
                    self.assertEqual((samples, len(defects(warnings))), ([], 1))
                    self.assertIn(f"line 1: row without {key}", warnings[0])

    def test_a_complete_json_object_on_the_last_line_is_never_a_half_written_tail(self):
        # only text that does not parse is a truncated tail; a parsed row with a field missing is a defect
        samples, warnings = load(V1, without(dict(V1, round=1), "server"))
        self.assertEqual((len(samples), defects(warnings)), (1, ["defect: line 2: row without server"]))
        self.assertFalse(truncated(warnings))
        samples, warnings = load(V1, tail='{"server": "x.test", "ip"')
        self.assertEqual((len(samples), defects(warnings)), (1, []))
        self.assertTrue(truncated(warnings))
        self.assertFalse(truncated(load(V1)[1]))

    def test_a_failed_attempt_keeps_its_reason_and_needs_nothing_else(self):
        samples, warnings = load(FAILED, dict(V1, round=1))
        self.assertEqual((samples[0].ok, samples[0].error, warnings), (False, "TimeoutError", []))


class Types(unittest.TestCase):
    def test_exact_types_and_legal_values(self):
        cases = [(dict(round=1.0), "round is not an integer"), (dict(round=True), "round is not an integer"),
                 (dict(round=-1), "round is negative"), (dict(t1_ns=1.8e18), "t1_ns is not an integer"),
                 (dict(q1_ns=1e12), "q1_ns is not an integer"), (dict(server=7), "server is not a string"),
                 (dict(server=""), "server is empty"), (dict(ip=None), "ip is not a string"),
                 (dict(error=3), "error is not a string"), (dict(iface=0), "iface is not a string"),
                 (dict(leap=4), "leap outside 0 to 3"), (dict(leap=-1), "leap outside 0 to 3"),
                 (dict(stratum=256), "stratum outside 0 to 255"), (dict(stratum=-1), "stratum outside 0 to 255"),
                 (dict(root_disp_s="0"), "root_disp_s is not a number"), (dict(root_delay_s=True), "root_delay_s is not a number")]
        for change, message in cases:
            with self.subTest(change=change):
                samples, warnings = load(dict(V2, **change), dict(V2, round=1))
                self.assertEqual(len(samples), 1)
                self.assertEqual(defects(warnings), [f"defect: line 1: {message}"])

    def test_control_legal_edge_values_load(self):
        for change in (dict(leap=1), dict(leap=2), dict(stratum=15), dict(stratum=2), dict(root_disp_s=0), dict(iface="wifi")):
            with self.subTest(change=change):
                samples, warnings = load(dict(V2, **change))
                self.assertEqual((len(samples), samples[0].ok, warnings), (1, True, []))

    def test_an_unsynchronised_or_out_of_scope_reply_is_kept_as_a_failed_attempt(self):
        # legal packet values that capture would have rejected: not a defect, and not a success
        for change, reason in ((dict(leap=3), "server unsynchronized"), (dict(stratum=0), "stratum outside 1 to 15"),
                               (dict(stratum=16), "stratum outside 1 to 15"), (dict(root_disp_s=-0.5), "negative root distance")):
            with self.subTest(change=change):
                samples, warnings = load(dict(V1, **change))
                self.assertEqual((samples[0].ok, samples[0].error, defects(warnings)), (False, reason, []))


class Slots(unittest.TestCase):
    def test_one_server_has_one_exchange_per_round(self):
        # the second row is a different exchange (another t1) claiming the same slot
        samples, warnings = load(V1, dict(V1, t1_ns=T1 + 10**9))
        self.assertEqual(len(samples), 1)
        self.assertEqual(defects(warnings), ["defect: line 2: second row for one server, interface and round"])

    def test_an_exact_repeat_is_still_called_a_duplicate(self):
        samples, warnings = load(V1, dict(V1, offset_s=0.002))
        self.assertEqual(defects(warnings), ["defect: line 2: duplicate row"])

    def test_control_another_interface_or_server_or_round_is_another_slot(self):
        rows = [V2, dict(V2, iface="eth"), dict(V2, server="y.test", ip="192.0.2.2"), dict(V2, round=1)]
        samples, warnings = load(*rows)
        self.assertEqual((len(samples), warnings), (4, []))

    def test_every_reply_in_round_zero_is_refused(self):
        rows = [dict(V1, t1_ns=T1 + k * 10**10) for k in range(5)]
        samples, warnings = load(*rows)
        self.assertEqual((len(samples), len(defects(warnings))), (1, 4))

    def test_round_numbers_follow_time(self):
        rows = [dict(V1, round=r, t1_ns=T1 + t * 10**10) for r, t in ((0, 0), (2, 1), (1, 2))]
        samples, warnings = load(*rows)
        self.assertEqual(defects(warnings), ["defect: round numbers do not follow the order of time"])
        # control: the same rows written out of order, numbered in time order, are fine
        rows = [dict(V1, round=r, t1_ns=T1 + t * 10**10) for r, t in ((2, 2), (0, 0), (1, 1))]
        self.assertEqual(load(*rows)[1], [])
        # control: one round's servers at one instant, and v2 rows placed by q1_ns
        rows = [dict(V2, round=r, q1_ns=10**12 + r * 10**10, q4_ns=10**12 + r * 10**10 + 11_000_000) for r in range(3)]
        self.assertEqual(load(*rows)[1], [])
        rows = [dict(V2, round=r, q1_ns=10**12 + (2 - r) * 10**10, q4_ns=10**12 + (2 - r) * 10**10 + 11_000_000) for r in range(3)]
        self.assertEqual(defects(load(*rows)[1]), ["defect: round numbers do not follow the order of time"])


if __name__ == "__main__":
    unittest.main()
