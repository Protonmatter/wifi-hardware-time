"""Second review, P2: the rate baseline is per host, and the two clock reads are bracketed."""
import socket
import unittest
from unittest import mock

from utc_quorum import exchange
from utc_quorum.clockmodel import operator_rate
from utc_quorum.conditions import clock_steps
from utc_quorum.exchange import SCHEMA, Sample, build_request, query, to_ntp

S, MS, O0 = 10**9, 10**6, 10**18


def line(rate, xs, bias=0, step_at=None, step=0):
    return [(x, O0 + round(rate * x) + bias + (step if step_at is not None and x >= step_at else 0)) for x in xs]


class Baseline(unittest.TestCase):
    """A slope pooled within hosts has only the baseline each host has. The check used to take
    the span over all of an operator's hosts together."""
    GOOD = {"navy.mil": {"b.navy.mil": line(20e-6, (0, 60 * S, 125 * S))},
            "apple.com": {"c.apple.com": line(20e-6, (0, 60 * S, 125 * S))}}

    def test_two_hosts_with_5_s_baselines_120_s_apart_give_no_slope(self):
        # each host: two points 5 s apart with a common 1.8 ms shift, a 360 ppm "rate"; together they span 125 s
        short = {"a.nist.gov": [(0, O0), (5 * S, O0 + 1_800_000)],
                 "b.nist.gov": [(120 * S, O0), (125 * S, O0 + 1_800_000)]}
        self.assertIsNone(operator_rate(dict(self.GOOD, **{"nist.gov": short})))

    def test_control_two_hosts_each_with_a_long_baseline_give_one(self):
        long = {"a.nist.gov": line(30e-6, (0, 60 * S, 125 * S)), "b.nist.gov": line(30e-6, (0, 125 * S), bias=400_000)}
        rate, err = operator_rate(dict(self.GOOD, **{"nist.gov": long}))
        self.assertAlmostEqual(rate, 20e-6, places=9)
        self.assertAlmostEqual(err, 10e-6, places=9)

    def test_a_short_baseline_host_adds_nothing_to_its_operators_slope(self):
        # b.nist.gov's two points 5 s apart would pull the pooled slope; it is left out, the long host stands
        mixed = {"a.nist.gov": line(20e-6, (0, 60 * S, 125 * S)), "b.nist.gov": [(60 * S, O0), (65 * S, O0 + 18_000_000)]}
        rate, err = operator_rate(dict(self.GOOD, **{"nist.gov": mixed}))
        self.assertAlmostEqual(rate, 20e-6, places=9)
        self.assertEqual(err, 1e-6)

    def test_two_points_120_s_apart_on_one_host_are_still_too_few(self):
        two = {"a.nist.gov": line(20e-6, (0, 125 * S))}
        self.assertIsNone(operator_rate(dict(self.GOOD, **{"nist.gov": two})))


def smp(q1, *, offset=1000 * S, delay=10 * MS, w1=-1, w4=-1, pause1=0, pause4=0, step=0, ok=True, rnd=0):
    """An exchange read on a clock pair `offset` apart. `pause1` is time lost between the wall
    read and the counter read before the send (the wall time is that much stale); `pause4`
    between the counter read and the wall read after the reply; `step` moves the wall clock
    during the exchange."""
    return Sample(server="x.test", ip="192.0.2.1", round=rnd, ok=ok, schema=SCHEMA, q1_ns=q1, q4_ns=q1 + delay,
                  t1_ns=q1 + offset - pause1, t4_ns=q1 + delay + offset + pause4 + step, wq1_ns=w1, wq4_ns=w4)


class Bracket(unittest.TestCase):
    def test_the_two_clock_reads_are_bracketed_by_counter_reads(self):
        counter = iter([100, 130, 1_000, 1_040, 5_000_000, 5_000_700])    # early pair, then qa q1 ... q4 qb
        wall = iter([10**18, 10**18 + 1_000, 10**18 + 5_000_500])
        sock = mock.MagicMock()
        def recv(_):
            t2 = 10**18 + 2_000_000
            _, origin = build_request(10**18 + 1_000)
            import struct
            raw = bytearray(48); raw[:2] = bytes([0x24, 1])
            struct.pack_into("!8I", raw, 16, *to_ntp(t2), *origin, *to_ntp(t2), *to_ntp(t2 + 1_000))
            return bytes(raw)
        sock.recv.side_effect = recv
        with mock.patch.object(exchange, "qpc_ns", side_effect=lambda: next(counter)), \
                mock.patch.object(exchange, "wall_ns", side_effect=lambda: next(wall)), \
                mock.patch.object(socket, "socket", return_value=sock):
            s = query("x.test", "192.0.2.1", 0, 1.0)
        self.assertTrue(s.ok, s.error)
        self.assertEqual((s.q1_ns, s.q4_ns, s.wq1_ns, s.wq4_ns), (1_040, 5_000_000, 40, 700))
        self.assertEqual((s.t1_ns, s.t4_ns), (10**18 + 1_000, 10**18 + 5_000_500))

    def test_a_failed_query_carries_the_bracket_of_its_attempt_stamp(self):
        counter = iter([100, 130])
        with mock.patch.object(exchange, "qpc_ns", side_effect=lambda: next(counter)), \
                mock.patch.object(exchange, "wall_ns", return_value=10**18), \
                mock.patch.object(socket.socket, "connect", side_effect=OSError("unreachable")):
            s = query("x.test", "192.0.2.1", 0, 0.1)
        self.assertEqual((s.ok, s.q1_ns, s.wq1_ns, s.wq4_ns), (False, 130, 30, -1))

    def test_rows_without_a_bracket_are_judged_as_before(self):
        self.assertEqual(clock_steps([smp(10 * S), smp(20 * S, rnd=1)]), [])
        self.assertEqual(clock_steps([smp(10 * S), smp(20 * S, offset=1000 * S + 8 * MS, rnd=1)]), [(20 * S, "clock_step")])
        self.assertEqual(clock_steps([smp(10 * S, step=8 * MS)]), [(10 * S, "clock_step")])

    def test_a_pause_between_the_reads_is_not_a_clock_step(self):
        # 3 ms lost before the send and 3 ms after the reply: the wall clock seems 6 ms fast, and did not move
        paused = smp(20 * S, pause1=3 * MS, pause4=3 * MS, w1=3 * MS + 200, w4=3 * MS + 200, rnd=1)
        unbracketed = smp(20 * S, pause1=3 * MS, pause4=3 * MS, rnd=1)
        self.assertEqual(clock_steps([smp(10 * S, w1=200, w4=200), paused]), [])
        self.assertEqual(clock_steps([smp(10 * S), unbracketed]), [(20 * S, "clock_step")])   # what it looked like before

    def test_control_a_real_step_is_still_found_with_brackets(self):
        tight = dict(w1=200, w4=200)
        self.assertEqual(clock_steps([smp(10 * S, **tight), smp(20 * S, offset=1000 * S + 8 * MS, rnd=1, **tight)]),
                         [(20 * S, "clock_step")])
        self.assertEqual(clock_steps([smp(10 * S, step=8 * MS, **tight)]), [(10 * S, "clock_step")])
        # and inside an exchange whose reads were each 3 ms apart: 8 ms more than the pauses explain
        self.assertEqual(clock_steps([smp(10 * S, step=8 * MS, pause1=3 * MS, pause4=3 * MS, w1=3 * MS, w4=3 * MS)]),
                         [(10 * S, "clock_step")])

    def test_a_long_stall_is_reported_as_one_and_is_no_reference_for_its_neighbours(self):
        tight = dict(w1=200, w4=200)
        stalled = smp(20 * S, pause1=20 * MS, w1=20 * MS + 200, w4=200, rnd=1)
        self.assertEqual(clock_steps([smp(10 * S, **tight), stalled, smp(30 * S, rnd=2, **tight)]), [(20 * S, "read_stall")])
        # a 15 ms step hidden in the stalled exchange is found at the next tight one, against the last tight one
        after = smp(30 * S, offset=1000 * S + 15 * MS, rnd=2, **tight)
        self.assertEqual(clock_steps([smp(10 * S, **tight), stalled, after]), [(20 * S, "read_stall"), (30 * S, "clock_step")])

    def test_loader_accepts_and_checks_the_bracket_fields(self):
        import dataclasses, json, tempfile
        from pathlib import Path
        from utc_quorum.exchange import defects, load_run
        good = Sample(server="x.test", ip="192.0.2.1", round=0, t1_ns=O0, ok=True, stratum=1, t2_ns=O0 + 6 * MS,
                      t3_ns=O0 + 7 * MS, t4_ns=O0 + 11 * MS, q1_ns=10**12, q4_ns=10**12 + 11 * MS, wq1_ns=40, wq4_ns=700,
                      offset_s=0.001, delay_s=0.010)
        def load(row):
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "r.jsonl"; p.write_text(json.dumps(row) + "\n", encoding="utf-8")
                return load_run(p)
        row = dataclasses.asdict(good)
        samples, warnings = load(row)
        self.assertEqual((samples[0].wq1_ns, samples[0].wq4_ns, warnings), (40, 700, []))
        old = {k: v for k, v in row.items() if not k.startswith("wq")}
        samples, warnings = load(old)
        self.assertEqual((samples[0].wq1_ns, samples[0].wq4_ns, warnings), (-1, -1, []))
        self.assertEqual(defects(load(dict(row, wq1_ns=1.5))[1]), ["defect: line 1: wq1_ns is not an integer"])
        self.assertEqual(defects(load(dict(row, wq4_ns=-2))[1]), ["defect: line 1: wq4_ns is below -1"])


if __name__ == "__main__":
    unittest.main()
