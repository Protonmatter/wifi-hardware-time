"""Offline revision 2.4 checks. No DNS, live timing, or network traffic."""
import contextlib
import io
import json
import tempfile
import time
import unittest
from dataclasses import replace
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import analyze
import probe
from tests.test_probe import Recorder, run_capture
from tests.test_qualification import HOSTS, MS, PROFILE, S, START, Case, manifest_for, snaps_for, v2_rows
from utc_quorum import evidence
from utc_quorum.acceptance import PROFILES, measure
from utc_quorum.compare import compare_runs
from utc_quorum.estimate import Estimate, selected, summarize
from utc_quorum.exchange import Sample
from utc_quorum.pacing import Pacer
from utc_quorum.quorum import eligible_voters
from utc_quorum.windows import evaluate


def declared(rows, **changes):
    return manifest_for(rows, started_utc="2027-01-15T08:16:40Z",
                        profile=dict(id="test/qpc-v1", sha256=evidence.object_sha256(PROFILE)), **changes)


def clock(last=3590, end=3600):
    return dict(first_ns=START, last_ns=START + last * S, end_ns=START + end * S)


class ElapsedTime(Case):
    def stopped(self, *, stop=216, rounds=360, marks=None, keep=0):
        full = [r for r in v2_rows(61) if r.round < rounds]
        rows = []
        for r in full:
            if r.server not in HOSTS[:keep] and r.round >= stop:
                if r.round == stop:
                    rows.append(replace(r, ok=False, error="kiss-o'-death RATE", stratum=0))
            else:
                rows.append(r)
        return self.judge(rows, manifest=declared(full), conditions=snaps_for(full),
                          record_update=dict(rounds_completed=rounds, **({} if marks is None else {"round_clock": marks})))

    def test_no_rows_after_silencing_still_costs_coverage(self):
        code, text, p = self.stopped(marks=clock())
        self.assertEqual(code, 1, text)
        self.assertEqual((p["windows"], p["judged_windows"], p["windows_formed"]), (59, 59, 36))
        self.assertEqual(p["measured"]["quorum_coverage_min"], 36 / 59)
        self.assertEqual(p["round_clock"], clock())

    def test_without_round_clock_a_silent_tail_cannot_qualify(self):
        code, _, p = self.stopped()
        self.assertIn(code, (1, 3))
        self.assertFalse(p["qualifying"])

    def test_last_query_in_first_minute_and_extra_closing_round(self):
        code, _, p = self.stopped(stop=2, rounds=361, marks=clock(3600, 3610))
        self.assertEqual((code, p["windows"], p["windows_formed"]), (1, 60, 0))

    def test_one_retired_address_does_not_penalize_three_others(self):
        code, text, p = self.stopped(keep=3, marks=clock())
        self.assertEqual((code, p["windows"], p["windows_formed"]), (0, 59, 59), text)

    def test_actual_overrun_closes_additional_windows(self):
        code, _, p = self.stopped(marks=clock(3670, 3680))
        self.assertEqual((code, p["windows"]), (1, 61))

    def test_impossible_clock_rejected(self):
        for marks in (clock(3500), clock(end=3591), clock(3600, 3590), dict(first_ns=START),
                      dict(clock(), first_ns=True), clock(10**14, 10**14+10)):
            with self.subTest(marks=marks):
                self.assertEqual(self.stopped(marks=marks)[0], 2)

    def test_probe_measures_rounds_even_after_a_stop(self):
        stamps = {}
        rec = Recorder(kiss={("example.test", 0)})
        samples, _, _ = run_capture(rec, {"example.test": "192.0.2.1"}, rounds=4,
                                    round_clock=stamps, qpc_fn=iter([100, 200, 300, 400, 500]).__next__)
        self.assertEqual(len(samples["example.test"]), 1)
        self.assertEqual(stamps, dict(first_ns=100, last_ns=400, end_ns=500))


class StrictAdmission(Case):
    def setUp(self):
        self.rows = v2_rows()
        self.manifest = declared(self.rows)

    def check(self, **kwargs):
        return self.judge(self.rows, manifest=self.manifest, args=("--campaign",), **kwargs)

    def test_positive_and_missing_bindings(self):
        code, text, result = self.check()
        self.assertEqual(code, 0)
        self.assertTrue(result["campaign_pass"])
        self.assertEqual(text.splitlines()[-1], "qualification: QUALIFYING PASS")
        self.assertEqual(self.check(record_update={"manifest_sha256": ...})[0], 3)
        del self.manifest["profile"]
        self.assertEqual(self.check()[0], 3)

    def test_no_pass_message_if_result_cannot_be_saved(self):
        with patch.object(analyze, "store_result", side_effect=OSError("disk full")):
            code, text, result = self.check()
        self.assertEqual((code, result), (2, None))
        self.assertNotIn("QUALIFYING PASS", text)

    def test_default_compatibility_result_is_never_a_strict_pass(self):
        code, _, result = self.judge(self.rows)
        self.assertEqual((code, result["campaign_pass"]), (0, False))

    def test_default_analysis_cannot_hide_contradictory_capture_times(self):
        self.manifest["started_utc"] = "2030-01-01T00:00:00Z"
        self.assertEqual(self.judge(self.rows, manifest=self.manifest)[0], 2)

    def test_a_requested_but_unresolved_server_cannot_disappear(self):
        self.manifest["args"] = {"servers": [*HOSTS, "missing.invalid"]}
        self.assertEqual(self.check()[0], 3)

    def test_inconsistent_arguments_and_duplicate_manifest_entries(self):
        self.manifest["args"] = {"profile": "another/profile"}
        self.assertEqual(self.check()[0], 2)
        self.manifest["args"] = {"period": 20.0}
        self.assertEqual(self.check()[0], 2)
        self.manifest["args"] = {}
        self.manifest["servers"].append(self.manifest["servers"][0])
        self.assertEqual(self.check()[0], 2)

    def test_diagnostic_two_operator_threshold_cannot_qualify(self):
        profile = dict(PROFILE, min_agreeing=2)
        self.manifest["profile"]["sha256"] = evidence.object_sha256(profile)
        c, _, result = self.check(profiles={"test/qpc-v1": profile})
        self.assertEqual((c, result["campaign_pass"]), (3, False))

    def test_declared_period_infeasible_even_without_arguments(self):
        for period in (True, 0, -1, "10", float("inf"), float("nan"), 1800, 10**100):
            with self.subTest(period=period):
                self.manifest["period_s"] = period
                self.assertEqual(self.check()[0], 2)

    def test_first_wall_read_limits_manifest_and_predeclaration(self):
        self.manifest["started_utc"] = "2030-01-01T00:00:00Z"
        self.assertEqual(self.check()[0], 2)

    def test_rerouting_and_duplicate_slots_are_rejected(self):
        self.rows.append(replace(self.rows[0], iface="different"))
        self.assertEqual(self.check()[0], 2)

    def test_link_identity_must_look_like_a_capture_hash(self):
        for value in (" ", "zzzzzzzzzzzz", "abc", 123):
            with self.subTest(value=value):
                self.assertNotEqual(self.check(conditions=snaps_for(self.rows, link_id=value))[0], 0)

    def test_unbracketed_success_is_not_contract_three(self):
        self.rows[0].wq4_ns = -1
        self.assertNotEqual(self.check()[0], 0)

    def test_timeout_needs_no_receive_bracket(self):
        self.rows[0] = replace(self.rows[0], ok=False, error="TimeoutError", q4_ns=0, t4_ns=0, wq4_ns=-1)
        self.assertEqual(self.check()[0], 0)


class Determinism(unittest.TestCase):
    def test_exact_delay_ties_use_earliest_send(self):
        rows = [s for s in v2_rows(2) if s.server == HOSTS[0]]
        self.assertEqual(selected(rows[::-1]), rows[0])
        self.assertEqual(summarize(HOSTS[0], rows).x_ns, summarize(HOSTS[0], rows[::-1]).x_ns)

    def test_equal_width_hosts_use_stable_name(self):
        a = Estimate("a.source.test", 1, False, 3, 0, .001)
        b = replace(a, server="b.source.test")
        self.assertEqual(eligible_voters([b, a]), [a])

    def test_every_window_unchanged_by_reversal(self):
        rows = v2_rows(7)
        self.assertEqual(evaluate(rows)[0], evaluate(rows[::-1])[0])

    def test_unknown_interfaces_are_endpoint_only(self):
        rows = v2_rows(1)
        self.assertEqual(compare_runs(rows, rows)[-1][1]["match_scope"], "endpoint only")
        known = [replace(s, iface="recorded") for s in rows]
        self.assertEqual(compare_runs(known, known)[-1][1]["match_scope"], "endpoint and interface label")
        self.assertEqual(compare_runs(known, rows)[-1][1]["match_scope"], "no matches")


BASE = 1_800_000_000 * S
TARGETS = {f"ntp.source{i}.test": f"192.0.2.{i}" for i in range(1, 4)}


def observation(name, rnd, elapsed, slope=0):
    q, wall = START + elapsed, BASE + elapsed
    shift = slope * ((elapsed + 5 * MS) // 1_000_000)
    stamp = wall + 5 * MS + shift
    return Sample(server=name, ip=TARGETS[name], round=rnd, ok=True, stratum=1, refid="TEST",
                  q1_ns=q, q4_ns=q + 10 * MS, t1_ns=wall, t4_ns=wall + 10 * MS,
                  t2_ns=stamp, t3_ns=stamp, wq1_ns=500, wq4_ns=500, delay_s=.01,
                  offset_s=shift / S, root_disp_s=1 / 65536)


class CommonDelay(unittest.TestCase):
    def test_same_packets_two_feasible_utc_histories(self):
        for slope in (-1, 1):
            rows = [observation(name, r, 10 * r * S + 60 * i * MS, slope)
                    for r in range(360) for i, name in enumerate(TARGETS)]
            for s in rows:
                # World A has exact QPC, outbound and return legs share a
                # fixed 10 ms unequally. Neither leg can become negative.
                self.assertLess(s.t1_ns, s.t2_ns)
                self.assertLess(s.t3_ns, s.t4_ns)
                # World B has symmetric legs and UTC gains/loses 1 us per QPC second.
                midpoint = (s.q1_ns + s.q4_ns) // 2 - START
                self.assertEqual((s.t2_ns - BASE - midpoint) * 1_000_000, slope * midpoint)
            windows, _ = evaluate(rows)
            result = measure(windows, skip_acquiring=True, min_agreeing=3)
            self.assertEqual(result["span_max_ms"], 0)
            self.assertEqual(result["quorum_coverage_min"], 1)
            for w in windows[5:]:
                self.assertAlmostEqual(w.rate, slope / 1_000_000, places=12)
                for delta in (0, slope * ((w.x_ns - START) // 1_000_000)):
                    self.assertLessEqual(w.bound_lo_ns, BASE - START + delta)
                    self.assertGreaterEqual(w.bound_hi_ns, BASE - START + delta)
            self.assertEqual(windows[-1].o_ns - (BASE - START), slope * 3_510_000)


class WriterToAnalyzer(unittest.TestCase):
    def test_default_run_directory_follows_the_entry_point(self):
        with tempfile.TemporaryDirectory() as d:
            first = Path(d) / "original"
            current = Path(d) / "current"
            first.mkdir()
            current.mkdir()
            with patch.object(probe, "HERE", first), patch.object(probe, "__file__", str(current / "probe.py")), \
                    patch.object(probe, "_capture_run") as mocked:
                self.assertEqual(probe.main(["clock.example.test"]), 0)
                # Windows runners may expose TEMP via an 8.3 alias of the resolved path.
                self.assertTrue(mocked.call_args.args[1].samefile(current / "runs"))
                self.assertFalse((first / "runs").exists())

    def test_manifest_edited_during_capture_never_gets_a_completion_record(self):
        def replace_manifest(**kwargs):
            path = next((base / "runs").glob("*.manifest.json"))
            path.write_bytes(path.read_bytes() + b" ")
            return {}

        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()), \
                patch.object(probe, "capture", side_effect=replace_manifest), \
                patch.object(probe.socket, "getaddrinfo", return_value=[(2, 2, 17, "", ("192.0.2.1", 123))]):
            base = Path(d)
            self.assertEqual(probe.main(["clock.example.test"], root=base), 2)
            self.assertFalse(list((base / "runs").glob("*.complete.json")))
            self.assertFalse((base / "runs" / "probe.lock").exists())

    def run_hour(self, mode, rounds):
        elapsed = 0

        def sleep(seconds):
            nonlocal elapsed
            elapsed += round(seconds * S)

        def query(name, address, rnd, timeout, *, label):
            sample = observation(name, rnd, elapsed)
            if mode == "timeout" and rnd >= 216:
                sleep(timeout)
                return Sample(server=name, ip=address, round=rnd, ok=False, error="TimeoutError",
                              q1_ns=sample.q1_ns, t1_ns=sample.t1_ns, wq1_ns=500)
            sleep(.01)
            if mode == "stop" and rnd >= 216:
                return replace(sample, ok=False, stratum=0, error="kiss-o'-death RATE", refid="RATE")
            return sample

        def snapshot(salt):
            return dict(q_ns=START + elapsed, t_ns=BASE + elapsed, state="connected", link_id="abcdef012345")

        def monotonic():
            return elapsed / S

        fake_time = SimpleNamespace(monotonic=monotonic, sleep=sleep, strftime=time.strftime,
                                    gmtime=lambda: time.gmtime(BASE // S))
        fake_socket = SimpleNamespace(AF_INET=2, getaddrinfo=lambda h, *_: [(2, 2, 17, "", (TARGETS[h], 123))])
        profile = dict(PROFILES["wht/utc-quorum-acceptance-v1"], timescale="qpc", skip_acquiring=True)
        with tempfile.TemporaryDirectory() as folder, patch.dict(PROFILES, {"test/hour": profile}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), \
                patch.multiple(probe, time=fake_time, socket=fake_socket, query=query, snapshot=snapshot,
                               capture=partial(probe.capture, shuffle=lambda order: None),
                               build_pacer=lambda _: Pacer(4.1, monotonic, sleep), qpc_ns=lambda: START + elapsed):
            path = Path(folder)
            args = ["--rounds", str(rounds), "--profile", "test/hour", *TARGETS]
            self.assertEqual(probe.main(args, root=path), 0)
            run = path / "runs" / "20270115T080000Z.jsonl"
            record = json.loads(run.with_suffix(".complete.json").read_bytes())
            self.assertEqual(record["round_clock"], clock(10 * (rounds - 1), 10 * rounds))
            self.assertEqual(record["rounds_completed"], rounds)
            code = analyze.main([str(run), "--profile", "test/hour", "--campaign"], results_dir=path / "out")
            [saved] = (path / "out").glob("*.json")
            return code, json.loads(saved.read_bytes()), record["rows"]

    def test_end_to_end_quorum_loss(self):
        for mode, rounds, expected, count in (("ok", 360, 0, 1080), ("ok", 361, 0, 1083),
                                              ("timeout", 360, 1, 1080), ("stop", 360, 1, 651)):
            with self.subTest(mode=mode, rounds=rounds):
                code, payload, sent = self.run_hour(mode, rounds)
                n = 54 if rounds == 360 else 55
                self.assertEqual((code, sent, payload["judged_windows"]), (expected, count, n))
                self.assertEqual(payload["campaign_pass"], expected == 0)
                self.assertEqual(payload["measured"]["quorum_coverage_min"], 1 if not expected else 31 / n)
