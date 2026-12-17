import unittest
from utc_quorum.clockmodel import (MIN_RATE_POINTS, MIN_RATE_SPAN_S, RATE_ERR_FLOOR, RATE_UNKNOWN, operator_rate,
                                   pooled_rate)

S, O0 = 1_000_000_000, 10**18


def line(rate, bias=0, xs=(0, 60 * S, 120 * S)):
    return [(x, O0 + round(rate * x) + bias) for x in xs]


class OperatorRate(unittest.TestCase):
    def test_constants(self):
        self.assertEqual((RATE_ERR_FLOOR, RATE_UNKNOWN), (1e-6, 100e-6))

    def test_median_of_operator_slopes_and_its_spread(self):
        rate, err = operator_rate({"nist.gov": {"a.nist.gov": line(20e-6)},
                                   "navy.mil": {"b.navy.mil": line(20e-6, 300_000)},
                                   "apple.com": {"c.apple.com": line(30e-6, 600_000)}})
        self.assertAlmostEqual(rate, 20e-6, places=9)
        self.assertAlmostEqual(err, 10e-6, places=9)

    def test_two_hosts_of_one_operator_give_one_slope(self):
        # Two NIST hosts at 50 ppm would win the median if each host counted; pooled they are one slope.
        rate, _ = operator_rate({"nist.gov": {"a.nist.gov": line(50e-6), "b.nist.gov": line(50e-6, 200_000)},
                                 "navy.mil": {"b.navy.mil": line(20e-6)},
                                 "apple.com": {"c.apple.com": line(22e-6)},
                                 "example.org": {"d.example.org": line(10e-6)}})
        self.assertAlmostEqual(rate, 21e-6, places=9)

    def test_fewer_than_three_operators_gives_none(self):
        self.assertIsNone(operator_rate({"nist.gov": {"a.nist.gov": line(20e-6), "b.nist.gov": line(20e-6)},
                                         "navy.mil": {"b.navy.mil": line(20e-6)}}))
        # an operator without a slope (one point) does not count
        self.assertIsNone(operator_rate({"nist.gov": {"a.nist.gov": line(20e-6)},
                                         "navy.mil": {"b.navy.mil": line(20e-6)},
                                         "apple.com": {"c.apple.com": line(20e-6, xs=(0,))}}))

    def test_two_points_5_s_apart_give_no_slope(self):
        # C1: a short baseline turns a common 1.8 ms shift into a 360 ppm "rate"
        short = {"nist.gov": {"a.nist.gov": [(0, O0), (5 * S, O0 + 1_800_000)]},
                 "navy.mil": {"b.navy.mil": [(0, O0), (5 * S, O0 + 1_800_000)]},
                 "apple.com": {"c.apple.com": [(0, O0), (5 * S, O0 + 1_800_000)]}}
        self.assertIsNone(operator_rate(short))

    def test_a_slope_needs_three_points_over_120_s(self):
        self.assertEqual((MIN_RATE_POINTS, MIN_RATE_SPAN_S), (3, 120.0))
        ops = ("nist.gov", "navy.mil", "apple.com")
        self.assertIsNotNone(operator_rate({op: {op: line(20e-6, xs=(0, 60 * S, 120 * S))} for op in ops}))
        # three points over 119 s, or two points over 600 s: no slope
        self.assertIsNone(operator_rate({op: {op: line(20e-6, xs=(0, 60 * S, 119 * S))} for op in ops}))
        self.assertIsNone(operator_rate({op: {op: line(20e-6, xs=(0, 600 * S))} for op in ops}))
        # pooled_rate itself keeps its behaviour
        self.assertAlmostEqual(pooled_rate({"a": line(20e-6, xs=(0, 5 * S))}), 20e-6, places=9)

    def test_error_floor(self):
        rate, err = operator_rate({op: {op: line(20e-6)} for op in ("nist.gov", "navy.mil", "apple.com")})
        self.assertAlmostEqual(rate, 20e-6, places=12)
        self.assertEqual(err, RATE_ERR_FLOOR)


if __name__ == "__main__":
    unittest.main()
