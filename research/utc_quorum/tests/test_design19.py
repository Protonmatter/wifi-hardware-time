from fractions import Fraction as F
from dataclasses import replace
import unittest
from unittest.mock import patch
from pathlib import Path
from verification import design19 as d, matrix19 as m, capability19 as cap


class DesignTests(unittest.TestCase):
    def test_all_centers(self):
        def integral(speed, age):
            t = min(age, F(200 - speed, 800))
            return speed * t + 400 * t * t + 200 * (age - t)

        for p, j, e in [(10, 5, 10), (25, 0, 0), (0, 0, 200), (0, 25, 25)]:
            for target in (d.TARGET, d.LAST):
                t = F(target, d.HZ)
                times = [t + F(p, 10**6), t - F(p, 10**6)]
                candidates = [
                    p
                    + j
                    + 1
                    + (
                        integral(min(200, c + e), times[0])
                        + integral(-max(-200, c - e), times[1])
                    )
                    / 2
                    for c in range(-200, 201)
                ]
                self.assertEqual(
                    d.radius(p * 1000, j * 1000, e, target), max(candidates)
                )

    def test_exact(self):
        self.assertEqual(d.radius(10000, 5000, 10, 5230000), F("98.0375"))
        self.assertEqual(d.summarize(10000, 5000, 10)["first_failure_tick"], 5328125)
        self.assertEqual(d.radius(10000, 5000, 10, 5328125), 100)
        self.assertFalse(d.summarize(10000, 25000, 10)["target_pass"])
        for x in d.run()["grid"]:
            p = x["max_combined_ns"]
            if p is not None:
                self.assertLess(d.radius(0, p, x["rate_ppm"], d.TARGET), 100)
                self.assertGreaterEqual(
                    d.radius(0, p + 1, x["rate_ppm"], d.TARGET), 100
                )

    def test_bad_inputs(self):
        for t in [
            (1, 2, 0, 5000000),
            (0, 2, -1, d.TARGET),
            (0, 0, 201, d.TARGET),
            (0, 1, True, d.LAST),
        ]:
            with self.assertRaises(ValueError):
                d.radius(*t)

    def test_positive(self):
        self.assertEqual(m.controls()["reviewable_directions"], 2)
        proof = m.Comparison(
            1,
            1,
            1,
            3,
            4,
            "owned_unicast_udp",
            True,
            True,
            True,
            True,
            True,
            True,
            True,
            True,
            (1, 2),
        )
        sw = dict.fromkeys(cap.GENERAL, 0)
        sw["all_receive"] = 1
        v = cap.api(
            0,
            dict(
                hardware_clock_frequency_hz="0",
                supports_cross_timestamp=0,
                hardware_capabilities=dict.fromkeys(cap.GENERAL + cap.PTP, 0),
                software_capabilities=sw,
            ),
        )
        x = cap.matrix(v, v)
        self.assertTrue(m.candidate(x, proof, "rx", "software"))
        self.assertFalse(m.candidate(x, proof, "tx", "software"))
        for alt in [
            replace(proof, values=(0, 1)),
            replace(proof, expiry=3),
            replace(proof, source_proved=False),
            replace(proof, plane_calibrated=False),
            replace(proof, values=(1, 1)),
        ]:
            self.assertFalse(m.candidate(x, alt, "rx", "software"))

    def test_balance(self):
        rows = [
            dict(
                mode=v,
                injected=False,
                echoes=8,
                qualified=False,
                tx={},
                tx_changes={},
                rx={"absent": 8},
                rx_changes={},
                control_bytes={"0": 8},
                tx_lookups=0,
                unsent_error=None,
            )
            for v in m.ORDER
        ]
        self.assertEqual(m.combine(rows)["off"]["rx"], {"absent": 16})
        for bad in [rows[:-1], rows[1:] + rows[:1], rows + [rows[0]]]:
            with self.assertRaises(ValueError):
                m.combine(bad)
        with self.assertRaises(ValueError):
            m.combine([{**rows[0], "injected": True}] + rows[1:])

    def test_duplicate(self):
        with (
            patch.object(m.ca, "digest", side_effect=AssertionError),
            self.assertRaises(ValueError),
        ):
            m.analyze([Path("same")] * 14, [m.WIFI] * 14)
