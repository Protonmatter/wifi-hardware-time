"""Prefix invariance, wire errors, arithmetic limits and native parity."""

from __future__ import annotations
from contextlib import ExitStack
from dataclasses import replace
import random
import subprocess
import sys
import unittest

from clock_observer import arrival_screen as a
from verification import transition_study as ts


def cmd(t, iface=0):
    return a.Record(a.COMMAND, t, t, iface, 4)


def group(at, t=100, s=80, recv=None, iface=0):
    rt = at if recv is None else recv
    return [
        a.Record(a.REPORT, at, rt, iface, t),
        a.Record(a.SOC, at, rt, 0, s),
        a.Record(a.DELAY, at, rt, iface, (t - s) & a.MASK),
    ]


class Streaming(unittest.TestCase):
    def test_prefix_unchanged_by_future_command_or_group(self):
        start = [cmd(1), *group(11)]
        expected = a.replay(start, 20)
        self.assertEqual(expected[0].proximity, a.NEAR)
        for suffix in ([], [cmd(11)], [cmd(12), *group(13)], group(11)):
            self.assertEqual(a.replay(start + suffix, 20)[:1], expected)
        arrived = []
        stream = a.Screen(20)
        for record in [*group(10), cmd(10)]:
            d = stream.push(record)
            if d:
                arrived.append(d)
        self.assertEqual(arrived[0].proximity, a.NONE)

    def test_distinguish_missing_reused_multiple_and_ambiguous(self):
        cases = [*group(1), cmd(10), *group(10), *group(20), cmd(20), *group(21)]
        got = a.replay(cases, 20)
        self.assertEqual(
            [v.proximity for v in got], [a.NONE, a.NEAR, a.REUSED, a.MULTIPLE]
        )
        self.assertTrue(all(not v.qualified for v in got))
        # Same prefix can be a reply or an autonomous collision.
        self.assertEqual(
            a.replay([cmd(10), *group(10)], 20),
            [a.Decision(1, a.NEAR, a.UNRESOLVED, 0)],
        )

    def test_width_match_and_interface(self):
        for ms in (2, 20, 100):
            for tick, expected in [(0, a.NEAR), (1, a.NONE)]:
                rows = [cmd(1), *group(1 + a.MS * ms + tick)]
                self.assertEqual(a.replay(rows, ms)[0].proximity, expected)
        self.assertEqual(a.replay([cmd(1, 1), *group(4)], 2)[0].proximity, a.NONE)

    def test_partial_and_late(self):
        p, s, d = group(40)
        for missing in [[p], [p, s], [p, s, cmd(65)]]:
            with self.assertRaises(ValueError):
                a.replay(missing, 20)
        screen = a.Screen(20)
        self.assertIsNone(screen.push(p))
        self.assertIsNone(screen.push(s))
        decision = screen.push(replace(d, received=20041))
        self.assertEqual(decision.elapsed, 20001)
        with self.assertRaises(ValueError):
            screen.push(cmd(45))
        with self.assertRaises(ValueError):
            screen.push(cmd(30000))

    def test_no_legacy_bindings(self):
        code = (
            "import sys;sys.modules['utc_quorum.exchange']=None;"
            "from verification import transition_study,arrival_benchmark;"
            "from clock_observer import arrival_screen as a;"
            "assert len(a.replay(transition_study.generated(),20))==240"
        )
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-c", code], check=True, timeout=20
        )

    def test_processing_and_age_cutoffs_are_inclusive(self):
        rows = [
            a.Decision(j + 1, a.NONE, a.HIGH, x)
            for j, x in enumerate([0, 1000, 1001, 20000, 20001])
        ]
        s = ts.score(rows, ["a"] * 5, [0, 100, 1000, -1, None])["a"]
        self.assertEqual(s["available"]["100"], [2, 1, 1])
        self.assertEqual(s["available"]["2000"], [4, 3, 3])
        self.assertEqual(s["by_processing"], [3, 2, 1])
        self.assertEqual(s["matrix"][a.NONE][a.HIGH], 5)

    def test_no_cross_generation_or_unbounded_reference(self):
        events = [cmd(1), *group(2), a.Record(a.RESET, 3, 3, 0, 0), *group(4)]
        self.assertEqual(a.replay(events, 2)[-1].residual, a.UNRESOLVED)
        for x, state in [(30000002, a.HIGH), (30000003, a.UNRESOLVED)]:
            got = a.replay([cmd(1), *group(2), *group(x, 800000, 700000)], 2)
            self.assertEqual(got[-1].residual, state)

    def test_never_use_offline_labels(self):
        rows = [
            dict(kind="command", raw_timestamp=1, received_qpc=2, vdev=0, action=4),
            dict(
                kind="report",
                raw_timestamp=2,
                received_qpc=3,
                vdev=0,
                tsf_low=100,
                tsf_high=0,
                tsf_raw=100,
            ),
            dict(
                kind="soc_timer",
                raw_timestamp=2,
                received_qpc=3,
                soc_timer_raw=80,
                g_tsf_raw=0,
            ),
            dict(
                kind="delay", raw_timestamp=2, received_qpc=4, vdev=0, tsf_delay_raw=20
            ),
        ]
        future = rows + [dict(kind="lifecycle", source=8, code=26, qpc=1000)]
        self.assertEqual(a.replay(a.records(rows), 20), a.replay(a.records(future), 20))
        with self.assertRaises(ValueError):
            list(a.records([{**rows[1], "tsf_high": 1}]))


@unittest.skipUnless(ts.ca.compiler(), "C++17 toolchain unavailable")
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ctx = ExitStack()
        cls.addClassCleanup(ctx.close)
        cls.worker = ctx.enter_context(ts.build())

    def test_controls_and_history_reversals(self):
        result = ts.controls(self.worker)
        self.assertEqual(result["native_matches"], 720)
        self.assertEqual(result["identical_totals_ps"], [400] * 3)
        self.assertFalse(result["histories"]["persistent"][1]["global_changed"])
        self.assertTrue(result["histories"]["pulse"][1]["global_changed"])

    def test_rejections_both_languages(self):
        p, s, d = group(100)
        reset = a.Record(a.RESET, 101, 101, 0, 0)
        for items in (
            [p, s, reset],
            [p, reset],
            [p, s],
            [s, d],
            [p, cmd(101)],
            [p, s, replace(d, value=7)],
            [p, s, replace(d, interface=1)],
            [p, s, d, cmd(99)],
            [replace(cmd(2), value=3)],
        ):
            with self.assertRaises(ValueError):
                a.replay(items, 20)
            wire = f"20 {len(items)}\n" + "".join(
                " ".join(map(str, v.words())) + "\n" for v in items
            )
            self.assertEqual(self.worker.invoke(wire.encode()).returncode, 2)

    def test_uint_boundaries_and_invalid_wire(self):
        for data in (
            b"20 1 1 1 1 0 18446744073709551616 0",
            b"20 0",
            b"20 1 1 1 -1 0 4 0",
            b"20 1 1 1 1 0 4\x00X 0",
            b"20 1 1 1 1 0 4 0 1",
            b"1 100001",
        ):
            self.assertEqual(self.worker.invoke(data).returncode, 2)
        self.worker.verify(group(1, 0, 2**64 - 1) + group(3, 2**64 - 1, 0), 20)

    def test_prefix_equivalence_and_unsigned_arithmetic(self):
        rng = random.Random(1410)
        items = []
        for i in range(700):
            t = 10_000_000 * i + 1
            x = rng.choice(
                [1, 26, 27, 10**7 - 1, 10**7, 10**7 + 1, rng.randrange(1, 10**7)]
            )
            y = rng.choice([1, 2, 10**7, 10**7 + 1, rng.randrange(1, 10**7)])
            items.extend(
                [
                    a.Record(a.RESET, t, t, 0, 0),
                    cmd(t),
                    *group(t, 500, 500),
                    *group(t + 500000, 500 + x, 500 + y),
                ]
            )
        for ms in a.WIDTHS:
            full = self.worker.verify(items, ms)
            self.assertEqual(len(full), 1400)
            self.assertEqual(self.worker.verify(items[:8], ms), full[:2])
            self.assertEqual(self.worker.verify(items[:5], ms), full[:1])

    def test_native_reuse_and_suffix_isolation(self):
        prefix = [cmd(1), *group(3)]
        seq = self.worker.verify(prefix + group(4) + [cmd(4), *group(5)], 20)
        self.assertEqual(seq[1].proximity, a.REUSED)
        self.assertEqual(seq[0], self.worker.verify(prefix, 20)[0])
        self.assertEqual(
            self.worker.verify([*group(11), cmd(11)], 20)[0].proximity, a.NONE
        )
