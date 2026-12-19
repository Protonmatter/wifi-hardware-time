"""Prefix-only previews, invalid tails, causal candidate and native parity checks."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import replace
import random
import subprocess
import sys
import unittest

from clock_observer import (
    arrival_screen as ar,
    evidence_stages as es,
    availability_replay as av,
)
from verification import availability_study as study


def cmd(t=10, received=10):
    return ar.Record(ar.COMMAND, t, received, 0, 4)


def tail(t=30, tsf=100, soc=1000, ready=70):
    return [
        ar.Record(ar.REPORT, t, t, 0, tsf),
        ar.Record(ar.SOC, t, ready, 0, soc),
        ar.Record(ar.DELAY, t, ready, 0, (tsf - soc) & ar.MASK),
    ]


def encode_wire(items, ms=20):
    return (
        f"{ms} {len(items)}\n"
        + "".join(" ".join(map(str, v.words())) + "\n" for v in items)
    ).encode()


class StageTests(unittest.TestCase):
    def test_first_receipt_can_warn_without_publication(self):
        s = es.Reader(20)
        r, t, d = tail()
        a = s.push(r)
        self.assertEqual(a.stage, ar.REPORT)
        self.assertEqual(a.proximity, ar.NONE)
        self.assertFalse(a.publishable)
        self.assertEqual(s.groups, [])
        self.assertFalse(s.push(t).publishable)
        self.assertEqual(s.groups, [])
        self.assertFalse(s.push(d).publishable)
        self.assertEqual(len(s.groups), 1)

    def test_no_premature_commit(self):
        s = es.Reader(20)
        s.push(cmd())
        r, t, d = tail()
        s.push(r)
        s.push(t)
        self.assertFalse(s.gate.commands[0][-1][1])
        self.assertEqual(s.gate.anchors, {})
        with self.assertRaises(ValueError):
            s.push(replace(d, value=3))
        self.assertFalse(s.gate.commands[0][-1][1])
        self.assertEqual(s.gate.anchors, {})
        with self.assertRaises(ValueError):
            s.push(d)

    def test_identical_prefix_and_rival_suffix(self):
        pre = [cmd(), *tail()]
        original = es.replay(pre, 20)[0]
        competitor = [*pre, *tail(71, ready=72)]
        both, groups = es.replay(competitor, 20)
        self.assertEqual(both[:3], original)
        self.assertEqual(groups[1].final.proximity, ar.REUSED)
        self.assertEqual(sum(g.report.at < 100 for g in groups), 2)
        self.assertFalse(any(v.publishable for v in both))

    def test_late_companion_changes_only_final_availability(self):
        rows = [cmd(), *tail()]
        a = es.replay(rows, 20)[0]
        z = es.replay([*rows[:-1], replace(rows[-1], received=30000)], 20)[0]
        self.assertEqual(a[:2], z[:2])
        self.assertEqual(z[-1].elapsed, 29970)

    def test_tied_order_and_subsequent_command(self):
        g = tail(30, ready=30)
        before = es.replay([cmd(30, 30), *g], 20)[0]
        after = es.replay([*g, cmd(30, 30)], 20)[0]
        self.assertEqual(before[0].proximity, ar.NEAR)
        self.assertEqual(after[0].proximity, ar.NONE)

    def test_provisional_rate_updates_at_soc_only(self):
        first = [cmd(), *tail()]
        for dt, ds, expected in [
            (10000, 10000, ar.COMPATIBLE),
            (20000, 10000, ar.HIGH),
            (9900, 10000, ar.LOW),
            (0, 1, ar.UNRESOLVED),
        ]:
            r = es.replay(
                [*first, *tail(1000, tsf=100 + dt, soc=1000 + ds, ready=1001)], 20
            )[0]
            self.assertEqual(
                [v.residual for v in r[-3:]], [ar.UNRESOLVED, expected, expected]
            )
        stale = es.replay([*first, *tail(30_000_031, 1100, 5000, 30_000_032)], 20)[0]
        self.assertEqual(stale[-2].residual, ar.UNRESOLVED)

    def test_temporal_cutoffs_and_denominators(self):
        g = es.replay([cmd(), *tail(30, ready=1030)], 20)[1]
        s = es.summarize(g, {30: 1029})
        self.assertEqual(s["deadlines"]["report"]["processed"], [1, 1, 0])
        self.assertEqual(s["deadlines"]["soc"]["processed"], [0, 0, 0])
        self.assertEqual(s["deadlines"]["delay"]["at_log"]["100"], [1, 0, 0])
        self.assertEqual(s["durations"]["soc_to_delay"]["zero"], 1)
        self.assertEqual(es.summarize(g, {})["assigned"], 0)

    def test_portable_generated_import(self):
        code = (
            "import sys;sys.modules['utc_quorum.exchange']=None;"
            "from verification import availability_study;from clock_observer import current_projection"
        )
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-c", code], check=True, timeout=20
        )


class ReceiptJoin(unittest.TestCase):
    def test_terminal_and_group_either_order(self):
        gs = es.replay([cmd(), *tail()], 20)[1]
        for k in (25, 70, 75):
            t = av.Terminal(1, 20, k)
            (j,) = av.join([t], gs)
            self.assertEqual(j.q, max(k, 70))
            self.assertTrue(j.valid)
        p = av.Pairer()
        self.assertIsNone(p.push(gs[0]))
        self.assertTrue(p.push(av.Terminal(1, 20, 71)).valid)

    def test_reject_overlap_unmatched_and_outside(self):
        gs = es.replay([cmd(), *tail()], 20)[1]
        for receipts in (
            [],
            [av.Terminal(11, 20, 25)],
            [av.Terminal(1, 9, 25)],
            [av.Terminal(1, 20, 25), av.Terminal(21, 30, 40)],
        ):
            with self.assertRaises(ValueError):
                av.join(receipts, gs)
        for groups in ([], [gs[0], gs[0]]):
            with self.assertRaises(ValueError):
                av.join([av.Terminal(1, 20, 95)], groups)

    def test_extras_and_lateness_keep_own_meaning(self):
        for width in (20000, 20001):
            gs = es.replay(
                [cmd(), *tail(1 + width, ready=40000), *tail(40001, ready=40002)], 20
            )[1]
            (j,) = av.join([av.Terminal(1, 20, 30)], gs)
            self.assertEqual(j.valid, width == 20000)
            self.assertIsNone(gs[1].candidate)

    def test_flush_conservation_by_tick(self):
        rng = random.Random(1411)
        for _ in range(200):
            boundaries = sorted(rng.choices(range(101), k=8))
            calls = list(zip(boundaries[::2], boundaries[1::2]))
            a, b = sorted(rng.choices(range(110), k=2))
            location, spent = es.flush_partition(a, b, calls)

            def phase(t):
                return (
                    "before"
                    if t < calls[0][0]
                    else "after"
                    if t >= calls[-1][1]
                    else ("inside" if any(lo <= t < hi for lo, hi in calls) else "between")
                )

            self.assertEqual(location, phase(b))
            for label, v in spent.items():
                self.assertEqual(v, sum(phase(t) == label for t in range(a, b)))
        self.assertEqual(es.flush_partition(2, 8, [])[1]["no_flush"], 6)
        with self.assertRaises(ValueError):
            es.flush_partition(0, 10, [(3, 7), (6, 10)])

    def test_overlapping_logs_and_first_read(self):
        r, t, d = tail()
        _, gs = es.replay([r, replace(t, at=53), replace(d, at=60)], 20)
        v = es.partition(gs[0], 10, 80, 83)
        self.assertEqual(sum(v.values()), 73)
        self.assertEqual(v["after_last_log_before_first"], 0)
        self.assertEqual(v["waiting_for_pair"], 10)


@unittest.skipUnless(study.ca.compiler(), "C++17 toolchain unavailable")
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ctx = ExitStack()
        cls.addClassCleanup(ctx.close)
        cls.worker = ctx.enter_context(study.build())

    def test_generated_streams_and_widths(self):
        self.assertEqual(study.controls(self.worker)["native_stage_checks"], 2160)
        items = []
        rng = random.Random(1102)
        for i in range(400):
            t = i * 10**7 + 1
            items.extend(
                [
                    cmd(t, t),
                    *tail(t + 10, 2**63 + i, i + 1, t + 100),
                    *tail(
                        t + 500000,
                        2**63 + i + rng.randint(1, 10**7),
                        i + rng.randint(3, 10**7),
                        t + 700000,
                    ),
                ]
            )
        self.assertEqual(len(study.checked(items, self.worker)[20]), 800)

    def test_corrupt_group_truncation_or_reset(self):
        r, t, d = tail()
        reset = ar.Record(ar.RESET, 70, 70, 0, 0)
        for bad in [
            [r],
            [r, t],
            [r, reset],
            [r, t, reset],
            [r, t, replace(d, interface=1)],
            [r, replace(t, interface=1), d],
            [cmd(19, 33), r, t, d],
            [r, cmd(30, 30)],
            [r, t, replace(d, value=d.value + 1)],
        ]:
            with self.assertRaises(ValueError):
                es.replay(bad, 20)
            self.assertEqual(self.worker.invoke(encode_wire(bad)).returncode, 2)

    def test_native_prefix_preserved_on_late_failure(self):
        r, t, d = tail()
        ok = self.worker.invoke(encode_wire([cmd(), r, t, d]))
        broken = self.worker.invoke(encode_wire([cmd(), r, t, replace(d, value=1)]))
        self.assertEqual(broken.returncode, 2)
        self.assertEqual(ok.stdout.splitlines()[:2], broken.stdout.splitlines())
        self.assertEqual(len(broken.stdout.splitlines()), 2)

    def test_malformed_tokens_and_stream_cap(self):
        for data in (
            b"20 0",
            b"20 100001",
            b"20 1 1 1 1 0 18446744073709551616 0",
            b"20 1 1 1 -1 0 4 0",
            b"20 1 1 1 1 0 4 0 more",
        ):
            self.assertEqual(self.worker.invoke(data).returncode, 2)
