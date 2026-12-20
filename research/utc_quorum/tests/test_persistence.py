"""B14.4A analytic limits, agreement and exposure."""

from decimal import localcontext
import unittest

from clock_observer import persistence as p, residual as r
from clock_observer.model import NS, SCALE

SEC = NS * SCALE


def spans(rates, width=0):
    return [r.Span(5 * SEC, v * 5000 * SCALE, width * SCALE, 0) for v in rates]


class Laws(unittest.TestCase):
    def test_limits_symmetry_and_context(self):
        self.assertEqual(p.gain(0, 5), 0)
        self.assertEqual(p.gain(5 * SEC, 5), 3_160_602_794_142_788)
        self.assertEqual(p.gain(120 * SEC, 1), SEC)
        with localcontext() as ctx:
            ctx.prec = 3
            self.assertEqual(p.gain(5 * SEC, 5), 3_160_602_794_142_788)
        for tau in (1, 5, 20):
            v = [p.gain(t, tau) for t in (0, 1, 10**8, SEC, 20 * SEC, 120 * SEC)]
            self.assertEqual(v, sorted(v))
            for d, z in zip((0, 1, 10**8, SEC, 20 * SEC, 120 * SEC), v, strict=True):
                self.assertLessEqual(z, min(d, tau * SEC))

    def test_constant_agrees_with_reference_and_transient_charges(self):
        span = r.Span(8 * SEC, -123 * SCALE, 50 * SCALE, 208 * SCALE)
        for q in (-20_000_000, 0, 20_000_000):
            for base in (0, 31_000_000):
                self.assertEqual(
                    p.evaluate(span, p.Law(q, q), base), span.score(q + base)
                )
        up = p.evaluate(r.Span(5 * SEC, 0, 0, 0), p.Law(0, 20_000_000, 5))
        self.assertEqual((up.point, up.upper), (-63212, 63213))
        down = p.evaluate(r.Span(5 * SEC, 0, 0, 0), p.Law(0, -20_000_000, 5))
        self.assertEqual(up.exact, -down.exact)
        v = p.evaluate(span, p.Law(-30_000_000, 10_000_000, 5), 5_000_000)
        radius = span.uncertainty * r.PPT + 25_000_000 * span.placement + 40_000_000
        self.assertEqual(v.upper, r.up(abs(v.exact) + radius, r.UNIT))

    def test_robust_pairwise_slope_with_irregular_duration_and_single_spike(self):
        xs = spans([10, 10, 110, -90, 10, 10])
        xs[0] = r.Span(2 * SEC, 20000 * SCALE, 0, 0)
        self.assertEqual(p.robust(xs), 10_000_000)
        self.assertEqual(p.robust(spans([-2] * 6)), -2_000_000)

    def test_direction_gate_includes_uncertainty_contact(self):
        self.assertEqual(p.direction(spans([1], 5000)[0]), 0)
        self.assertEqual(p.direction(spans([-1], 4999)[0]), -1)
        for rates, enabled in (
            ([1] * 6, True),
            ([-1] * 6, True),
            ([1] * 5 + [-1], False),
            ([0] * 5 + [1], False),
        ):
            blocks = spans(rates)
            fit = p.models(blocks, 2_000_000, 3_000_000)
            self.assertEqual(fit["confirmed"].initial != 0, enabled)
            self.assertEqual(set(fit), set(p.METHODS))

    def test_last_valid_age_crosses_both_sides_of_knee(self):
        for law in (
            p.Law(0, 0),
            p.Law(-3_000_000, 17_000_000, 5),
            p.Law(1, 1_000_000_000, 1),
        ):
            for g in (0, 127026, 290000, 390000, 400000):
                life = p.deadline(law, g, 2_000_000)
                self.assertLessEqual(
                    g + p.growth(law, (life - 1) * SCALE, 2_000_000), 400_000
                )
                self.assertGreater(g + p.growth(law, life * SCALE, 2_000_000), 400_000)
        a = p.Law(0, 20_000_000, 5)
        self.assertEqual(p.deadline(a, 290000, 2_000_000), 5 * NS + 1)
        self.assertEqual(p.growth(a, 5 * SEC + 1, 2_000_000), 110001)

    def test_bad_shapes_and_units(self):
        for d, tau in ((-1, 5), (True, 1), (1, 3), (1, False), (2.5, 1), (10**24, 5)):
            with self.assertRaises(ValueError):
                p.gain(d, tau)
        for args in ((0, 2, 0), (True, 1, 1), (3, 5, -1)):
            with self.assertRaises(ValueError):
                p.Law(*args)
        with self.assertRaises(ValueError):
            p.deadline(p.Law(0, 0), -1, 2_000_000)
        with self.assertRaises(ValueError):
            p.robust(spans([1] * 5))
