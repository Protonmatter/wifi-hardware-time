"""Bracketing and uncertainty controls independent of QPC frequency assumptions."""

from fractions import Fraction as F
import unittest

from clock_observer import reference as r
from clock_observer.model import NS
from clock_observer.model import Observation
from clock_observer import qualification as qual, application as app
from tests.test_application import trained, DOMAIN, X
from verification.application_fixture import truth
from clock_observer.qualification import classify, displacement_band, resolution


class Math(unittest.TestCase):
    def test_optional_120s_includes_expired_end_and_no_refresh(self):
        # A post-plan 125 s simulation. No endpoint can use an updated fit.
        board = app.Board(DOMAIN)
        board.publish(trained().current, lambda: X)
        log = []
        for i in range(500):
            q = X + NS // 10 + i * (NS // 4)
            reply = board.lookup(DOMAIN, q)
            obs = Observation(
                i,
                ((q, q + 100, truth(q)),),
                q + 200,
                q + 300,
                10**7,
                10**7,
                False,
                "ac",
                q,
                0,
                0,
            )
            log.append(qual.Event(obs, reply, board.validate(reply, q + 400), None))
        self.assertEqual(log[-1].status, "stale")
        for shift, verdict in [
            (40000, "covered"),
            (40001, "unresolved"),
            (440001, "violated"),
        ]:
            samples = [
                r.Sample("ok", truth(e.q) + round(F(i * shift, 480)), 100000, segment=1)
                for i, e in enumerate(log)
            ]
            group = qual.assess(log, samples)["horizons"][-1]
            self.assertEqual((group["seconds"], group["planned"]), (120, 20))
            first = group["hypotheses"][0]["counts"]
            self.assertEqual(first[verdict], 9)
            self.assertEqual(first["within_cap"], 1)

    def test_adverse_endpoints_and_inclusive_tolerance(self):
        band = displacement_band((100, 200), (1190, 1300), 1000, 0)
        self.assertEqual(band, (-10, 200))
        self.assertEqual(
            displacement_band((100, 200), (1190, 1300), 1000, 30), (-40, 170)
        )
        self.assertEqual(classify((-10, 200), 200), "covered")
        self.assertEqual(classify((201, 250), 200), "violated")
        self.assertEqual(classify((-201, -200), 200), "unresolved")
        self.assertEqual(classify((200, 250), 200), "unresolved")
        self.assertEqual(classify((-250, -201), 200), "violated")
        self.assertEqual(resolution(100_000, 2_000_000), 100 * NS)
        self.assertEqual(resolution(100_000, 20_000_000), 10 * NS)

    def test_exact_ticks_and_noninteger_midpoint(self):
        x = r.map_ticks(F(1), 0, 10, 12, 0)
        self.assertEqual(x, (11, 1, 1))
        mid, a, h = r.map_ticks(F(3, 2), 100, 100, 101, 100)
        self.assertEqual((mid, a, h), (1, 1, 2))
        for start, end in ((100, 99), (-1, 1), (True, 1)):
            with self.assertRaises(ValueError):
                r.map_ticks(F(1), 0, start, end, 1)

    def test_opposite_bias_signs_cannot_cancel(self):
        terms = {key: dict(radius_ns=0, residual_bias_ns=0) for key in r.FIXED}
        terms["source"]["residual_bias_ns"] = 50_000
        terms["transfer"]["residual_bias_ns"] = -40_000
        self.assertEqual(r.charge(terms, 9000, 1000), (50_000, 100_000))
        self.assertEqual(r.charge(terms, 9001, 1000), (50_000, 100_001))
        terms["source"]["radius_ns"] = True
        with self.assertRaises(ValueError):
            r.charge(terms, 0, 0)
