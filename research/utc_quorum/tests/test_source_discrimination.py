"""Portable generated counterexamples and exact independent oracles for B14.9A."""

from __future__ import annotations
from dataclasses import replace
from fractions import Fraction as F
import hashlib
from itertools import product
import random
import subprocess
import sys
import unittest

from clock_observer import source_discrimination as sd
from verification import source_study


def sequence():
    times = [2_000_000 + i * 10_000_380 for i in range(5)]
    return [
        sd.Point(
            t,
            1000 + 1_000_038 * i + (20000 if i % 2 else 0),
            500 + i * 1_000_000,
            None if i % 2 else t - 1,
        )
        for i, t in enumerate(times)
    ]


class Sources(unittest.TestCase):
    def test_sparse_elimination_against_exhaustion(self):
        rng = random.Random(149)
        outcomes = set()
        for n in range(1, 6):
            for _ in range(80):
                edges = [(n, i, 0, 3) for i in range(n)]
                for j in range(n):
                    u, v = rng.sample(range(n + 1), 2)
                    a, b = sorted(rng.choices(range(-4, 5), k=2))
                    edges.append((u, v, a, b))
                actual = sd.path(n, edges)
                possible = [
                    list(vec)
                    for vec in product(range(4), repeat=n)
                    if all(
                        a <= (vec + (0,))[j] - (vec + (0,))[i] <= b
                        for i, j, a, b in edges
                    )
                ]
                outcomes.add(bool(possible))
                self.assertEqual(actual is None, not possible)
                if possible:
                    self.assertIn(actual, possible)
        self.assertEqual(outcomes, {True, False})

    def test_negative_cycle_and_touching_edges(self):
        edges = [
            (3, 0, 0, 10),
            (3, 1, 0, 10),
            (3, 2, 0, 10),
            (0, 1, 1, 3),
            (1, 2, 1, 3),
        ]
        self.assertIsNone(sd.path(3, edges + [(2, 0, -1, 0)]))
        path = sd.path(3, edges + [(2, 0, -2, 0)])
        self.assertEqual(path[2] - path[0], 2)
        self.assertEqual(sd.path(1, [(1, 0, 0, 3), (0, 1, -4, -3)]), [3])

    def test_joint_trajectory_and_pulse(self):
        ps = sequence()
        for outer in (False, True):
            result = sd.solve(ps, {1, 3}, 200, 25, outer)
            self.assertEqual([s["mask"] for s in result["solutions"]], ["11"])
            self.assertEqual(result["min_changes"], 4)
            if outer:
                self.assertIsNone(result["pulse"])
            else:
                self.assertEqual(result["pulse"]["updates"], 4)
                # More than one placement fits. Check exact offsets only
                # when we supply the original synthetic times.
                exact = sd.pulse(
                    ps, [p.at * sd.TICK for p in ps], frozenset({1, 3}), 200, 25
                )
                self.assertEqual([F(*v) for v in exact], [0, 20000, 0, 20000, 0])
                self.assertEqual(len(result["pulse"]["offsets_us"]), 2)

    def test_enumerate_ties_without_selecting_a_bank(self):
        ps = sequence()
        ps[1] = replace(ps[1], tsf=ps[1].tsf - 20000)
        result = sd.solve(ps[:3], {1}, 200, 25, False)
        self.assertEqual(len(result["solutions"]), 2)
        self.assertEqual(result["min_alternate"], 0)

    def test_unavoidable_alternate_clock_failure(self):
        ps = sequence()
        ps[3] = replace(ps[3], tsf=ps[3].tsf + 3000)
        self.assertEqual(sd.solve(ps, {1, 3}, 200, 25, True)["solutions"], [])
        with self.assertRaises(ValueError):
            sd.model(ps, frozenset({0}), 200, 25, True)
        with self.assertRaises(ValueError):
            sd.model(ps[1:], frozenset(), 200, 25, False)
        ps[1] = replace(ps[1], soc=3)
        with self.assertRaises(ValueError):
            sd.model(ps, frozenset(), 200, 25, False)

    def test_age_lower_bound_outward_and_same_without_soc(self):
        rng = random.Random(150)
        a = sd.Point(100, 10, 20)
        for _ in range(500):
            b = sd.Point(
                100 + rng.randrange(2, 10**7), 10 + rng.randrange(1, 10**6), 900000
            )
            age = sd.pair(a, b)["second_age_lower_ps"]
            truth = F(b.at - a.at - 1, 10) - F(b.tsf - a.tsf + 26) * F(5000, 4999)
            self.assertEqual(age, int(max(0, truth) * 10**6))
            self.assertEqual(age, sd.pair(a, replace(b, soc=40))["second_age_lower_ps"])
        with self.assertRaises(ValueError):
            sd.pair(a, a)

    def test_distinct_effective_and_publication_time(self):
        r = sd.Evidence(
            2, 2, "autonomous", 12, 1, 4, 10, 13, 17, "independent", -200, 10
        )

        def check(**kw):
            return sd.discriminate(
                replace(r, **kw),
                2,
                17,
                4,
                1,
                -190,
                earliest=11,
                expected_class="autonomous",
            )

        self.assertEqual(check(), "compatible")
        self.assertEqual(check(offset_ps=-201), "different_offset")
        self.assertEqual(check(event=10), "stale")
        self.assertEqual(check(bank=0), "different_bank")
        self.assertEqual(check(report_class="solicited"), "different_class")
        for invalid in [
            dict(echo=1),
            dict(available=18),
            dict(origin="computed_from_pair"),
            dict(generation=3),
            dict(until=12),
            dict(effective=13),
        ]:
            self.assertEqual(check(**invalid), "unresolved")
        with self.assertRaises(ValueError):
            check(error_ps=True)

    def test_import_and_generated_replay_no_windows_bindings(self):
        code = (
            "import sys; sys.modules['utc_quorum.exchange']=None; "
            "from verification import source_study,scan_archive; "
            "assert source_study.report(None,None)['qualified'] is False"
        )
        subprocess.run(
            [sys.executable, "-B", "-W", "error", "-c", code], check=True, timeout=20
        )
        with self.assertRaises(ValueError):
            source_study.report(None, [])


class Context(unittest.TestCase):
    def test_unique_reverse_and_censoring(self):
        t = sd.MS
        result = sd.relationships(
            [0, 10 * t, 30 * t, 90 * t], [25 * t, 50 * t], (10, 20), (0, 100 * t)
        )
        self.assertEqual(
            (result["missing"], result["unique"], result["censored"]), (1, 2, 1)
        )
        self.assertEqual(
            sd.relationships([0, t], [15 * t], (10, 20), (0, 100 * t))["ambiguous"], 2
        )
        with self.assertRaises(ValueError):
            sd.relationships([0, 0], [10], (0, 1), (0, 3 * t))

    def test_cache_brackets_and_identity(self):
        live = [
            dict(
                kind="connection",
                qpc=t,
                connected=True,
                changed=False,
                query_status=0,
                association="001122334455",
            )
            for t in (1, 20)
        ]
        live += [
            dict(
                kind="health",
                qpc=2,
                query_status=0,
                events_lost=0,
                log_buffers_lost=0,
                real_time_buffers_lost=0,
            )
        ]
        cache = [
            dict(
                qpc_before=t,
                qpc_after=t + 2,
                ap_tsf_us=t,
                bssid_sha256=hashlib.sha256(
                    bytes.fromhex(live[0]["association"])
                ).hexdigest(),
            )
            for t in (4, 10)
        ]
        r = sd.cache_context(live, cache, [2, 4, 7, 13])["context"]
        self.assertIsNone(r[0]["cache"]["before_ticks"])
        self.assertTrue(r[1]["cache"]["overlap"])
        self.assertEqual(
            r[2]["cache"], dict(before_ticks=1, after_ticks=3, overlap=False)
        )
        self.assertIsNone(r[3]["cache"]["after_ticks"])
        for bad in (dict(bssid_sha256="wrong"), dict(qpc_before=5), dict(qpc_after=9)):
            with self.assertRaises(ValueError):
                sd.cache_context(live, [cache[0], {**cache[1], **bad}], [7])
        with self.assertRaises(ValueError):
            sd.cache_context([{**live[0], "changed": True}, *live[1:]], cache, [7])

    def test_future_notification_is_only_context(self):
        live = [
            dict(kind="ready", qpc=0, perf_frequency_hz=10_000_000),
            dict(
                kind="lifecycle",
                qpc=70_000_000,
                received_qpc=70_000_100,
                source=8,
                code=26,
                invalidates=False,
            ),
            dict(
                kind="observer_stopped",
                qpc=80_000_000,
                received_qpc=80_000_002,
                failed=False,
                process_status=0,
                close_status=0,
            ),
        ]
        live.insert(-1, dict(kind="health", qpc=79_000_000, query_status=0))
        r = sd.notifications(live, [10_000_000], [15_000_000], [])
        self.assertEqual(r["refreshed"]["first"]["0"]["unique"], 1)
        self.assertEqual(r["completed"]["first"]["0"]["unique"], 0)
        live[-1].update(failed=True, close_status=7007)
        with self.assertRaises(ValueError):
            sd.notifications(live, [], [], [])
