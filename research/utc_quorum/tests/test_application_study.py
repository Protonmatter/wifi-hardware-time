"""Population, negative controls and exact independent network calculations."""

from dataclasses import replace
from fractions import Fraction as F
from itertools import combinations
from random import Random
import unittest

from clock_observer import application as a
from tests.test_application import DOMAIN, X, trained
from utc_quorum.exchange import Sample
from verification import application_study as study, application_fixture as sim


def row(i, s):
    return Sample(
        server=s.host,
        ip=s.address,
        round=i,
        t1_ns=1,
        t4_ns=123,
        ok=True,
        q1_ns=s.q1,
        q4_ns=s.q4,
        t2_ns=s.t2,
        t3_ns=s.t3,
        stratum=1,
    )


class Causality(unittest.TestCase):
    def test_all_prefixes_and_no_wall_fields(self):
        rows = [
            row(j, s) for j in range(35) for s in sim.packets(j, X + sim.INTERVAL * j)
        ]
        run = study.replay(rows, DOMAIN, sim.ROSTER, [True] * 35)
        for n in range(1, 36):
            modified = [
                replace(
                    s,
                    t1_ns=-5000,
                    t4_ns=0,
                    offset_s=42,
                    delay_s=9999,
                    wq1_ns=-1,
                    ip="192.0.2.182" if s.round >= n else s.ip,
                )
                for s in rows
            ]
            self.assertEqual(
                run[:n], study.replay(modified, DOMAIN, sim.ROSTER, [True] * n)
            )
        self.assertEqual(run[-1].state, "tracking")

    def test_known_break_before_next_event_and_gap(self):
        records = [
            dict(q_ns=10, state="connected", link_id="a"),
            dict(q_ns=100, state="connected", link_id="b"),
        ]
        self.assertTrue(study.connected(records, 99, 100))
        self.assertFalse(study.connected(records, 100, 100))
        self.assertFalse(study.connected(records[:1], 111, 100))
        self.assertFalse(study.connected(records, 9, 100))

    def test_generation_loss_does_not_extend_lifetime(self):
        e = trained()
        board = a.Board(DOMAIN)
        board.publish(e.current, lambda: X)
        old = board.lookup(DOMAIN, X + 1)
        e.advance(DOMAIN, 33, X + 100, ())
        s = e.advance(DOMAIN, 34, X + 200, ())
        board.publish(s, lambda: X + 210)
        self.assertEqual(board.validate(old, X + 300), "replaced")
        with self.assertRaises(ValueError):
            board.publish(e.current, lambda: X + 100)
        self.assertEqual(board.lookup(DOMAIN, X + 300).status, "revoked")

    def test_exhaustive_majority_intersections(self):
        rng = Random(14567)
        for _ in range(100):
            clock = a.Clock(DOMAIN, sim.ROSTER)
            shifts = [rng.randint(-100, 100) * 1000 for _ in range(4)]
            for j in range(3):
                x = X + j * sim.INTERVAL
                fresh = tuple(
                    replace(r, t2=r.t2 + b, t3=r.t3 + b)
                    for r, b in zip(sim.packets(j, x), shifts, strict=True)
                )
                shot = clock.advance(DOMAIN, j, x, fresh)
            bounds = [
                (
                    s.t3 - s.q4 - s.allowance - (-(-(x - s.q4) // 10000)),
                    s.t2 - s.q1 + s.allowance + (-(-(x - s.q1) // 10000)),
                )
                for s in fresh
            ]
            raw = [
                (max(lo), min(hi))
                for group in combinations(bounds, 3)
                for lo, hi in [zip(*group)]
                if max(lo) <= min(hi)
            ]
            self.assertEqual(min(x[0] for x in raw), shot.pieces[0][0])
            self.assertEqual(max(x[1] for x in raw), shot.pieces[-1][1])

    def test_split_pieces_and_fitted_movement(self):
        e = trained()
        origin = e.current.offset
        s = replace(
            e.current,
            pieces=((origin - 1000, origin - 500), (origin + 500, origin + 1200)),
            rate=F(-1, 10000),
            radius=1200,
        )
        for n in (0, 1, 10, 1_000_001):
            out = a.project(s, X + n)
            self.assertEqual(len(out.pieces), 2)
            self.assertLessEqual(out.radius, out.guard)
            for lo, hi in out.pieces:
                self.assertGreaterEqual(
                    out.guard, max(abs(out.offset - lo), abs(out.offset - hi))
                )

    def test_controllers_use_one_trace_and_keep_both_outputs(self):
        for kind in ("wide", "symmetric", "majority_fault"):
            pair = [study.scenario(kind, 1, p) for p in ("frequency", "phase")]
            cases, summary = study.compare_controllers(pair)
            self.assertEqual(sum(summary["witness_wins"].values()), 48)
            self.assertEqual(cases[0]["score"]["per_lane"]["comparison"], 48)
            if kind == "wide":
                self.assertEqual(cases[0]["score"]["paired"], 0)
            if kind == "majority_fault":
                self.assertEqual(cases[0]["truth_misses"], 24)
            pair[0]["trace_sha256"] = "different"
            with self.assertRaises(study.Disagreement):
                study.compare_controllers(pair)

    def test_recovery(self):
        s = study.recovery()
        self.assertEqual(s["new_epoch_first_tracking_s"], 120)
        self.assertEqual(s["first_invalid_age_ns"], 2274780001)
