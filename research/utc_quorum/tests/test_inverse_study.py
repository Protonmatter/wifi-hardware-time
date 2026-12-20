"""Hold-out, admission and exact compatibility checks."""

from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from clock_observer import inverse as i
from clock_observer.station import Station, Tsf
from tests.test_inverse import A, B, E, T, HZ
from verification import inverse_study as s


def forward(tsf, left, right, at, limits, *, jump_us):
    d1 = at - left
    d2 = at - right - 1
    u, v = limits
    return tsf - jump_us + min(d2 * u, d2 * v), tsf + 1 + jump_us + max(d1 * u, d1 * v)


API = SimpleNamespace(
    envelope=forward,
    rate_limits=lambda hz, ppm: (F(10**6 - ppm, hz), F(10**6 + ppm, hz)),
)


class Study(unittest.TestCase):
    def test_one_pairwise_jump_cannot_be_spent_twice(self):
        t = i.Epoch(1_000_000, 0, 2_000_000)
        a = Tsf(1, 100, 100, 100, 110)
        for sign in (1, -1):
            e = i.Event(500100 + sign * 120, 500200, 2)
            b = Tsf(3, 1_000_100 + sign * 240, 1_000_100, 1_000_100, 1_000_110)
            self.assertEqual(i.settled(t, e, a, b).state, "inconsistent")
            allowed = replace(b, tsf_us=1_000_100 + sign * 226)
            self.assertEqual(i.settled(t, e, a, allowed).state, "available")

    def test_forwards_certify_both_endpoints(self):
        result = i.settled(T, E, A, B)
        s.oracle(T, E, [A, B], result, API)
        for bad in (
            replace(result, lo=result.lo + F(1, 100000)),
            replace(result, hi=result.hi + 1),
            replace(result, at=result.at + 1),
        ):
            with self.assertRaises(s.Disagreement):
                s.oracle(T, E, [A, B], bad, API)

    def test_measured_bracket_not_used_in_its_own_fit(self):
        held = Tsf(2, E.tsf_us, 2 * HZ, 2 * HZ + 20, E.receipt)

        def measure(current):
            samples = (A, current, B)
            t = Station(HZ, 0, 4 * HZ, "start", samples, {}, {})
            return s.evaluate(t, API, None)["settled"]

        before = measure(held)
        after = measure(
            replace(held, lower_qpc=2 * HZ - 100000, upper_qpc=2 * HZ - 50000)
        )
        self.assertEqual(before["events"], 3)
        self.assertEqual(before["available"], 1)
        self.assertEqual(before["radius_ns"], after["radius_ns"])
        self.assertEqual(before["worst_lag_ns"], after["worst_lag_ns"])
        self.assertEqual(before["comparison"], {"contains": 1})
        self.assertEqual(after["comparison"], {"disjoint": 1})

    def test_phase_is_causal_and_distinct_from_measurements(self):
        t = Station(HZ, 0, 4 * HZ, "start", (A, replace(B, sequence=2)), {}, {})
        first = s.evaluate(t, API, 500)
        later = s.evaluate(replace(t, samples=(A,)), API, 500)
        self.assertEqual(first["immediate"], later["immediate"])
        self.assertEqual(first["settled"]["available"], 1)
        self.assertEqual(later["settled"]["available"], 0)
        self.assertFalse(first["immediate"]["comparison"])

    def test_tsf_overlap_without_shared_event_is_rejected(self):
        # Incompatible clocks can have overlapping inverse outer intervals
        # when the two samples require opposite edges of the 1 us event.
        candidate = replace(B, tsf_us=B.tsf_us + 462)
        low, high = i.inverse(A, E.tsf_us, HZ)
        x, y = i.inverse(candidate, E.tsf_us, HZ)
        self.assertLessEqual(max(low, x), min(high, y))
        self.assertEqual(i.settled(T, E, A, candidate).state, "inconsistent")

    def test_duplicate_sessions_and_changing_optional_metadata(self):
        t = Station(
            HZ, 0, 4 * HZ, "start", (A, B), {"requests": 3}, {"raw-timing.jsonl": "one"}
        )
        with (
            patch.object(s, "upstream"),
            patch.dict("sys.modules", {"research.clock_models.rate_bound": API}),
            patch.object(s, "load_station") as load,
        ):
            for count in (0, 1, 4, 6):
                with self.assertRaises(ValueError):
                    s.study(Path(), [Path()] * count)
            for other in (
                replace(
                    t,
                    marker="different",
                    digests={"raw-timing.jsonl": "one", "workload.json": "y"},
                ),
                replace(t, digests={"raw-timing.jsonl": "two"}),
            ):
                load.side_effect = [t, other]
                with self.assertRaisesRegex(ValueError, "repeated"):
                    s.study(Path(), [Path()] * 5)
