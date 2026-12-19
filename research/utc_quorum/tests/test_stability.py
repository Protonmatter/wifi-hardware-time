"""Small hand-checkable stability histories and boundary cases."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer import stability as s
from clock_observer.model import NS, Observation
from clock_observer.station import Tsf


def row(i: int, rate: int = 0) -> Observation:
    q = (i + 1) * NS
    return Observation(
        i,
        ((q, q, q + 10**15),),
        q,
        q + NS // 4,
        10**6,
        10**6 + rate,
        False,
        "ac",
        q,
        0,
        None,
    )


class Local(unittest.TestCase):
    def test_availability_leading_edge_and_frozen_forecast(self):
        rows = [row(0, 2), row(1, -4), row(2, 16), row(3, 111)]
        line = s.Trace(rows, [1] * 4)
        w = line.measure(1, 3)
        self.assertEqual(w.frozen_ns, -4000)
        # 0.25 s at +2 ppm, 1 s at -4 ppm, 0.75 s at +16 ppm.
        self.assertEqual(w.residual_ns, -8500)
        self.assertEqual(w.updated_ppt, 4_250_000)
        rows[-1] = row(3, -5)
        self.assertEqual(w, s.Trace(rows, [1] * 4).measure(1, 3))
        with self.assertRaises(ValueError):
            line.measure(0, 2)

    def test_no_cross_boundary_or_reuse(self):
        rows = [row(i) for i in range(6)]
        for marks in ([1, 1, 2, 1, 1, 1], [1, 1, 0, 1, 1, 1], [1, 1, 1, 2, 2, 2]):
            line = s.Trace(rows, marks)
            with self.assertRaises(ValueError):
                line.measure(1, 4)
        rows[2] = replace(rows[2], slot=12)
        with self.assertRaises(ValueError):
            s.Trace(rows, [1] * 6).measure(1, 4)

    def test_enclosure_and_uneven_elapsed(self):
        rows = [row(i) for i in range(4)]
        a = rows[2]
        q = 3 * NS + 1
        rows[2] = replace(a, reads=((q - 3, q + 3, q + 10**15 + 500),), begin=q + 3)
        w = s.Trace(rows, [1] * 4).measure(1, 2)
        self.assertEqual(w.observed_ppt, round(F(500 * 10**12, NS + 1)))
        self.assertEqual(w.residual_ns, 500)
        self.assertGreaterEqual(w.upper_ns, 903)
        self.assertEqual(w.frozen_ns, 500)


class Station(unittest.TestCase):
    def test_opposite_endpoint_division(self):
        a = Tsf(1, 1000, 100, 102, 110)
        b = Tsf(2, 2000, 1100, 1102, 1110)
        r = s.band(a, b, 10**6)
        self.assertEqual(r.low, F(999, 1003))
        self.assertEqual(r.high, F(1001, 997))
        self.assertEqual(r.center, 1)
        with self.assertRaises(ValueError):
            s.band(a, replace(b, lower_qpc=103), 10**6)

    def test_late_support_and_sequence_break(self):
        v = [
            Tsf(
                i + 1,
                (i + 1) * 10**6,
                (i + 1) * NS,
                (i + 1) * NS + 100,
                (i + 1) * NS + 200,
            )
            for i in range(6)
        ]
        r = s.station_scale(v, NS, 6, 1)
        self.assertEqual((r["scored"], r["forecasts"]), (5, 4))
        self.assertEqual(r["forecast_ns"]["abs_max"], 0)
        self.assertGreater(r["upper_ns"]["abs_max"], 0)
        v[1] = replace(v[1], available_qpc=v[2].lower_qpc)
        self.assertEqual(s.station_scale(v, NS, 6, 1)["forecasts"], 3)
        self.assertEqual(s.station_scale(v[:2] + v[3:], NS, 6, 1)["scored"], 3)
        self.assertEqual(s.station_scale(v[:2] + v[3:], NS, 6, 2)["forecasts"], 0)

    def test_interval_zero_touch(self):
        a = Tsf(1, 2000, 100, 100, 101)
        b = Tsf(2, 3002, 1100, 1100, 1101)
        self.assertEqual(s.band(a, b, 10**6).low, 1)
