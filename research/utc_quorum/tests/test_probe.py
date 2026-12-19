import contextlib, io, json, re, tempfile, time, unittest
from unittest import mock
from pathlib import Path
import probe
from utc_quorum.exchange import SCHEMA, Sample
from utc_quorum.pacing import Pacer

IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
MAC = re.compile(r"[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}")


class FakeTime:
    def __init__(self):
        self.now = 1000.0
    def clock(self):
        return self.now
    def sleep(self, s):
        self.now += s


class Recorder:
    """A pacer and query function that log every call, in order."""
    def __init__(self, kiss=()):
        self.events, self.kiss = [], set(kiss)
    def wait(self, address):
        self.events.append(("wait", address))
    def sent(self, address):
        self.events.append(("sent", address))
    def query(self, name, address, rnd, timeout, *, label=""):
        self.events.append(("query", address))
        error = "kiss-o'-death RATE" if (name, rnd) in self.kiss else "timeout"
        return Sample(server=name, ip=address, round=rnd, t1_ns=10**18, ok=False, error=error, schema=SCHEMA,
                      q1_ns=10**12, label=label)
    def prewake(self, gateway):
        self.events.append(("prewake", gateway))


def run_capture(rec, targets, rounds=3, **kw):
    t = FakeTime()
    out, cond, hop = io.StringIO(), io.StringIO(), kw.pop("hop_out", None)
    args = dict(targets=targets, rounds=rounds, period_s=10.0, timeout=1.0, label="x", prewake_ms=0.0, gateway=None,
                query_fn=rec.query, pacer=rec, clock=t.clock, sleep=t.sleep, out=out, cond=cond, hop_out=hop,
                snapshot_fn=lambda: {"state": "connected"}, hop_fn=lambda g, p: (0.002, "tcp:53"),
                prewake_fn=rec.prewake, qpc_fn=lambda: 5, shuffle=lambda order: None)
    args.update(kw)
    samples = probe.capture(**args)
    return samples, out.getvalue(), cond.getvalue()


class Timed:
    """A query function that records the fake time of every query; each takes 20 ms."""
    def __init__(self, t):
        self.t, self.at = t, {}
    def query(self, name, address, rnd, timeout, *, label=""):
        self.at.setdefault(name, []).append(self.t.now)
        self.t.sleep(0.02)
        return Sample(server=name, ip=address, round=rnd, t1_ns=10**18, ok=False, error="timeout", schema=SCHEMA,
                      q1_ns=10**12, label=label)


class OneLoopOneCadence(unittest.TestCase):
    """Third review, experiment design: what the round loop does today when one address has a
    longer spacing than the period. This is the behaviour `nist_refusal` exists to keep out of a
    capture, and the reason a slow monitor cannot simply be added to a fast roster: the loop
    waits for it, and every server after it waits too. A characterisation, with a fake clock;
    nothing is sent and `main` still refuses this roster. Replace it when a monitor has its own
    schedule (docs/NEXT-EXPERIMENT.md, section 2.3, "A monitor on its own schedule")."""

    FAST = {"a.example.org": "192.0.2.1", "b.example.net": "192.0.2.2", "c.example.com": "192.0.2.3"}

    def starts(self, targets, rounds=4):
        t = FakeTime()
        timed = Timed(t)
        pacer = probe.nist_spacing(Pacer(probe.PACER_SPACING_S, clock=t.clock, sleep=t.sleep), targets)
        run_capture(Recorder(), targets, rounds=rounds, query_fn=timed.query, pacer=pacer, clock=t.clock, sleep=t.sleep)
        return {name: [round(b - a, 2) for a, b in zip(at, at[1:])] for name, at in timed.at.items()}

    def test_control_a_fast_roster_keeps_its_period(self):
        self.assertEqual(self.starts(self.FAST), {name: [10.0, 10.0, 10.0] for name in self.FAST})

    def test_a_256_s_address_in_the_loop_sets_the_pace_of_every_server(self):
        gaps = self.starts({**self.FAST, "time-a.nist.gov": "192.0.2.9"})
        self.assertTrue(all(g >= 256 for g in gaps["time-a.nist.gov"]), gaps)      # NIST's request is kept
        # Measured: 10.0 s, then 246.3 s, then 256.02 s. The slow address is last in this order,
        # so the first round is unaffected and its second query holds round 1 open; from then
        # on the fast roster runs at the slow address's pace, not its own 10 s.
        for name in self.FAST:
            self.assertEqual(gaps[name][0], 10.0, gaps)
            self.assertTrue(all(g > 240 for g in gaps[name][1:]), gaps)

    def test_queried_first_the_slow_address_holds_every_round(self):
        # shuffled to the front it still holds the loop: the wait is before its query, in line
        gaps = self.starts({"time-a.nist.gov": "192.0.2.9", **self.FAST})
        self.assertTrue(all(g >= 256 for name in self.FAST for g in gaps[name]), gaps)


class CaptureLoop(unittest.TestCase):
    """I13: the loop body, with fakes; nothing is sent."""

    def test_kiss_of_death_stops_every_later_query_to_that_address(self):
        # I7: two names share 192.0.2.1; the first is told to stop, so neither is queried again
        rec = Recorder(kiss={("a.example.org", 0)})
        targets = {"a.example.org": "192.0.2.1", "b.example.org": "192.0.2.1", "c.example.org": "192.0.2.2"}
        samples, rows, _ = run_capture(rec, targets, rounds=3)
        queried = [a for kind, a in rec.events if kind == "query"]
        self.assertEqual(queried, ["192.0.2.1", "192.0.2.2", "192.0.2.2", "192.0.2.2"])
        self.assertEqual([len(samples[n]) for n in targets], [1, 0, 3])
        self.assertEqual(len(rows.splitlines()), 4)

    def test_every_query_is_wait_then_query_then_sent(self):
        # Second review, P1: the send used to be stamped before the query ("wait, prewake, sent,
        # query"), so time lost inside the query before its packet left shortened the next gap.
        rec = Recorder()
        targets = {"a.example.org": "192.0.2.1", "c.example.org": "192.0.2.2"}
        run_capture(rec, targets, rounds=4, gateway="198.51.100.1", prewake_ms=50.0)
        self.assertEqual(len(rec.events), 4 * 2 * 4)
        for i in range(0, len(rec.events), 4):
            (w, a1), (p, _), (q, a2), (s, a3) = rec.events[i:i + 4]
            self.assertEqual((w, p, q, s), ("wait", "prewake", "query", "sent"))
            self.assertEqual(a1, a2); self.assertEqual(a2, a3)

    def test_without_a_prewake_the_order_still_holds(self):
        rec = Recorder()
        run_capture(rec, {"a.example.org": "192.0.2.1"}, rounds=3)
        self.assertEqual([k for k, _ in rec.events], ["wait", "query", "sent"] * 3)

    def test_a_query_that_raises_is_still_stamped(self):
        rec = Recorder()
        def broken(name, address, rnd, timeout, *, label=""):
            rec.events.append(("query", address))
            raise RuntimeError("after the packet may have left")
        with self.assertRaises(RuntimeError):
            run_capture(rec, {"a.example.org": "192.0.2.1"}, rounds=1, query_fn=broken)
        self.assertEqual([k for k, _ in rec.events], ["wait", "query", "sent"])

    def actual_sends(self, targets, *, rounds, period_s, stall, shuffle, pacer_of=None, timeout=1.5):
        """Run the real loop and real pacer on a fake clock; `stall(name, rnd)` is the time a query
        loses before its packet leaves. Returns name -> the times its packets left."""
        t, sends = FakeTime(), {n: [] for n in targets}
        def query(name, address, rnd, timeout, *, label=""):
            t.sleep(stall(name, rnd))
            sends[name].append(t.now)       # the packet leaves here
            t.sleep(0.02)                   # and the reply takes this long
            return Sample(server=name, ip=address, round=rnd, t1_ns=10**18, ok=False, error="timeout", schema=SCHEMA,
                          q1_ns=10**12)
        pacer = pacer_of(t) if pacer_of else Pacer(probe.PACER_SPACING_S, clock=t.clock, sleep=t.sleep)
        probe.capture(targets=targets, rounds=rounds, period_s=period_s, timeout=timeout, label="", prewake_ms=0.0,
                      gateway=None, query_fn=query, pacer=pacer, clock=t.clock, sleep=t.sleep, out=io.StringIO(),
                      cond=io.StringIO(), hop_out=None, snapshot_fn=dict, hop_fn=None, prewake_fn=None, qpc_fn=None,
                      shuffle=shuffle)
        return sends

    def test_a_stall_before_the_send_cannot_shorten_the_next_gap(self):
        # the reviewer's case: the first query loses 150 ms before sending; the gap was 3.950 s
        for stalled_round in range(4):
            with self.subTest(stalled_round=stalled_round):
                sends = self.actual_sends({"one.test": "192.0.2.1"}, rounds=5, period_s=4.0, shuffle=lambda o: None,
                                          stall=lambda name, rnd, k=stalled_round: 0.15 if rnd == k else 0.0)
                gaps = [b - a for a, b in zip(sends["one.test"], sends["one.test"][1:])]
                self.assertGreaterEqual(min(gaps), 4.0)
                self.assertLess(max(gaps), 4.4)     # control: the fix is not "wait much longer"

    def test_control_without_stalls_five_rounds_take_about_five_periods(self):
        sends = self.actual_sends({"one.test": "192.0.2.1"}, rounds=5, period_s=10.0, shuffle=lambda o: None,
                                  stall=lambda name, rnd: 0.0)
        gaps = [b - a for a, b in zip(sends["one.test"], sends["one.test"][1:])]
        self.assertEqual(len(sends["one.test"]), 5)
        self.assertTrue(all(abs(g - 10.0) < 0.2 for g in gaps), gaps)

    def test_a_reordered_round_cannot_bring_a_nist_host_under_256_s(self):
        # the reviewer's case: last in one round, first in the next, at the allowed 256 s period: 255.950 s
        targets = {"time-a.nist.gov": "192.0.2.1", "b.example.org": "192.0.2.2", "c.example.org": "192.0.2.3"}
        flips = iter(range(100))
        def shuffle(order):
            if next(flips) % 2 == 0:
                order.reverse()             # the NIST host last, then first, then last ...
        sends = self.actual_sends(targets, rounds=6, period_s=256.0, shuffle=shuffle, stall=lambda name, rnd: 0.0,
                                  pacer_of=lambda t: probe.nist_spacing(
                                      Pacer(probe.PACER_SPACING_S, clock=t.clock, sleep=t.sleep), targets))
        nist = [b - a for a, b in zip(sends["time-a.nist.gov"], sends["time-a.nist.gov"][1:])]
        self.assertEqual(len(sends["time-a.nist.gov"]), 6)
        self.assertGreaterEqual(min(nist), 256.0)
        self.assertLess(max(nist), 257.0)
        # control: the other operators keep the ordinary spacing and are not slowed to 256 s by the rule
        other = [b - a for a, b in zip(sends["c.example.org"], sends["c.example.org"][1:])]
        self.assertGreaterEqual(min(other), 4.1 - 1e-9)

    def test_the_plain_pacer_alone_would_let_that_through(self):
        # negative control for the test above: without the per-host rule the gap is under 256 s
        targets = {"time-a.nist.gov": "192.0.2.1", "b.example.org": "192.0.2.2", "c.example.org": "192.0.2.3"}
        flips = iter(range(100))
        def shuffle(order):
            if next(flips) % 2 == 0:
                order.reverse()
        sends = self.actual_sends(targets, rounds=4, period_s=256.0, shuffle=shuffle, stall=lambda name, rnd: 0.0,
                                  pacer_of=lambda t: Pacer(probe.PACER_SPACING_S, clock=t.clock, sleep=t.sleep))
        nist = [b - a for a, b in zip(sends["time-a.nist.gov"], sends["time-a.nist.gov"][1:])]
        self.assertLess(min(nist), 256.0)

    def test_build_pacer_has_no_way_to_relax_the_nist_spacing(self):
        pacer = probe.build_pacer({"time-a.nist.gov": "192.0.2.1", "x.example.org": "192.0.2.2",
                                   "alias.example.org": "192.0.2.1"})
        self.assertEqual((pacer.spacing_for("192.0.2.1"), pacer.spacing_for("192.0.2.2")), (256.0, 4.1))
        pacer.require("192.0.2.1", 1.0)                     # a smaller requirement changes nothing
        self.assertEqual(pacer.spacing_for("192.0.2.1"), 256.0)
        import inspect
        self.assertEqual(list(inspect.signature(probe.build_pacer).parameters), ["targets"])

    def test_real_pacer_keeps_4_1_s_between_sends_to_one_address(self):
        t, sends = FakeTime(), []
        pacer = Pacer(probe.PACER_SPACING_S, clock=t.clock, sleep=t.sleep)
        rec = Recorder()
        def query(name, address, rnd, timeout, *, label=""):
            sends.append(t.now)
            return rec.query(name, address, rnd, timeout, label=label)
        probe.capture(targets={"a.example.org": "192.0.2.1"}, rounds=5, period_s=1.0, timeout=1.0, label="",
                      prewake_ms=0.0, gateway=None, query_fn=query, pacer=pacer, clock=t.clock, sleep=t.sleep,
                      out=io.StringIO(), cond=io.StringIO(), hop_out=None, snapshot_fn=dict, hop_fn=None,
                      prewake_fn=None, qpc_fn=None, shuffle=lambda order: None)
        self.assertAlmostEqual(probe.PACER_SPACING_S, 4.1)
        self.assertGreaterEqual(min(b - a for a, b in zip(sends, sends[1:])), 4.1 - 1e-9)

    def test_conditions_are_recorded_at_start_and_end_and_hop_rows_written(self):
        rec, hop = Recorder(), io.StringIO()
        _, _, cond = run_capture(rec, {"a.example.org": "192.0.2.1"}, rounds=2, hop_out=hop, gateway="198.51.100.1")
        self.assertEqual(len(cond.splitlines()), 2)
        self.assertEqual([json.loads(r)["method"] for r in hop.getvalue().splitlines()], ["tcp:53", "tcp:53"])


class Manifest(unittest.TestCase):
    """I5 and I13: the manifest holds the run id and the pinned addresses, never the salt."""

    def test_manifest_has_run_id_and_pinned_addresses_and_no_salt(self):
        targets = {"time.example.org": "192.0.2.10", "ntp.example.net": "198.51.100.20"}
        args = dict(servers=list(targets), rounds=3, period=300.0, timeout=1.5, label="lab", hop=False,
                    prewake_ms=0.0, replay=None)
        with tempfile.TemporaryDirectory() as d:
            run_id, salt = probe.start_run(Path(d), time.gmtime(1_900_000_000), args=args, targets=targets,
                                           period_s=300.0, rounds=3, label="lab")
            text = (Path(d) / f"{run_id}.manifest.json").read_text(encoding="utf-8")
            self.assertTrue((Path(d) / f"{run_id}.jsonl").exists())
        manifest = json.loads(text)
        self.assertEqual((run_id, manifest["run_id"]), ("20300317T174640Z", "20300317T174640Z"))
        self.assertEqual(len(salt), 32)
        self.assertNotIn("salt", text)
        self.assertNotIn(salt, text)
        self.assertEqual(manifest["servers"], [{"server": n, "ip": ip} for n, ip in targets.items()])
        self.assertEqual(set(IPV4.findall(text)), set(targets.values()))
        self.assertEqual(MAC.findall(text), [])
        self.assertNotIn("notes", manifest)

    def test_the_manifest_names_the_capture_contract(self):
        # revision 2.2: brackets around the clock reads, the mark after the send, 256 s per NIST
        # address, and a completion record. A run says which contract it was captured under.
        m = probe.build_manifest(run_id="r", started_utc="s", args={}, period_s=300.0, rounds=1, targets={},
                                 label="", qpc_hz=1, python="3", code_sha256={})
        self.assertEqual((probe.CAPTURE_CONTRACT, m["capture_contract"]), (3, 3))

    def test_the_manifest_names_the_profile_the_capture_was_made_for(self):
        # third review: the profile is bound to the bundle before the first query
        kw = dict(run_id="r", started_utc="s", args={}, period_s=300.0, rounds=1, targets={}, label="", qpc_hz=1,
                  python="3", code_sha256={})
        self.assertNotIn("profile", probe.build_manifest(**kw))
        declared = dict(id="test/qpc", sha256="ab" * 32)
        self.assertEqual(probe.build_manifest(profile=declared, **kw)["profile"], declared)

    def test_a_capture_can_only_be_made_for_a_declared_qpc_profile(self):
        from utc_quorum import evidence
        from utc_quorum.acceptance import PROFILES
        qpc = dict(PROFILES["wht/utc-quorum-acceptance-v1"], timescale="qpc")
        for name, said in (("wht/utc-quorum-acceptance-v1", "is for the system timescale"), ("no/such", "is not a declared profile")):
            with self.subTest(profile=name), tempfile.TemporaryDirectory() as d, \
                    mock.patch("socket.getaddrinfo", side_effect=no_dns):
                code, shown = run_main(["--period", "300", "--profile", name, "time.example.org"], Path(d))
                self.assertEqual((code, list(Path(d).iterdir())), (2, []))
                self.assertIn(said, shown)
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(PROFILES, {"test/qpc": qpc}), \
                mock.patch("socket.getaddrinfo", return_value=[(2, 2, 17, "", ("192.0.2.10", 123))]), \
                mock.patch.object(probe, "capture", side_effect=lambda **kw: {n: [] for n in kw["targets"]}):
            code, _ = run_main(["--period", "300", "--rounds", "1", "--profile", "test/qpc", "time.example.org"], Path(d))
            [path] = (Path(d) / "runs").glob("*.manifest.json")
            manifest = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(manifest["profile"], dict(id="test/qpc", sha256=evidence.object_sha256(qpc)))

    def test_build_manifest_has_no_salt_key(self):
        m = probe.build_manifest(run_id="r", started_utc="s", args={}, period_s=300.0, rounds=1, targets={},
                                 label="", qpc_hz=1, python="3", code_sha256={})
        self.assertNotIn("salt", m)


def run_main(argv, root):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = probe.main(argv, root=root)
    return code, out.getvalue() + err.getvalue()


def no_dns(*a, **k):
    raise AssertionError("a DNS lookup was made")


class Refusals(unittest.TestCase):
    def test_nist_polled_faster_than_256_s_is_refused_before_lookup_or_files(self):
        # I6: the default command polls three NIST hosts every 10 s
        for argv in ([], ["--period", "60", "time.cloudflare.com", "time-a.nist.gov"]):
            with self.subTest(argv=argv), tempfile.TemporaryDirectory() as d, \
                    mock.patch("socket.getaddrinfo", side_effect=no_dns):
                code, shown = run_main(argv, Path(d))
                self.assertEqual(list(Path(d).iterdir()), [])
            self.assertEqual(code, 2)
            self.assertEqual(len(shown.strip().splitlines()), 1)
            self.assertTrue(shown.startswith("refused: NIST asks clients to poll no faster than once per 256 s; "))
            self.assertTrue(shown.strip().endswith("s (spec decision D7)"))

    def test_a_held_lock_refuses_the_capture(self):
        # I7
        with tempfile.TemporaryDirectory() as d, mock.patch("socket.getaddrinfo", side_effect=no_dns):
            (Path(d) / "runs").mkdir()
            (Path(d) / "runs" / "probe.lock").write_text("", encoding="utf-8")
            code, shown = run_main(["--period", "300", "time.example.org"], Path(d))
            self.assertEqual(sorted(p.name for p in (Path(d) / "runs").iterdir()), ["probe.lock"])
        self.assertEqual(code, 2)
        self.assertEqual(shown.strip(), "another capture is running, or one ended without cleaning up: "
                                        "remove runs\\probe.lock if no capture is running")

    def test_lock_is_exclusive_and_released(self):
        with tempfile.TemporaryDirectory() as d:
            lock = probe.acquire_lock(Path(d))
            with self.assertRaises(FileExistsError):
                probe.acquire_lock(Path(d))
            probe.release_lock(lock)
            self.assertFalse(lock.exists())

    def test_a_capture_holds_the_lock_paces_at_4_1_s_and_removes_the_lock(self):
        seen = {}
        def fake_capture(**kw):
            seen.update(kw, locked=(Path(d) / "runs" / "probe.lock").exists())
            return {n: [] for n in kw["targets"]}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch("socket.getaddrinfo", return_value=[(2, 2, 17, "", ("192.0.2.10", 123))]), \
                mock.patch.object(probe, "capture", side_effect=fake_capture), \
                mock.patch.object(probe, "default_gateway", side_effect=AssertionError("no gateway lookup")):
            code, _ = run_main(["--period", "300", "--rounds", "1", "time.example.org"], Path(d))
            files = sorted(p.name for p in (Path(d) / "runs").iterdir())
            manifest = next((Path(d) / "runs").glob("*.manifest.json")).read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertTrue(seen["locked"])
        self.assertNotIn("probe.lock", files)                       # removed in the finally
        self.assertAlmostEqual(seen["pacer"].min_spacing_s, 4.1)
        salt = seen["snapshot_fn"].args[0]                          # given to the snapshots, in memory only
        self.assertNotIn(salt, manifest)
        self.assertEqual(seen["targets"], {"time.example.org": "192.0.2.10"})

    def test_a_finished_capture_writes_a_completion_record_for_its_bytes(self):
        import hashlib
        def fake_capture(**kw):
            kw["out"].write('{"row": 1}\n{"row": 2}\n')
            kw["cond"].write('{"state": "connected"}\n')
            kw["round_clock"].update(first_ns=100, last_ns=300000000100, end_ns=600000000100)
            return {n: [Sample(server=n, ip="192.0.2.10", round=r, t1_ns=1, ok=False) for r in range(2)]
                    for n in kw["targets"]}
        with tempfile.TemporaryDirectory() as d, \
                mock.patch("socket.getaddrinfo", return_value=[(2, 2, 17, "", ("192.0.2.10", 123))]), \
                mock.patch.object(probe, "capture", side_effect=fake_capture):
            code, _ = run_main(["--period", "300", "--rounds", "2", "time.example.org"], Path(d))
            runs = Path(d) / "runs"
            [record_path] = runs.glob("*.complete.json")
            record = json.loads(record_path.read_text(encoding="utf-8"))
            run_id = record_path.name.removesuffix(".complete.json")
            run_sha = hashlib.sha256((runs / f"{run_id}.jsonl").read_bytes()).hexdigest()
            cond_sha = hashlib.sha256((runs / f"{run_id}.conditions.jsonl").read_bytes()).hexdigest()
            manifest_bytes = (runs / f"{run_id}.manifest.json").read_bytes()
        self.assertEqual(code, 0)
        self.assertEqual(record.pop("manifest_sha256"), hashlib.sha256(manifest_bytes).hexdigest())   # third review
        self.assertEqual(record.pop("round_clock"), dict(first_ns=100, last_ns=300000000100, end_ns=600000000100))
        self.assertEqual(record, dict(schema="wht/ntp-run-complete-v1", run_id=run_id, rounds_completed=2, rows=2,
                                      run_sha256=run_sha, conditions_sha256=cond_sha))

    def test_the_manifest_capture_writes_is_one_analysis_reads(self):
        from utc_quorum import evidence
        self.assertEqual(probe.MANIFEST_SCHEMA, evidence.MANIFEST_SCHEMA)
        self.assertIn(probe.CAPTURE_CONTRACT, evidence.CAPTURE_CONTRACTS)

    def test_an_interrupted_capture_writes_no_completion_record(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch("socket.getaddrinfo", return_value=[(2, 2, 17, "", ("192.0.2.10", 123))]), \
                mock.patch.object(probe, "capture", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                run_main(["--period", "300", "--rounds", "2", "time.example.org"], Path(d))
            self.assertEqual(list((Path(d) / "runs").glob("*.complete.json")), [])
            self.assertEqual(len(list((Path(d) / "runs").glob("*.manifest.json"))), 1)   # the declaration survives

    def test_the_lock_is_removed_when_the_capture_fails(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch("socket.getaddrinfo", return_value=[(2, 2, 17, "", ("192.0.2.10", 123))]), \
                mock.patch.object(probe, "capture", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                run_main(["--period", "300", "--rounds", "1", "time.example.org"], Path(d))
            self.assertFalse((Path(d) / "runs" / "probe.lock").exists())


class Replay(unittest.TestCase):
    def test_replay_of_a_file_with_defects_prints_them_and_exits_2(self):
        # I9
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            good = dict(server="a.nist.gov", ip="192.0.2.1", round=0, t1_ns=10**18, ok=False)
            p.write_text("not json\n" + json.dumps(good) + "\n", encoding="utf-8")
            code, shown = run_main(["--replay", str(p)], Path(d))
            self.assertFalse((Path(d) / "runs").exists())
        self.assertEqual(code, 2)
        self.assertIn("defect: line 1: malformed line", shown)
        self.assertNotIn("quorum", shown)

    def test_replay_of_a_clean_file_summarizes_and_exits_0(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            good = dict(server="a.nist.gov", ip="192.0.2.1", round=0, t1_ns=10**18, ok=False)
            p.write_text(json.dumps(good) + "\n", encoding="utf-8")
            code, shown = run_main(["--replay", str(p)], Path(d))
        self.assertEqual(code, 0)
        self.assertIn("quorum: declined", shown)

    def rows(self, addresses):
        return "".join(json.dumps(dict(server=name, ip=ip, round=r, t1_ns=10**18 + r * 10**10 + i * 10**8, ok=True,
                                       error="", stratum=1, leap=0, refid="X", root_delay_s=0.0, root_disp_s=0.0,
                                       offset_s=i * 0.0002, delay_s=0.01)) + "\n"
                       for r in range(6) for i, (name, ip) in enumerate(addresses.items()))

    def test_replay_does_not_let_three_names_at_one_address_form_a_quorum(self):
        names = ("a.nist.gov", "b.navy.mil", "c.apple.com")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.jsonl"
            p.write_text(self.rows(dict.fromkeys(names, "192.0.2.1")), encoding="utf-8")
            code, shown = run_main(["--replay", str(p)], Path(d))
            self.assertEqual(code, 0)
            self.assertIn("quorum: declined", shown)
            self.assertIn("excluded from voting: a.nist.gov (address also reached under another operator's name)", shown)
            # control: the same rows at three addresses do form one
            p.write_text(self.rows({n: f"192.0.2.{i + 1}" for i, n in enumerate(names)}), encoding="utf-8")
            code, shown = run_main(["--replay", str(p)], Path(d))
        self.assertIn("quorum of 3", shown)
        self.assertNotIn("excluded from voting", shown)


if __name__ == "__main__":
    unittest.main()
