import contextlib, io, json, tempfile, unittest
from unittest import mock
from pathlib import Path
import analyze
from utc_quorum.report import LEGACY_LINE, LIMITS

RESULTS = Path(analyze.HERE) / "results"
S = 10**9
T0 = 1_900_000_000 * S          # 2030: after the v1 profile was declared, so not exploratory
CLEAN = {"a.nist.gov": 0.0, "b.usno.navy.mil": 0.2, "c.apple.com": 0.4}
DISTINCT = {"a.nist.gov": "192.0.2.1", "b.usno.navy.mil": "192.0.2.2", "c.apple.com": "192.0.2.3"}
ONE_ADDRESS = dict.fromkeys(DISTINCT, "192.0.2.1")


def v1_run(windows, offsets_ms=CLEAN, addresses=DISTINCT):
    """A schema v1 run: three operators at three addresses, three exchanges each per 60 s window,
    then one row that closes the last window. (Second review, finding B: this fixture used to
    give all three names one address and still passed; `ONE_ADDRESS` keeps that as a refusal.)"""
    def row(server, rnd, t_s, off_ms):
        return dict(server=server, ip=addresses[server], round=rnd, t1_ns=T0 + int(t_s * S), ok=True, error="",
                    stratum=1, leap=0, refid="X", root_delay_s=0.0, root_disp_s=0.0, offset_s=off_ms / 1e3,
                    delay_s=0.010)
    rows = [row(server, w * 3 + k, w * 60 + sec + i, off)
            for w in range(windows) for k, sec in enumerate((5, 25, 45))
            for i, (server, off) in enumerate(offsets_ms.items())]
    rows.append(row("a.nist.gov", windows * 3, windows * 60 + 5, 0.0))
    return "".join(json.dumps(r) + "\n" for r in rows)


def run_analyze(path, *args, results_dir=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = analyze.main([str(path), *args], results_dir=results_dir)
    return code, out.getvalue() + err.getvalue()


class Outcomes(unittest.TestCase):
    """I2: exit codes 0, 1, 2 and 3 against a temporary results directory."""

    def analyze(self, text, *args):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "20300101T000000Z.jsonl"
            run.write_text(text, encoding="utf-8")
            out = Path(d) / "results"
            code, shown = run_analyze(run, *args, results_dir=out)
            files = sorted(out.glob("*.json")) if out.exists() else []
            payloads = [json.loads(p.read_text(encoding="utf-8")) for p in files]
        return code, shown, payloads

    def test_every_criterion_passing_with_enough_windows_exits_0(self):
        code, shown, [payload] = self.analyze(v1_run(31))
        self.assertEqual(code, 0, shown)
        self.assertEqual((payload["outcome"], payload["judged_windows"], payload["min_windows"]), (0, 31, 30))
        self.assertEqual((payload["reasons"], payload["exploratory"]), ([], False))
        self.assertEqual(payload["limits"], LIMITS)                                    # I10
        self.assertTrue(payload["legacy_widths"]); self.assertIn(LEGACY_LINE, shown)

    def test_three_names_at_one_address_cannot_pass(self):
        # the passing control above with only the address column changed: one source, three names
        code, shown, [payload] = self.analyze(v1_run(31, addresses=ONE_ADDRESS))
        self.assertEqual((code, payload["outcome"], payload["windows_formed"]), (1, 1, 0), shown)
        self.assertEqual(payload["verdicts"]["quorum_coverage_min"], "FAIL")

    def test_a_failing_criterion_exits_1(self):
        code, shown, [payload] = self.analyze(v1_run(31, {**CLEAN, "c.apple.com": 1.5}))
        self.assertEqual((code, payload["outcome"]), (1, 1))
        self.assertIn("FAIL", shown)

    def test_a_fail_still_exits_1_with_too_few_windows(self):
        code, shown, _ = self.analyze(v1_run(2, {**CLEAN, "c.apple.com": 1.5}))
        self.assertEqual(code, 1)
        self.assertIn("insufficient evidence: 2 judged windows, minimum 30", shown)

    def test_too_few_windows_exits_3_even_when_everything_passes(self):
        # I3: four PASS on 2 windows is insufficient evidence
        code, shown, [payload] = self.analyze(v1_run(2))
        self.assertEqual(code, 3)
        self.assertNotIn("FAIL", shown)
        self.assertIn("insufficient evidence: 2 judged windows, minimum 30", shown.splitlines())
        self.assertEqual((payload["judged_windows"], payload["reasons"]),
                         (2, ["insufficient evidence: 2 judged windows, minimum 30"]))

    def test_a_window_other_than_60_s_is_exploratory(self):
        code, shown, [payload] = self.analyze(v1_run(62), "--window", "120")
        self.assertIn("exploratory: window is not the declared 60 s", shown.splitlines())
        self.assertTrue(payload["exploratory"])
        self.assertEqual(payload["reasons"], ["exploratory: window is not the declared 60 s"])
        # Second review, P1: this used to assert exit 0 ("exploratory is reported, it does not change
        # the outcome"). Exit 0 now means a qualifying pass only; every criterion still passes here.
        self.assertEqual((code, payload["outcome"], payload["qualifying"]), (3, 3, False))
        self.assertEqual(set(payload["verdicts"].values()), {"PASS"})

    def test_a_window_that_is_not_a_finite_positive_number_exits_2(self):
        for bad in ("0", "-60", "nan", "inf"):
            with self.subTest(window=bad):
                code, shown, payloads = self.analyze(v1_run(31), "--window", bad)
                self.assertEqual((code, payloads), (2, []))
                self.assertIn("--window", shown)
                self.assertEqual(len(shown.strip().splitlines()), 1)

    def test_a_defect_exits_2(self):
        code, shown, payloads = self.analyze("not json\n" + v1_run(31))
        self.assertEqual((code, payloads), (2, []))
        self.assertIn("defect: line 1: malformed line", shown)

    def test_a_crash_exits_2_not_1(self):
        for target in ("evaluate", "measure", "load_run"):
            with self.subTest(target=target), mock.patch.object(analyze, target, side_effect=RuntimeError("boom")):
                code, shown, payloads = self.analyze(v1_run(31))
            self.assertEqual((code, payloads), (2, []))
            self.assertIn("cannot judge this run: RuntimeError", shown)
            self.assertNotIn("boom", shown)

    def test_a_run_file_that_cannot_be_read_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            code, shown = run_analyze(Path(d) / "missing.jsonl", results_dir=Path(d) / "results")
            self.assertFalse((Path(d) / "results").exists())
        self.assertEqual(code, 2)
        self.assertIn("cannot judge this run: FileNotFoundError", shown)


class LinkContinuity(unittest.TestCase):
    """I3: a schema v2 run whose link continuity was not checked cannot PASS. No profile in PROFILES is
    for the QPC timescale, so this test adds one for its own duration only."""
    PROFILE = dict(declared_utc="2000-01-01T00:00:00Z", timescale="qpc", skip_acquiring=False,
                   criteria=dict(quorum_coverage_min=0.5, span_under_1ms_min=0.5, span_max_ms=5.0,
                                 voter_bias_range_max_ms=5.0))

    def analyze(self, conditions):
        from dataclasses import asdict
        from tests.test_windows import ex
        rows = [ex(server, 1000 + w * 60 + sec, 10 if sec == 0 else 30, bias, rnd=3 * w + k)
                for w in range(31) for k, sec in enumerate((0, 25, 50))
                for server, bias in (("a.nist.gov", 0), ("b.navy.mil", 300_000), ("c.apple.com", 600_000))]
        rows.append(ex("a.nist.gov", 1000 + 31 * 60, 10, rnd=93))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(analyze.PROFILES, {"test/qpc-v1": self.PROFILE}):
            run = Path(d) / "20300101T000000Z.jsonl"
            derived = ("offset_s", "delay_s")     # left out: the loader recomputes them from the raw times
            run.write_text("".join(json.dumps({k: v for k, v in asdict(s).items() if k not in derived}) + "\n"
                                   for s in rows), encoding="utf-8")
            if conditions is not None:
                (Path(d) / "20300101T000000Z.conditions.jsonl").write_text(conditions, encoding="utf-8")
            return run_analyze(run, "--profile", "test/qpc-v1", results_dir=Path(d) / "results")

    def snap(self, t_s, **kw):
        return json.dumps(dict(dict(t_ns=10**18 + t_s * S, q_ns=t_s * S, state="connected", link_id="a",
                                    band="5 GHz", channel=36), **kw)) + "\n"

    def test_no_conditions_file_exits_3(self):
        code, shown = self.analyze(None)
        self.assertEqual(code, 3, shown)
        self.assertIn("link continuity was not checked", shown.splitlines())

    def test_no_readable_snapshot_exits_3(self):
        code, shown = self.analyze(self.snap(1000, state=None) + self.snap(2000, state=None))
        self.assertEqual(code, 3, shown)
        self.assertIn("link continuity was not checked", shown.splitlines())

    def test_two_snapshots_far_apart_do_not_cover_the_run(self):
        # Second review, P1: this used to exit 0. Two snapshots 1000 s apart say nothing about the
        # link between them, and neither reaches the run's end.
        code, shown = self.analyze(self.snap(1000) + self.snap(2000))
        self.assertEqual(code, 3, shown)
        self.assertNotIn("link continuity was not checked", shown)
        self.assertIn("insufficient evidence: link state not established for 31 of 31 windows", shown.splitlines())

    def test_snapshots_covering_the_run_establish_the_link(self):
        # the run still cannot qualify (it has no manifest); tests/test_qualification.py holds the passing control
        code, shown = self.analyze("".join(self.snap(990 + 60 * k) for k in range(33)))
        self.assertEqual(code, 3, shown)
        self.assertNotIn("link", "".join(line for line in shown.splitlines() if line.startswith("insufficient")))
        self.assertIn("insufficient evidence: no capture manifest", shown.splitlines())


class CannotBeJudged(unittest.TestCase):
    def check(self, text):
        before = sorted(p.name for p in RESULTS.glob("*")) if RESULTS.exists() else []
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "20300101T000000Z.jsonl"
            p.write_text(text, encoding="utf-8")
            code, shown = run_analyze(p)
        after = sorted(p.name for p in RESULTS.glob("*")) if RESULTS.exists() else []
        self.assertEqual(before, after)      # no result file for an unjudgeable run
        return code, shown

    def test_empty_run_exits_2(self):
        self.assertEqual(self.check("")[0], 2)

    def test_defect_exits_2_and_is_printed(self):
        good = dict(server="a.nist.gov", ip="192.0.2.1", round=0, t1_ns=10**18, ok=False, schema="wht/ntp-exchange-v2")
        code, shown = self.check("not json\n" + json.dumps(good) + "\n")
        self.assertEqual(code, 2)
        self.assertIn("defect: line 1: malformed line", shown)


class CannotWrite(unittest.TestCase):
    def test_store_failure_exits_2_not_1(self):
        # I2: built here, so it never depends on a recorded run being present
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "20300101T000000Z.jsonl"
            run.write_text(v1_run(31, {**CLEAN, "c.apple.com": 1.5}), encoding="utf-8")   # would exit 1
            with mock.patch.object(analyze, "store_result", side_effect=OSError("disk full")):
                code, shown = run_analyze(run, results_dir=Path(d) / "results")
        self.assertEqual(code, 2)
        self.assertIn("cannot judge this run: OSError", shown)


if __name__ == "__main__":
    unittest.main()
