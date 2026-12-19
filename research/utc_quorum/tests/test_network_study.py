"""Schedule, identity, delay and reference tests. No real queries."""

from dataclasses import replace
from unittest.mock import patch
import unittest

from verification import network_study as n
from utc_quorum.windows import WindowResult


class Network(unittest.TestCase):
    def test_transport_budget(self):
        from utc_quorum.estimate import allowance_ns

        self.assertEqual(allowance_ns(0, n.SYNTHETIC_ROOT), 21_000)
        self.assertEqual(n.sustained(4_100_000_000, 0)["transport_ns"], 615000)
        self.assertEqual(n.sustained(256_000_000_000, 0)["transport_ns"], 38_400_000)
        self.assertEqual(
            n.sustained(4_100_000_000, 1)["minimum_window_ns"], 12300000003
        )
        # The two independent ceilings add 1 ns at the continuous limit.
        self.assertEqual(n.diameter(3_000_000_000, 20_000, 158_000), 800_001)
        self.assertEqual(n.ceiling(3_000_000_000, 20_000), 157999)
        self.assertIsNone(n.ceiling(4_000_000_000, 0))
        for dt in (0, 1, 1000, 2_800_000_000):
            d = n.ceiling(dt, 20000)
            self.assertLessEqual(n.diameter(dt, 20000, d), 800000)
            self.assertGreater(n.diameter(dt, 20000, d + 1), 800000)
        for x in (-1, True, 3.5):
            with self.assertRaises(ValueError):
                n.diameter(x, 0, 1)

    def test_close_and_split_outer_radius(self):
        w = WindowResult(
            5,
            100,
            "qpc",
            True,
            False,
            "",
            members=["a", "b", "c"],
            o_ns=0,
            bound_lo_ns=1000,
            bound_hi_ns=400000,
            bound_pieces=2,
        )
        self.assertEqual(n.assess(w, False, 60), ("eligible", 400000, 3400000))
        self.assertEqual(
            n.assess(replace(w, members=["a", "b"]), False, 60)[0], "too_few_agree"
        )
        for flag, state in (
            (dict(acquiring=True), "acquiring"),
            (dict(invalidated="x"), "invalid"),
            (dict(formed=False), "unformed"),
        ):
            self.assertEqual(n.assess(replace(w, **flag), False, 60)[0], state)
        self.assertEqual(
            n.assess(replace(w, reacquiring=True), False, 60)[0], "eligible"
        )
        self.assertEqual(n.assess(w, True, 60)[0], "link_unknown")

    def test_replay_real_loop_no_sockets(self):
        with (
            patch("socket.socket", side_effect=AssertionError),
            patch("socket.getaddrinfo", side_effect=AssertionError),
        ):
            s = n.simulate(n.Case("baseline", 10))
            self.assertEqual((s["complete"], s["judged"], s["agreed"]), (59, 54, 54))
            self.assertEqual(s["at_midpoint"], 0)
            self.assertEqual(s["at_close"], 0)
            self.assertGreater(
                n.simulate(n.Case("align", 10, mode="center"))["at_midpoint"], 0
            )
            self.assertEqual(n.simulate(n.Case("sparse", 60))["formed"], 0)

    def test_spacing_holds_across_return_timeout_alias_and_silence(self):
        timeout = n.simulate(n.Case("timeout", 10, mode="timeout"))
        self.assertEqual(timeout["usable_by_judged_window"], {"24": 53, "23": 1})
        alias = n.simulate(n.Case("same", 10, mode="same_operator"))
        self.assertEqual(alias["max_voters"], 3)
        silenced = n.simulate(n.Case("silenced", 10, mode="alias_kiss"))
        self.assertEqual(silenced["failures"], 1)
        self.assertIn(silenced["attempts"], (793, 794))
        for mode in ("alias", "timeout", "kiss"):
            s = n.simulate(n.Case(mode, 4, mode=mode, rounds=50))
            self.assertGreaterEqual(s["min_after_return_ns"], 4100000000)
            if mode == "alias":
                self.assertGreaterEqual(s["excluded"], 2)
                self.assertEqual(s["formed"], 0)
            else:
                self.assertEqual(s["failures"], 1)
                if mode == "kiss":
                    self.assertLess(s["attempts"], 200)
        with self.assertRaises(ValueError):
            n.simulate(n.Case("too_fast", 3))
        with self.assertRaises(ValueError):
            n.simulate(n.Case("too_fast", 255, mode="nist"))
        slow = n.simulate(n.Case("slow", 256, 768, "nist", rounds=30))
        self.assertGreaterEqual(slow["min_special_ns"], 256000000000)
