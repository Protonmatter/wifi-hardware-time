"""Second review, findings C and P1: what must be on disk before a result can qualify.

Every refusal here is the passing control with one thing taken away, so a mass refusal cannot
pass for a fix. `outcome` 0 now means a qualifying pass and nothing else.
"""
import builtins
import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from unittest import mock

import analyze
from tests.test_analyze import DISTINCT, v1_run
from tests.test_endpoint_bound import ADDRESS, MS, O0, S, exchange
from utc_quorum import evidence
from utc_quorum.evidence import COMPLETE_SCHEMA
from utc_quorum.exchange import RunError

PROFILE = dict(declared_utc="2000-01-01T00:00:00Z", timescale="qpc", skip_acquiring=False,
               criteria=dict(quorum_coverage_min=0.99, span_under_1ms_min=0.5, span_max_ms=5.0,
                             voter_bias_range_max_ms=5.0))
HOSTS = ("a.nist.gov", "b.navy.mil", "c.apple.com", "d.example.org")
START = 1000 * S
P = "insufficient evidence: "


def v2_rows(minutes=31, hosts=HOSTS):
    return [replace(exchange(server, rnd, START + 10 * rnd * S + i * 300 * MS, (10 + 4 * i) * MS, ppm=20),
                    wq1_ns=500, wq4_ns=500)
            for rnd in range(minutes * 6 + 1) for i, server in enumerate(hosts)]


def manifest_for(rows, **changes):
    servers = sorted({(r.server, r.ip) for r in rows})
    base = dict(schema="wht/ntp-run-manifest-v1", run_id="20300101T000000Z", started_utc="2027-01-15T08:16:40Z",
                period_s=10.0, rounds=max(r.round for r in rows) + 1, qpc_hz=10_000_000, capture_contract=3,
                servers=[dict(server=n, ip=ip) for n, ip in servers])
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def snaps_for(rows, every_s=60, **changes):
    first, last = min(r.q1_ns for r in rows) - S, max(r.q4_ns for r in rows) + S
    out, q = [], first
    while True:
        out.append(dict(dict(t_ns=O0 + q, q_ns=q, state="connected", link_id="a"*12, band="5 GHz", channel=36), **changes))
        if q >= last:
            return out
        q = min(q + every_s * S, last)


class Case(unittest.TestCase):
    def judge(self, rows, *, manifest="auto", conditions="auto", complete="auto", profile="test/qpc-v1", args=(),
              tail="", record_update=None, after_record=None, profiles=None):
        """Write a run and its sidecars, analyse it, return (exit code, text, payload or None).

        The `auto` completion record is the one capture writes (`evidence.completion_record`,
        over the files as they are on disk at that moment); `record_update` changes fields of
        it, and `after_record(stem)` runs once it is written, to tamper with a file it bound."""
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(analyze.PROFILES, {"test/qpc-v1": PROFILE, **(profiles or {})}):
            run = Path(d) / "20300101T000000Z.jsonl"
            text = rows if isinstance(rows, str) else "".join(json.dumps(asdict(r)) + "\n" for r in rows)
            run.write_bytes((text + tail).encode("utf-8"))     # bytes: the hash below must be of these exact bytes
            stem = Path(d) / "20300101T000000Z"
            if manifest == "auto":
                manifest = manifest_for(rows)
            if manifest is not None:
                stem.with_suffix(".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            if conditions == "auto":
                conditions = snaps_for(rows)
            if conditions is not None:
                stem.with_suffix(".conditions.jsonl").write_text("".join(json.dumps(c) + "\n" for c in conditions), encoding="utf-8")
            if complete == "auto":
                parsed = [json.loads(line) for line in rows.splitlines()] if isinstance(rows, str) else [asdict(r) for r in rows]
                complete = evidence.completion_record(
                    run_id="20300101T000000Z", rounds_completed=max(r["round"] for r in parsed) + 1, rows=len(parsed),
                    run_path=run, conditions_path=stem.with_suffix(".conditions.jsonl") if conditions is not None else None,
                    manifest_path=stem.with_suffix(".manifest.json") if manifest is not None else None)
                complete.update(record_update or {})
                complete = {k: v for k, v in complete.items() if v is not ...}
            if complete is not None:
                stem.with_suffix(".complete.json").write_text(json.dumps(complete), encoding="utf-8")
            if after_record:
                after_record(stem)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = analyze.main([str(run), "--profile", profile, *args], results_dir=Path(d) / "results")
            files = sorted((Path(d) / "results").glob("*.json")) if (Path(d) / "results").exists() else []
            payload = json.loads(files[0].read_text(encoding="utf-8")) if files else None
        return code, out.getvalue(), payload

    def refused(self, got, reason, code=3):
        self.assertEqual(got[0], code, got[1])
        self.assertIn(reason, got[1])
        if got[2] is not None:
            self.assertFalse(got[2]["qualifying"])
            self.assertEqual(got[2]["outcome"], code)


class CompleteV2(Case):
    """A schema v2 run with a manifest, covering conditions and a completion record."""

    def test_control_complete_evidence_is_a_qualifying_pass(self):
        code, shown, payload = self.judge(v2_rows())
        self.assertEqual(code, 0, shown)
        self.assertEqual((payload["outcome"], payload["qualifying"], payload["exploratory"], payload["reasons"]),
                         (0, True, False, []))
        self.assertEqual((payload["completion"], payload["legacy_replay"], payload["link_unknown_windows"]), ("complete", False, 0))
        self.assertIn("qualification: QUALIFYING PASS", shown.splitlines())
        self.assertEqual((payload["qualification"], payload["campaign_mode"]), ("campaign", False))

    def test_control_a_campaign_qualifies_in_campaign_mode_too(self):
        rows = v2_rows()
        named = dict(id="test/qpc-v1", sha256=evidence.object_sha256(PROFILE))
        code, shown, payload = self.judge(rows, manifest=manifest_for(rows, profile=named), args=("--campaign",))
        self.assertTrue(payload["campaign_pass"])
        self.assertEqual((code, payload["qualifying"], payload["qualification"], payload["campaign_mode"]),
                         (0, True, "campaign", True), shown)
        self.assertEqual(payload["sources"]["excluded"], {})
        self.assertEqual(payload["capture_contract"], 3)

    def test_the_result_names_the_capture_contract_the_manifest_declares(self):
        rows = v2_rows()
        _, shown, payload = self.judge(rows, manifest=manifest_for(rows, capture_contract=2))
        self.assertEqual(payload["capture_contract"], 2)
        self.assertIn("capture contract: 2", shown.splitlines())

    def test_every_evaluated_input_and_entry_point_is_bound_to_the_result(self):
        _, _, payload = self.judge(v2_rows())
        self.assertEqual(sorted(payload["inputs"]), ["completion", "conditions", "manifest"])
        self.assertTrue(all(len(v) == 64 for v in payload["inputs"].values()))
        self.assertEqual(len(payload["run"]["sha256"]), 64)
        self.assertEqual(len(payload["profile"]["sha256"]), 64)
        self.assertEqual(sorted(payload["entry_points_sha256"]), ["analyze.py", "compare.py", "probe.py"])
        self.assertEqual(payload["entry_points_sha256"]["analyze.py"],
                         hashlib.sha256((Path(analyze.HERE) / "analyze.py").read_bytes()).hexdigest())

    def test_no_manifest(self):
        self.refused(self.judge(v2_rows(), manifest=None), P + "no capture manifest")

    def test_no_completion_record(self):
        self.refused(self.judge(v2_rows(), complete=None), P + "no completion record")

    def test_a_completion_record_for_other_bytes_cannot_be_judged(self):
        self.refused(self.judge(v2_rows(), record_update=dict(run_sha256="0" * 64)), "does not match the run file", code=2)

    def test_a_capture_that_closed_early(self):
        # third review: the record must agree with the rows. A capture that stopped after 100
        # rounds holds 100 rounds of rows; it is short of its manifest, not contradicted by it
        full = v2_rows()
        rows = [r for r in full if r.round < 100]
        got = self.judge(rows, manifest=manifest_for(full))
        self.refused(got, P + "the capture closed after 100 of 187 rounds")
        self.assertIn(P + "run incomplete: 348 of 748 expected exchanges are missing (100 of 187 declared rounds present)", got[1])

    def test_a_prefix_of_the_declared_rounds(self):
        # 31 good minutes of a run declared as an hour: the surviving prefix cannot qualify
        rows = v2_rows()
        got = self.judge(rows, manifest=manifest_for(rows, rounds=360))
        self.refused(got, P + "run incomplete: 692 of 1440 expected exchanges are missing (187 of 360 declared rounds present)")

    def test_exchanges_missing_from_the_middle(self):
        rows = [r for r in v2_rows() if not (r.server == "d.example.org" and 50 <= r.round < 53)]
        self.refused(self.judge(rows, manifest=manifest_for(v2_rows())),
                     P + "run incomplete: 3 of 748 expected exchanges are missing")

    def test_a_recorded_kiss_o_death_is_an_allowed_omission(self):
        # d.example.org tells us to stop in round 100 and is not queried again: the run is complete
        rows = []
        for r in v2_rows():
            if r.server == "d.example.org" and r.round == 100:
                r.ok, r.error, r.stratum = False, "kiss-o'-death RATE", 0
            if not (r.server == "d.example.org" and r.round > 100):
                rows.append(r)
        code, shown, payload = self.judge(rows, manifest=manifest_for(v2_rows()))
        self.assertEqual((code, payload["completion"]), (0, "complete"), shown)

    def test_rows_after_a_kiss_o_death_cannot_be_judged(self):
        rows = v2_rows()
        for r in rows:
            if r.server == "d.example.org" and r.round == 100:
                r.ok, r.error, r.stratum = False, "kiss-o'-death RATE", 0
        self.refused(self.judge(rows), "rows follow a kiss-o'-death", code=2)

    def test_a_row_outside_the_roster_cannot_be_judged(self):
        rows = v2_rows()
        short = manifest_for([r for r in rows if r.server != "d.example.org"])
        self.refused(self.judge(rows, manifest=short), "a server that is not in its manifest's roster", code=2)

    def test_a_row_at_another_address_than_the_pinned_one_cannot_be_judged(self):
        rows = v2_rows()
        moved = manifest_for(rows)
        moved["servers"][0]["ip"] = "192.0.2.99"
        self.refused(self.judge(rows, manifest=moved), "not the one its manifest pinned", code=2)

    def test_a_round_beyond_the_declared_count_cannot_be_judged(self):
        rows = v2_rows()
        self.refused(self.judge(rows, manifest=manifest_for(rows, rounds=100)), "beyond the rounds its manifest declares", code=2)

    def test_a_manifest_without_a_roster_or_a_counter_frequency(self):
        rows = v2_rows()
        self.refused(self.judge(rows, manifest=manifest_for(rows, servers=None)), P + "the manifest holds no roster")
        self.refused(self.judge(rows, manifest=manifest_for(rows, qpc_hz=None)), P + "the manifest's counter frequency")
        self.refused(self.judge(rows, manifest=manifest_for(rows, qpc_hz=1_000_000)), P + "the manifest's counter frequency")

    def test_an_interrupted_last_line(self):
        # the record is of the bytes on disk, tail included, and counts the complete rows
        self.refused(self.judge(v2_rows(), tail='{"server": "a.nist'), P + "the run file ends in an incomplete line")


class Bundle(Case):
    """Third review, P0: a completion record binds a run id, a row count, a round count and the
    bytes of the files beside it. Each test is the qualifying control with one of those made
    to disagree; a contradiction cannot be judged (2), a shortfall cannot qualify (3)."""

    def test_control_the_record_capture_writes_binds_all_four_files(self):
        code, shown, payload = self.judge(v2_rows())
        self.assertEqual((code, payload["qualifying"], payload["completion"]), (0, True, "complete"), shown)
        self.assertEqual(payload["run"]["sha256"], hashlib.sha256(
            "".join(json.dumps(asdict(r)) + "\n" for r in v2_rows()).encode()).hexdigest())

    def test_conditions_swapped_after_the_record_was_written(self):
        # the record is of a disconnected link; a connected conditions file is put in its place
        rows = v2_rows()
        down = [dict(c, state="disconnected", link_id=None) for c in snaps_for(rows)]
        swap = lambda stem: stem.with_suffix(".conditions.jsonl").write_text(      # noqa: E731
            "".join(json.dumps(c) + "\n" for c in snaps_for(rows)), encoding="utf-8")
        self.refused(self.judge(rows, conditions=down, after_record=swap), "does not match the conditions file", code=2)

    def test_a_conditions_file_the_record_never_saw(self):
        self.refused(self.judge(v2_rows(), record_update=dict(conditions_sha256=None)),
                     "the completion record says no conditions file was written", code=2)

    def test_a_conditions_file_the_record_names_is_gone(self):
        got = self.judge(v2_rows(), conditions=None, record_update=dict(conditions_sha256="ab" * 32))
        self.refused(got, P + "the conditions file the completion record names is not present")

    def test_the_manifest_changed_after_the_record_was_written(self):
        rows = v2_rows()
        def relabel(stem):
            path = stem.with_suffix(".manifest.json")
            path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), label="edited")), encoding="utf-8")
        self.refused(self.judge(rows, after_record=relabel), "does not match the manifest", code=2)

    def test_control_a_record_without_a_manifest_digest_is_still_read(self):
        # records written before the digest was added carry none; nothing can be compared
        code, shown, _ = self.judge(v2_rows(), record_update=dict(manifest_sha256=...))
        self.assertEqual(code, 0, shown)

    def test_a_record_for_another_run_id(self):
        self.refused(self.judge(v2_rows(), record_update=dict(run_id="20300101T000001Z")),
                     "the completion record is for another run", code=2)

    def test_a_manifest_for_another_run_id(self):
        rows = v2_rows()
        self.refused(self.judge(rows, manifest=manifest_for(rows, run_id="20300101T000001Z")),
                     "the manifest is for another run", code=2)

    def test_the_row_count_must_be_exact(self):
        for wrong in (1, len(v2_rows()) - 1, len(v2_rows()) + 1, True, "748"):
            with self.subTest(rows=wrong):
                self.refused(self.judge(v2_rows(), record_update=dict(rows=wrong)),
                             "the completion record's row count is not the run file's", code=2)

    def test_more_rounds_completed_than_declared(self):
        self.refused(self.judge(v2_rows(), record_update=dict(rounds_completed=188)),
                     "the completion record counts more rounds than the manifest declares", code=2)

    def test_rows_in_rounds_the_record_says_never_ran(self):
        self.refused(self.judge(v2_rows(), record_update=dict(rounds_completed=100)),
                     "the run holds rounds its completion record does not count", code=2)

    def test_a_record_missing_a_field_is_not_a_record(self):
        for field in ("run_id", "rows", "rounds_completed", "run_sha256", "conditions_sha256"):
            with self.subTest(field=field):
                self.refused(self.judge(v2_rows(), record_update={field: ...}),
                             "is not a completion record this version reads", code=2)

    def test_an_unknown_capture_contract_cannot_be_judged(self):
        rows = v2_rows()
        for contract in (-1, 0, 4, True, "2", 2.0):
            with self.subTest(contract=contract):
                self.refused(self.judge(rows, manifest=manifest_for(rows, capture_contract=contract)),
                             "the manifest names a capture contract this version does not read", code=2)

    def test_an_earlier_capture_contract_is_read_and_cannot_establish_the_link(self):
        # Before contract 3 a connected snapshot with no access-point address still carried a
        # link_id (a hash of the salt alone). The salt is never stored, so analysis cannot tell
        # such an identity from a real one: the run is judged, reported, and cannot qualify.
        # A manifest written before the field existed names none; the result does not invent one.
        rows = v2_rows()
        for contract, shown_as in ((None, "not recorded"), (1, "1"), (2, "2")):
            with self.subTest(contract=contract):
                got = self.judge(rows, manifest=manifest_for(rows, capture_contract=contract))
                self.refused(got, P + f"capture contract {shown_as} does not establish the access point's identity")
                self.assertEqual((got[2]["capture_contract"], got[2]["verdicts"]["quorum_coverage_min"]), (contract, "PASS"))
                self.assertIn(f"capture contract: {shown_as}", got[1].splitlines())

    def test_control_the_current_capture_contract_qualifies(self):
        import probe
        rows = v2_rows()
        code, shown, payload = self.judge(rows, manifest=manifest_for(rows, capture_contract=probe.CAPTURE_CONTRACT))
        self.assertEqual((code, payload["capture_contract"]), (0, 3), shown)
        self.assertIn("capture contract: 3", shown.splitlines())

    def test_a_file_beside_the_run_that_cannot_be_read_is_not_an_absent_file(self):
        # an unreadable manifest used to count as no manifest: for a schema v1 run that is a clean legacy pass
        def garble(suffix):
            return lambda stem: stem.with_suffix(suffix).write_bytes(b'{"schema": ')
        self.refused(self.judge(v2_rows(), after_record=garble(".complete.json")), "the completion record cannot be read", code=2)
        self.refused(self.judge(v2_rows(), manifest="not a manifest"), "the manifest cannot be read", code=2)
        got = self.judge(v1_run(31), manifest=[1, 2], conditions=None, complete=None, profile="wht/utc-quorum-acceptance-v1")
        self.refused(got, "the manifest cannot be read", code=2)

    def test_a_manifest_of_another_schema_cannot_be_judged(self):
        rows = v2_rows()
        for schema in ("wht/ntp-run-manifest-v9", None):
            with self.subTest(schema=schema):
                self.refused(self.judge(rows, manifest=manifest_for(rows, schema=schema)),
                             "is not a manifest this version reads", code=2)

    def test_the_bytes_judged_are_the_bytes_reported(self):
        # every input is read once: the digests in the result are of the bytes that were parsed
        reads = []
        real = builtins.open
        def counting(file, mode="r", *args, **kwargs):
            if "r" in mode or mode in ("b", "t"):
                reads.append(Path(file).name if isinstance(file, (str, Path)) else "?")
            return real(file, mode, *args, **kwargs)
        with mock.patch("builtins.open", counting), mock.patch("io.open", counting):
            code, shown, payload = self.judge(v2_rows())
        self.assertEqual(code, 0, shown)
        for suffix in (".jsonl", ".manifest.json", ".conditions.jsonl", ".complete.json"):
            name = "20300101T000000Z" + suffix
            # the fixture's completion record hashes the first three once; analysis opens each file once
            self.assertEqual(reads.count(name), 2 if suffix != ".complete.json" else 1, (name, reads))

    def test_a_huge_declared_round_count_is_counted_not_expanded(self):
        rows = [r for r in v2_rows() if r.round < 7]
        manifest = manifest_for(rows, rounds=10**15)
        def no_expansion(n):
            raise AssertionError(f"range({n}) from an unchecked manifest")
        with mock.patch("utc_quorum.evidence.range", no_expansion, create=True):
            status, reasons = evidence.completion(rows, manifest, None, run_sha256="x")
        self.assertEqual(status, "incomplete")
        self.assertIn(P + f"run incomplete: {4 * 10**15 - 28} of {4 * 10**15} expected exchanges are missing "
                          "(7 of 1000000000000000 declared rounds present)", reasons)

    def test_a_caller_that_found_nothing_is_not_a_caller_that_checked_nothing(self):
        # independent checker: an empty `bound` was read as "no binding asked for", so a record
        # naming files that were never found passed a direct call
        samples = [replace(exchange(h, r, START + 10 * r * S, 10 * MS), wq1_ns=500, wq4_ns=500)
                   for r in range(3) for h in HOSTS]
        manifest = manifest_for(samples)
        record = dict(schema=evidence.COMPLETE_SCHEMA, run_id=manifest["run_id"], rounds_completed=3,
                      rows=len(samples), run_sha256="x", conditions_sha256="c" * 64)
        full = dict(run_id=manifest["run_id"], conditions_sha256="c" * 64, manifest_sha256=None)
        self.assertEqual(evidence.completion(samples, manifest, record, run_sha256="x", bound=full), ("complete", []))
        _, reasons = evidence.completion(samples, manifest, record, run_sha256="x", bound={})
        self.assertEqual(reasons, [P + "the conditions file the completion record names is not present"])
        with self.assertRaisesRegex(RunError, "does not match the manifest"):
            evidence.completion(samples, manifest, dict(record, manifest_sha256="m" * 64), run_sha256="x",
                                bound=dict(run_id=manifest["run_id"], conditions_sha256="c" * 64))

    def test_counting_the_owed_rows_gives_what_listing_them_gave(self):
        # the rule replaced, kept here as the reference: every (name, round) owed, as a set
        import random
        def listed(samples, names, rounds):
            kissed = {}
            for s in samples:
                if not s.ok and s.error.startswith("kiss"):
                    kissed[s.ip] = min(kissed.get(s.ip, s.round), s.round)
            present = {(s.server, s.round) for s in samples}
            owed = {(name, r) for name, address in names.items() for r in range(rounds)
                    if r < kissed.get(address, rounds) or (r == kissed.get(address) and (name, r) in present)}
            return len(owed - present), len(owed)
        rng = random.Random(23)
        names = dict(zip(HOSTS, ("192.0.2.1", "192.0.2.1", "192.0.2.2", "192.0.2.3")))   # two names at one address
        seen_missing = seen_kiss = 0
        for _ in range(400):
            rounds = rng.randint(1, 12)
            kiss_at = {address: rng.randrange(rounds) for address in set(names.values()) if rng.random() < 0.4}
            samples = []
            for name, address in names.items():
                for r in range(rounds):
                    if r > kiss_at.get(address, rounds) or rng.random() < 0.15:
                        continue              # never queried after a kiss; otherwise a row lost at random
                    s = exchange(name, r, START + 10 * r * S, 10 * MS)
                    s.ip = address
                    if r == kiss_at.get(address) and rng.random() < 0.7:
                        s.ok, s.error, s.stratum = False, "kiss-o'-death RATE", 0
                    samples.append(s)
            if not samples:
                continue
            manifest = dict(rounds=rounds, qpc_hz=10_000_000, capture_contract=3,
                            servers=[dict(server=n, ip=a) for n, a in names.items()])
            missing, owed = listed(samples, names, rounds)
            _, reasons = evidence.completion(samples, manifest, None, run_sha256="x")
            said = [r for r in reasons if "run incomplete" in r]
            seen_missing += bool(missing)
            seen_kiss += any(not s.ok for s in samples)
            if missing:
                self.assertEqual(len(said), 1, reasons)
                self.assertTrue(said[0].startswith(P + f"run incomplete: {missing} of {owed} expected exchanges are missing"), said)
            else:
                self.assertEqual(said, [])
        self.assertGreater(min(seen_missing, seen_kiss), 50)      # the cases were really exercised

    def test_a_round_count_that_is_not_a_count(self):
        rows = v2_rows()
        for rounds in (0, -5, True, 187.0, "187"):
            with self.subTest(rounds=rounds):
                self.refused(self.judge(rows, manifest=manifest_for(rows, rounds=rounds)), P + "the manifest declares no round count")

    def test_completion_without_the_bundle_still_checks_what_it_is_given(self):
        # the function is also called directly; with no bundle it checks the record's own fields only
        rows = v2_rows()
        record = dict(schema=COMPLETE_SCHEMA, run_id="20300101T000000Z", rows=len(rows), rounds_completed=187,
                      run_sha256="x", conditions_sha256=None)
        self.assertEqual(evidence.completion(rows, manifest_for(rows), record, run_sha256="x"), ("complete", []))
        with self.assertRaises(RunError):
            evidence.completion(rows, manifest_for(rows), dict(record, rounds_completed=188), run_sha256="x")


class LinkEvidence(Case):
    """Second review, P1: one snapshot is not evidence about a whole run."""

    def test_no_conditions_at_all(self):
        self.refused(self.judge(v2_rows(), conditions=None), "link continuity was not checked")

    def test_one_disconnected_snapshot_before_the_run(self):
        # this single record used to turn "insufficient" into a clean pass
        got = self.judge(v2_rows(), conditions=[dict(state="disconnected", q_ns=0, t_ns=O0)])
        self.assertNotEqual(got[0], 0, got[1])
        self.refused(got, P + "link state not established for 31 of 31 windows")

    def test_one_connected_snapshot_at_the_start_does_not_cover_the_run(self):
        self.refused(self.judge(v2_rows(), conditions=snaps_for(v2_rows())[:1]),
                     P + "link state not established for 31 of 31 windows")

    def test_coverage_must_reach_the_start(self):
        late = [c for c in snaps_for(v2_rows()) if c["q_ns"] > START + 200 * S]
        self.refused(self.judge(v2_rows(), conditions=late), P + "link state not established for 4 of 31 windows")

    def test_coverage_must_reach_the_end(self):
        early = [c for c in snaps_for(v2_rows()) if c["q_ns"] < START + 1500 * S]
        # the last snapshot is at 1499 s: windows 24 (1440 to 1500 s) to 30 have a part nothing covers
        self.refused(self.judge(v2_rows(), conditions=early), P + "link state not established for 7 of 31 windows")

    def test_a_stale_stretch_in_the_middle_is_unknown(self):
        # snapshots stop for five minutes: nothing says the link held
        holed = [c for c in snaps_for(v2_rows()) if not START + 600 * S < c["q_ns"] < START + 900 * S]
        # neighbours at 599 s and 959 s, 360 s apart: windows 9 (540 to 600 s) to 15 (900 to 960 s)
        self.refused(self.judge(v2_rows(), conditions=holed), P + "link state not established for 7 of 31 windows")

    def test_control_a_stretch_inside_the_allowed_gap_is_covered(self):
        # one snapshot missing: 120 s between neighbours, the declared limit for a 10 s period
        snaps = snaps_for(v2_rows())
        code, shown, payload = self.judge(v2_rows(), conditions=snaps[:5] + snaps[6:])
        self.assertEqual((code, payload["link_unknown_windows"]), (0, 0), shown)

    def test_snapshots_parsed_from_a_listing_without_the_access_point_cannot_qualify(self):
        # third review, P0: end to end, from the listing text to the exit code
        from utc_quorum.conditions import parse_wlan
        listing = "Name : Wi-Fi\nState : connected\nBand : 6 GHz\nChannel : 53\n"
        for ap, expected in (("AP BSSID : 02:00:00:00:00:01\n", 0), ("", 3)):
            with self.subTest(ap=ap):
                link = parse_wlan(listing + ap, "fixture")
                snaps = [dict(c, **link) for c in snaps_for(v2_rows())]
                code, shown, payload = self.judge(v2_rows(), conditions=snaps)
                self.assertEqual(code, expected, shown)
                self.assertEqual(payload["link_unknown_windows"], 0 if ap else 31)

    def test_a_snapshot_without_an_identity_does_not_cover(self):
        self.refused(self.judge(v2_rows(), conditions=snaps_for(v2_rows(), link_id=None)),
                     P + "link state not established for 31 of 31 windows")

    def test_a_disconnected_snapshot_mid_run_invalidates_and_the_rest_stays_in_the_denominator(self):
        snaps = snaps_for(v2_rows())
        snaps[10] = dict(snaps[10], state="disconnected", link_id=None)
        code, shown, payload = self.judge(v2_rows(), conditions=snaps)
        self.assertEqual(code, 1, shown)                       # windows 8 to 10 are lost: coverage 28/31 fails
        self.assertEqual(payload["windows"], 31)
        self.assertEqual(sorted(payload["invalidated_windows"]), ["10", "8", "9"])
        self.assertEqual(payload["verdicts"]["quorum_coverage_min"], "FAIL")

    def test_snapshots_out_of_time_order_cannot_be_judged(self):
        snaps = snaps_for(v2_rows())
        snaps[3], snaps[4] = snaps[4], snaps[3]
        self.refused(self.judge(v2_rows(), conditions=snaps), "conditions snapshots are not in time order", code=2)

    def test_a_snapshot_time_far_outside_the_run_cannot_be_judged(self):
        # R45: this used to walk every window between the run and the wild time
        snaps = snaps_for(v2_rows())
        snaps[-1] = dict(snaps[-1], q_ns=10**24, link_id="b"*12)
        got = self.judge(v2_rows(), conditions=snaps)
        self.refused(got, "a conditions snapshot's time is far outside the run", code=2)


class Agreement(Case):
    """Third review, P0 for Experiment A, end to end: the reviewer's fixture (offsets 0, +0.1 ms
    and +40 ms) and its controls. The window result still names the two that agree."""

    THREE = ("a.nist.gov", "b.navy.mil", "c.apple.com")

    def rows(self, biases_ms, minutes=31):
        hosts = (*self.THREE, "d.example.org")[:len(biases_ms)]
        return [replace(exchange(server, rnd, START + 10 * rnd * S + i * 300 * MS, (10 + 4 * i) * MS, ppm=20,
                                 bias=round(biases_ms[i] * MS)), wq1_ns=500, wq4_ns=500)
                for rnd in range(minutes * 6 + 1) for i, server in enumerate(hosts)]

    def test_two_of_three_agreeing_is_not_three_operators_agreeing(self):
        code, shown, payload = self.judge(self.rows((0, 0.1, 40)))
        self.assertEqual(code, 1, shown)
        self.assertEqual((payload["min_agreeing"], payload["windows_below_min_agreeing"], payload["windows_formed"]), (3, 31, 31))
        self.assertEqual((payload["measured"]["quorum_coverage_min"], payload["verdicts"]["quorum_coverage_min"]), (0.0, "FAIL"))
        self.assertEqual(payload["measured"]["span_under_1ms_min"], 0.0)
        self.assertIsNone(payload["measured"]["span_max_ms"])          # not the 0.1 ms of the two that agree
        self.assertIn("agreement below the declared minimum of 3 operators in 31 of 31 judged windows", shown.splitlines())
        self.assertFalse(payload["qualifying"])

    def test_the_majority_is_still_computed_and_named(self):
        from utc_quorum.windows import evaluate
        results, _ = evaluate(self.rows((0, 0.1, 40)))
        self.assertEqual({(w.voters, tuple(w.members)) for w in results}, {(3, ("a.nist.gov", "b.navy.mil"))})
        self.assertTrue(all(w.formed and len(w.bound_voters) == 3 for w in results))

    def test_control_three_of_three_agreeing_qualifies(self):
        code, shown, payload = self.judge(self.rows((0, 0.1, 0.2)))
        self.assertEqual((code, payload["windows_below_min_agreeing"], payload["min_agreeing"]), (0, 0, 3), shown)
        self.assertNotIn("agreement below the declared minimum", shown)

    def test_control_three_of_four_agreeing_qualifies_with_one_outvoted(self):
        code, shown, payload = self.judge(self.rows((0, 0.1, 0.2, 40)))
        self.assertEqual((code, payload["windows_below_min_agreeing"]), (0, 0), shown)
        self.assertIn("operators outvoted: 31", shown)

    def test_a_profile_may_declare_another_minimum_before_the_run(self):
        four = {"test/qpc-four": dict(PROFILE, min_agreeing=4)}
        got = self.judge(self.rows((0, 0.1, 0.2, 40)), profile="test/qpc-four", profiles=four)
        self.assertEqual((got[0], got[2]["min_agreeing"], got[2]["windows_below_min_agreeing"]), (1, 4, 31), got[1])
        two = {"test/qpc-two": dict(PROFILE, min_agreeing=2)}     # a majority diagnostic, declared as one
        got = self.judge(self.rows((0, 0.1, 40)), profile="test/qpc-two", profiles=two)
        self.assertEqual((got[0], got[2]["min_agreeing"], got[2]["windows_below_min_agreeing"]), (0, 2, 0), got[1])

    def test_one_window_below_the_minimum_is_counted_not_dropped(self):
        rows = self.rows((0, 0.1, 0.2))
        for r in rows:
            if r.server == "c.apple.com" and 60 <= r.round < 66:      # window 10: the third operator is 40 ms away
                r.t2_ns += 40 * MS
                r.t3_ns += 40 * MS
                r.offset_s += 0.040
        code, shown, payload = self.judge(rows)
        self.assertEqual(payload["windows_below_min_agreeing"], 1, shown)
        self.assertEqual(payload["measured"]["quorum_coverage_min"], 30 / 31)
        self.assertEqual((code, payload["verdicts"]["quorum_coverage_min"]), (1, "FAIL"))

    def test_the_declared_v1_profile_keeps_its_majority_scores(self):
        # historical: a schema v1 run in which two of three agree is scored as it always was
        run = v1_run(31, offsets_ms={"a.nist.gov": 0.0, "b.usno.navy.mil": 0.1, "c.apple.com": 40.0})
        code, shown, payload = self.judge(run, manifest=None, conditions=None, complete=None,
                                          profile="wht/utc-quorum-acceptance-v1")
        self.assertEqual((payload["measured"]["quorum_coverage_min"], payload["measured"]["span_under_1ms_min"]), (1.0, 1.0), shown)
        self.assertEqual((payload["min_agreeing"], payload["windows_below_min_agreeing"]), (None, 0))
        self.assertNotIn("agreement below the declared minimum", shown)


class DeclaredProfile(Case):
    """Third review, P0 correction: a capture may name the profile it was made for. A result
    under any other profile, or under that name with another definition, is exploratory."""

    def named(self, **changes):
        rows = v2_rows()
        declared = dict(dict(id="test/qpc-v1", sha256=evidence.object_sha256(PROFILE)), **changes)
        return self.judge(rows, manifest=manifest_for(rows, profile=declared))

    def test_control_the_profile_the_capture_named_qualifies(self):
        code, shown, payload = self.named()
        self.assertEqual((code, payload["declared_profile"]),
                         (0, dict(id="test/qpc-v1", sha256=evidence.object_sha256(PROFILE))), shown)

    def test_control_a_capture_that_named_none_is_judged_under_the_profile_asked_for(self):
        code, shown, payload = self.judge(v2_rows())
        self.assertEqual((code, payload["declared_profile"]), (0, None), shown)

    def test_another_profile_than_the_one_the_capture_named(self):
        got = self.named(id="other/profile-v2")
        self.refused(got, "exploratory: the capture was made for another profile than the one this result is under")
        self.assertTrue(got[2]["exploratory"])

    def test_the_named_profile_with_another_definition(self):
        got = self.named(sha256="00" * 32)
        self.refused(got, "exploratory: the profile's definition is not the one the capture named")

    def test_a_declaration_that_cannot_be_read(self):
        rows = v2_rows()
        for bad in ("test/qpc-v1", {"id": "test/qpc-v1"}, {"id": 3, "sha256": "x"}, []):
            with self.subTest(bad=bad):
                self.refused(self.judge(rows, manifest=manifest_for(rows, profile=bad)),
                             "the manifest's profile declaration cannot be read", code=2)


class Legacy(Case):
    """Schema v1 runs are replays of old captures: no manifest, conditions or completion record
    was ever written for them, and the result says so.

    Third review, P1: these tests used to require `qualifying: true` for a passing replay. That
    let a consumer reading the flag alone take a replay for a campaign. A passing replay still
    exits 0 (the earlier frozen suite requires that) under its own status, `legacy replay`;
    `qualifying` is true for a fully evidenced campaign and for nothing else."""

    V1 = dict(manifest=None, conditions=None, complete=None, profile="wht/utc-quorum-acceptance-v1")

    def test_control_a_clean_v1_run_still_passes_and_is_marked_as_a_legacy_replay(self):
        code, shown, payload = self.judge(v1_run(31), manifest=None, conditions=None, complete=None,
                                          profile="wht/utc-quorum-acceptance-v1")
        self.assertEqual((code, payload["qualifying"], payload["legacy_replay"], payload["completion"]),
                         (0, False, True, "not recorded"), shown)
        self.assertEqual((payload["qualification"], payload["outcome"], payload["campaign_mode"]), ("legacy replay", 0, False))
        self.assertIn("qualification: LEGACY REPLAY PASS (not a campaign qualification: a schema v1 run has no "
                      "manifest, link record or completion record to qualify on)", shown.splitlines())
        self.assertNotIn("QUALIFYING PASS", shown)
        self.assertEqual(set(payload["verdicts"].values()), {"PASS"})       # the metrics are what they always were
        self.assertIn("completion: not recorded (legacy replay: no manifest was written for this run)", shown.splitlines())
        self.assertEqual(payload["inputs"], {"completion": None, "conditions": None, "manifest": None})

    def test_campaign_mode_does_not_take_a_replay_for_a_campaign(self):
        code, shown, payload = self.judge(v1_run(31), args=("--campaign",), **self.V1)
        self.assertEqual((code, payload["outcome"], payload["qualifying"], payload["qualification"], payload["campaign_mode"]),
                         (3, 3, False, "none", True), shown)
        self.assertEqual(set(payload["verdicts"].values()), {"PASS"})
        self.assertIn(P + "a schema v1 run is a legacy replay, not a campaign", shown.splitlines())
        self.assertIn("qualification: not qualifying", shown)

    def test_a_failing_replay_has_no_status_in_either_mode(self):
        bad = v1_run(31, offsets_ms={"a.nist.gov": 0.0, "b.usno.navy.mil": 1.5, "c.apple.com": 3.0})
        for args, code in (((), 1), (("--campaign",), 1)):
            with self.subTest(args=args):
                got = self.judge(bad, args=args, **self.V1)
                self.assertEqual((got[0], got[2]["qualifying"], got[2]["qualification"]), (code, False, "none"), got[1])

    def test_a_short_replay_has_no_status(self):
        got = self.judge(v1_run(5), **self.V1)
        self.assertEqual((got[0], got[2]["qualifying"], got[2]["qualification"]), (3, False, "none"), got[1])

    def test_a_v1_prefix_of_a_declared_run_cannot_qualify(self):
        manifest = dict(schema="wht/ntp-run-manifest-v1", run_id="20300101T000000Z", rounds=360, period_s=10,
                        started_utc="2030-01-15T08:00:00Z")
        got = self.judge(v1_run(31), manifest=manifest, conditions=None, complete=None,
                         profile="wht/utc-quorum-acceptance-v1")
        # 93 rounds of three servers and a closing row: 280 of 3 x 360
        self.refused(got, P + "run incomplete: 800 of 1080 expected exchanges are missing (94 of 360 declared rounds present)")
        # the fixture's closing round holds one server only, so against its own round count 2 are missing
        got = self.judge(v1_run(31), manifest=dict(manifest, rounds=94), conditions=None, complete=None,
                         profile="wht/utc-quorum-acceptance-v1")
        self.refused(got, P + "run incomplete: 2 of 282 expected exchanges are missing")
        # control: with the closing round filled in, the same manifest makes the run complete
        last = [json.loads(line) for line in v1_run(31).splitlines()][-1]
        filled = v1_run(31) + "".join(json.dumps(dict(last, server=n, ip=DISTINCT[n], t1_ns=last["t1_ns"] + k)) + "\n"
                                      for k, n in enumerate(("b.usno.navy.mil", "c.apple.com"), 1))
        code, shown, payload = self.judge(filled, manifest=dict(manifest, rounds=94), conditions=None, complete=None,
                                          profile="wht/utc-quorum-acceptance-v1")
        self.assertEqual((code, payload["completion"], payload["qualifying"], payload["qualification"]),
                         (0, "complete", False, "legacy replay"), shown)

    def test_missing_offsets_cannot_be_judged(self):
        rows = [json.loads(line) for line in v1_run(31).splitlines()]
        text = "".join(json.dumps({k: v for k, v in r.items() if k != "offset_s"}) + "\n" for r in rows)
        got = self.judge(text, manifest=None, conditions=None, complete=None, profile="wht/utc-quorum-acceptance-v1")
        self.refused(got, "successful row without offset_s", code=2)

    def test_every_reply_in_round_zero_cannot_be_judged(self):
        rows = [dict(json.loads(line), round=0) for line in v1_run(31).splitlines()]
        got = self.judge("".join(json.dumps(r) + "\n" for r in rows), manifest=None, conditions=None, complete=None,
                         profile="wht/utc-quorum-acceptance-v1")
        self.refused(got, "second row for one server, interface and round", code=2)

    def test_an_interrupted_last_line_cannot_qualify(self):
        got = self.judge(v1_run(31), manifest=None, conditions=None, complete=None, tail='{"server": "a.nist',
                         profile="wht/utc-quorum-acceptance-v1")
        self.refused(got, P + "the run file ends in an incomplete line")


class Exploratory(Case):
    """An exploratory result is never exit 0, however many windows it has."""

    def test_another_window_width_with_enough_windows(self):
        got = self.judge(v1_run(62), manifest=None, conditions=None, complete=None, args=("--window", "120"),
                         profile="wht/utc-quorum-acceptance-v1")
        self.refused(got, "exploratory: window is not the declared 60 s")
        self.assertEqual((got[2]["judged_windows"], got[2]["exploratory"], set(got[2]["verdicts"].values())), (31, True, {"PASS"}))
        self.assertIn("qualification: not qualifying (exploratory: window is not the declared 60 s)", got[1].splitlines())

    def test_a_profile_declared_after_the_run_started(self):
        late = dict(PROFILE, declared_utc="2031-01-01T00:00:00Z")
        with mock.patch.dict("tests.test_qualification.PROFILE", late):
            got = self.judge(v2_rows())
        self.refused(got, "exploratory: the profile was declared after this run started")
        self.assertEqual(set(got[2]["verdicts"].values()), {"PASS"})

    def test_a_failing_exploratory_run_still_exits_1(self):
        got = self.judge(v1_run(62, {"a.nist.gov": 0.0, "b.usno.navy.mil": 0.2, "c.apple.com": 3.0}), manifest=None,
                         conditions=None, complete=None, args=("--window", "120"), profile="wht/utc-quorum-acceptance-v1")
        self.assertEqual((got[0], got[2]["outcome"], got[2]["qualifying"], got[2]["exploratory"]), (1, 1, False, True))


class Grid(Case):
    def test_a_tiny_window_is_refused_before_any_span_is_walked(self):
        # a 1 us window over half an hour is 1.9e9 windows; a gap would have walked millions of them first
        rows = [r for r in v2_rows() if not 60 <= r.round < 70]
        with mock.patch("utc_quorum.conditions.range", side_effect=AssertionError("walked a span"), create=True):
            got = self.judge(rows, manifest=manifest_for(v2_rows()), args=("--window", "0.000001"))
        self.refused(got, "more than 100000 windows is not one run", code=2)

    def test_a_window_narrower_than_a_nanosecond_is_refused(self):
        self.refused(self.judge(v2_rows(), args=("--window", "1e-12")), "narrower than 1 ns", code=2)


if __name__ == "__main__":
    unittest.main()
