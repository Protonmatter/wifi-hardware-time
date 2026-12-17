"""Deterministic tests for independent tracks and time alignment."""

from __future__ import annotations
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest

from clock_observer.capture import Record, capture, read
from clock_observer.model import Model, NS
from clock_observer.station import Station, Tsf, settle_at
from clock_observer.joint import combine, load_ntp, local_at
from tests.test_clock_observer import row
from utc_quorum.windows import WindowResult


def markers():
    return {
        "ntp": {"sha256": "a" * 64, "observed_ns": 3 * NS},
        "tsf": {"sha256": "b" * 64, "observed_ns": 4 * NS},
    }


def fixture(broken=False):
    model = Model()
    rows = [row(i, 6_000_000 if broken and i >= 20 else 0) for i in range(161)]
    rec = Record(
        {"id": "example", "qpc_hz": 10**7, "watch": ["ntp", "tsf"]},
        {"start_ns": NS - 1000, "end_ns": 42 * NS, "origins": markers()},
        rows,
        [model.push(r) for r in rows],
    )
    net = WindowResult(
        index=0,
        x_ns=10 * NS + 50_000_000,
        timescale="qpc",
        formed=True,
        acquiring=False,
        invalidated="",
        members=["a", "b", "c"],
        o_ns=1_800_000_000 * NS,
        bound_lo_ns=1_800_000_000 * NS - 4000,
        bound_hi_ns=1_800_000_000 * NS + 5000,
        span_s=0.0003,
        rate=1e-6,
    )
    station = Station(
        10**7,
        2 * 10**7,
        38 * 10**7,
        "b" * 64,
        tuple(Tsf(i, i * 10**6, i * 10**7, i * 10**7 + 1000, i * 10**7 + 3000) for i in range(3, 38)),
        {},
        {},
    )
    from clock_observer.joint import Network

    ntp = Network(10**7, 2 * NS, 35 * NS, "a" * 64, 10, [net], set(), {})
    return rec, ntp, station


def fake_settle(event, samples, now, hz, **options):
    before = max((s for s in samples if s.upper_qpc + 1 <= event), key=lambda s: s.sequence)
    after = min((s for s in samples if s.lower_qpc > event), key=lambda s: s.sequence)
    return SimpleNamespace(
        state="settled",
        low_us=event // 10 - 50,
        high_us=event // 10 + 50,
        earlier_sequence=before.sequence,
        later_sequence=after.sequence,
        settled_at_qpc=max(before.available_qpc, after.available_qpc),
    )


class Joint(unittest.TestCase):
    def test_report_receipt_must_be_unambiguous(self):
        from clock_observer.station import receipt_index

        group = [
            dict(kind="report", raw_timestamp=100, received_qpc=110),
            dict(kind="soc_timer", raw_timestamp=101, received_qpc=111),
            dict(kind="delay", raw_timestamp=102, received_qpc=112),
        ]
        self.assertEqual(receipt_index(group), {100: 110})
        for malformed in (
            group[:-1],
            group + group,
            group[::-1],
            [dict(group[0], received_qpc=99), *group[1:]],
        ):
            with self.assertRaises(ValueError):
                receipt_index(malformed)

    def test_no_claim_when_station_started_inside_a_window(self):
        rec, net, track = fixture()
        late = replace(track, first=7 * track.hz, samples=tuple(s for s in track.samples if s.sequence >= 7))
        self.assertEqual(combine(rec, net, late, fake_settle)["joint_windows"], 0)

    def test_off_grid_and_incomplete_brackets_do_not_settle(self):
        _, _, track = fixture()
        self.assertEqual(settle_at(track, 10 * NS + 1, fake_settle)["state"], "off_counter_grid")
        self.assertNotEqual(settle_at(track, 2 * NS, fake_settle)["state"], "settled")
        self.assertNotEqual(settle_at(track, 38 * NS, fake_settle)["state"], "settled")

    def test_station_digest_is_bound_to_live_witness(self):
        import json

        class Fake:
            hz = 10**7
            t = NS - 100

            def now(self):
                return self.t

            def sleep(self, delay):
                self.t += delay

            def sample(self, i, k):
                if i == 1:
                    (folder / "sampler-session-start.json").write_bytes(b'{"session_id":"tsf"}')
                self.t = row(i).available
                return row(i)

        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            capture(folder / "observer", Fake(), seconds=1, reads=1, watch={"tsf": folder})
            record = read(folder / "observer")
            self.assertIn("tsf", record.complete["origins"])
            record.complete["origins"]["tsf"]["sha256"] = "0" * 64
            (folder / "observer" / "complete.json").write_bytes(json.dumps(record.complete).encode())
            with self.assertRaises(ValueError):
                read(folder / "observer")

    def test_common_instant_and_no_effect_on_utc(self):
        rec, net, station = fixture()
        frozen = repr(net.windows)
        v = combine(rec, net, station, fake_settle)
        self.assertEqual(v["joint_windows"], 1)
        x = v["windows"][0]
        self.assertGreater(x["station"]["available_ns"], x["qpc_ns"])
        self.assertEqual((x["station"]["low_ns"], x["station"]["high_ns"]), (-50000, 50000))
        self.assertEqual(x["local"]["residual_fs"], 0)
        self.assertEqual(x["network"]["bound_hi_ns"], net.windows[0].bound_hi_ns)
        bad, _, _ = fixture(True)
        altered = combine(bad, net, station, fake_settle)
        self.assertEqual(altered["joint_windows"], 0)
        self.assertEqual(altered["windows"][0]["network"], x["network"])
        self.assertEqual(repr(net.windows), frozen)
        self.assertFalse(v["campaign_pass"])

    def test_reject_unwitnessed_epoch_and_counter_mismatch(self):
        rec, network, station = fixture()
        for t in [
            replace(station, hz=9_999_999),
            replace(station, marker="x" * 64),
            replace(station, first=0),
            replace(station, end=10**15),
        ]:
            with self.assertRaises(ValueError):
                combine(rec, network, t, fake_settle)
        with self.assertRaises(ValueError):
            combine(rec, replace(network, marker="c" * 64), station, fake_settle)
        rec.complete["origins"].clear()
        with self.assertRaises(ValueError):
            combine(rec, network, station, fake_settle)

    def test_late_or_missing_tsf_is_not_retimed(self):
        _, network, track = fixture()
        q = network.windows[0].x_ns
        delayed = replace(track, samples=tuple(replace(s, available_qpc=38 * 10**7) for s in track.samples))
        self.assertNotEqual(settle_at(delayed, q, fake_settle)["state"], "settled")
        hole = replace(track, samples=tuple(s for s in track.samples if s.sequence != 11))
        self.assertNotEqual(settle_at(hole, q, fake_settle)["state"], "settled")

    def test_observations_cannot_leak_across_reset_or_end(self):
        record, net, station = fixture(True)
        self.assertIsNone(local_at(record, 50 * NS))
        self.assertIsNone(local_at(record, 5 * NS + 990_000_000))
        self.assertIsNotNone(local_at(record, 6 * NS + 10_000_000))
        self.assertEqual(combine(record, replace(net, unknown={0}), station, fake_settle)["joint_windows"], 0)

    def test_live_markers_only(self):
        class Fake:
            hz = 10**7
            t = NS - 100

            def now(self):
                return self.t

            def sleep(self, delay):
                self.t += delay

            def sample(self, slot, k):
                if slot == 2:
                    (folder / "new.manifest.json").write_bytes(b'{"run_id":"new"}')
                self.t = row(slot).available
                return row(slot)

        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "prior.manifest.json").write_bytes(b'{"run_id":"old"}')
            capture(folder / "current", Fake(), seconds=1, reads=1, watch={"ntp": folder, "tsf": folder})
            o = read(folder / "current")
            self.assertEqual(set(o.complete["origins"]), {"ntp"})

    def test_ntp_reader_requires_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "empty.jsonl"
            p.write_bytes(b"{}")
            with self.assertRaises((ValueError, OSError)):
                load_ntp(p, 60)


def simulated_session(base: Path, adjusted: int = 10_000_000, *, rounds: int = 8):
    """Real local capture, NTP admission and UTC evaluator, synthetic producer inputs."""
    import json
    from dataclasses import asdict
    from clock_observer.capture import sha
    from tests.test_endpoint_bound import exchange
    from tests.test_qualification import HOSTS, manifest_for, snaps_for
    from utc_quorum.evidence import completion_record

    raw = base / "demo.jsonl"
    mf = base / "demo.manifest.json"
    start = base / "sampler-session-start.json"
    cond = base / "demo.conditions.jsonl"
    end_s = 3 + rounds * 10
    network_rows = [
        replace(exchange(host, r, (3 + 10 * r) * NS + i * 100_000_000, 10_000_000), wq1_ns=500, wq4_ns=500)
        for r in range(rounds)
        for i, host in enumerate(HOSTS[:3])
    ]

    class Demo:
        hz = 10**7
        t = NS - 100

        def now(self):
            return self.t

        def sleep(self, amount):
            self.t += amount

        def sample(self, slot, n):
            if slot == 6:
                start.write_bytes(b'{"session_id":"demo-radio"}')
            if slot == 8:
                manifest = manifest_for(network_rows, run_id="demo", started_utc="2027-01-15T08:00:02Z")
                mf.write_bytes(json.dumps(manifest).encode())
            if slot == (end_s - 1) * 4:
                raw.write_bytes(b"".join(json.dumps(asdict(r)).encode() + b"\n" for r in network_rows))
                cond.write_bytes(b"".join(json.dumps(s).encode() + b"\n" for s in snaps_for(network_rows)))
                done = completion_record(
                    run_id="demo",
                    rounds_completed=rounds,
                    rows=len(network_rows),
                    run_path=raw,
                    conditions_path=cond,
                    manifest_path=mf,
                    round_clock=dict(first_ns=3 * NS, last_ns=(end_s - 10) * NS, end_ns=end_s * NS),
                )
                (base / "demo.complete.json").write_bytes(json.dumps(done).encode())
            obs = row(slot, adjusted=adjusted)
            self.t = obs.available
            return obs

    capture(base / "local", Demo(), seconds=end_s + 2, reads=1, watch={"ntp": base, "tsf": base})
    station = Station(
        10**7,
        2 * 10**7,
        (end_s + 1) * 10**7,
        sha(start.read_bytes()),
        tuple(Tsf(i, i * 10**6, i * 10**7, i * 10**7 + 1000, i * 10**7 + 3000)
              for i in range(3, end_s + 1)),
        {},
        {},
    )
    return read(base / "local"), load_ntp(raw, 60), station


class EndToEnd(unittest.TestCase):
    def test_only_local_lane_changes_and_all_four_are_present(self):
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            a = combine(*simulated_session(Path(d1)), fake_settle)
            b = combine(*simulated_session(Path(d2), 10_000_010), fake_settle)
            self.assertEqual((a["joint_windows"], a["post_acquisition_joint"]), (1, 0))
            self.assertEqual(b["joint_windows"], 1)
            x, y = a["windows"][0], b["windows"][0]
            self.assertEqual(x["network"], y["network"])
            self.assertEqual(x["station"], y["station"])
            self.assertNotEqual(x["local"]["predicted_fs"], y["local"]["predicted_fs"])
            self.assertLess(x["local"]["prior_available_ns"], x["qpc_ns"])
            self.assertGreater(x["local"]["observed_available_ns"], x["qpc_ns"])
            self.assertIsNone(a["utc_accuracy_ns"])
