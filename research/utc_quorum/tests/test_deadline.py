"""Arrival order and terminal decisions for fixed station events."""

from dataclasses import replace
import unittest
from clock_observer.deadline import run, Pending
from clock_observer.inverse import Epoch, Event
from clock_observer.station import Tsf

H = 1_000_000
T = Epoch(H, 0, 10 * H)
A = Tsf(1, H, H, H + 200, H + 300)
E = Event(1_950_000, 1_960_000, 2)
B = Tsf(3, 2 * H, 2 * H, 2 * H + 200, 2_210_000)


class Deadline(unittest.TestCase):
    def test_late_prior_requires_known_successor_compatibility(self):
        a = replace(A, available_qpc=1300000)
        e = Event(1100000, 1100010, 2)
        for at in (1220000, 1300000):
            b = Tsf(3, 1100020, 1100020, 1100022, at)
            self.assertEqual(run(T, e, (a, b), 500, 250).state, "timeout")
            conflict = Tsf(3, 1300000, 1200000, 1200200, at)
            self.assertEqual(run(T, e, (a, conflict), 500, 250).state, "timeout")
        later = replace(b, available_qpc=1300001)
        self.assertEqual(run(T, e, (later, a), 500, 250).state, "delayed_prior")

    def test_last_tick_and_one_later(self):
        accepted = run(T, E, (A, B), 500, 250)
        self.assertEqual(accepted.state, "settled")
        self.assertEqual(accepted.at, E.receipt + 250_000)
        self.assertEqual(
            run(
                T, E, (A, replace(B, available_qpc=B.available_qpc + 1)), 500, 250
            ).state,
            "timeout",
        )
        self.assertEqual(run(T, E, (A, B), 250, 250).state, "timeout")
        self.assertEqual(run(T, E, (A,), 500, 250).state, "timeout")

    def test_initial_success_is_terminal(self):
        e = replace(E, tsf_us=1_100_000, receipt=1_110_000)
        q = Pending(H, 0, e, 3000, 3000)
        result = q.tick(e.receipt, (A,))
        self.assertEqual(result.state, "immediate")
        self.assertIs(result, q.tick(B.available_qpc, (replace(B, tsf_us=0),)))
        self.assertEqual(result, run(T, e, (A,), 3000, 3000))
        self.assertEqual(result, run(T, e, (B, A), 3000, 3000))

    def test_duplicate_or_leaked_support(self):
        for support in ((B,), (A, A), (replace(A, sequence=2),)):
            with self.assertRaises(ValueError):
                Pending(H, 0, E, 500, 250).tick(E.receipt, support)

    def test_out_of_order_and_end(self):
        self.assertEqual(
            run(T, E, (replace(A, available_qpc=B.available_qpc), B), 500, 250).state,
            "settled",
        )
        self.assertEqual(run(T, E, (B,), 500, 250).state, "timeout")
        self.assertEqual(
            run(replace(T, end=E.receipt + 1), E, (A, B), 500, 250).state, "stream_end"
        )
        with self.assertRaises(ValueError):
            Pending(H, 0, E, 50, 51)
