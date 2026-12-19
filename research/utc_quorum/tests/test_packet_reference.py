from dataclasses import replace
import unittest
from clock_observer import packet_reference as p


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b = p.frames()

    def test_attribution(self):
        self.assertEqual(p.challenge(self.a, self.b, 0, 0), "contained")
        for name, new in (
            ("generation", 2),
            ("source", 2),
            ("bank", 2),
            ("link", 2),
            ("sequence", 1),
            ("tsf", False),
        ):
            with self.subTest(k=name), self.assertRaises(ValueError):
                p.challenge(self.a, replace(self.b, **{name: new}), 200, 25)
        for flag in range(len(p.REQUIRED)):
            with self.assertRaises(ValueError):
                p.challenge(self.a, replace(self.b, proof=p.ALL ^ (1 << flag)), 200, 25)

    def test_boundary(self):
        a, b = self.a, self.b
        a = replace(a, tx=(0, 0), path=(0, 0))
        b = replace(b, tx=(10**12, 10**12), path=(0, 0))
        self.assertEqual(p.challenge(a, b, 0, 0), "partial")
        b = replace(b, tsf=b.tsf + 226)
        self.assertEqual(p.challenge(a, b, 200, 25), "partial")
        self.assertEqual(p.challenge(a, replace(b, tsf=b.tsf + 1), 200, 25), "disjoint")
        self.assertNotEqual(
            p.challenge(a, replace(b, tsf=b.tsf + 1, path=(0, 3 * 10**6)), 200, 25),
            "disjoint",
        )

    def test_signed_uncertainty(self):
        for path in [(10, -1), (True, 10), (-10, False)]:
            with self.assertRaises(ValueError):
                p.challenge(self.a, replace(self.b, path=path), 10, 0)
        self.assertEqual(
            p.challenge(self.a, replace(self.b, path=(-5000000, 1000000)), 1, 0),
            "contained",
        )

    def test_lag(self):
        p0 = p.packet()
        self.assertEqual(p.lag(p0), (90, 110))
        self.assertEqual(p.lag(replace(p0, direction="tx", app=(800, 820))), (80, 100))
        for kv in (
            dict(source="unknown"),
            dict(epoch=0),
            dict(raw=0),
            dict(associated=False),
            dict(active=False),
            dict(source="hardware"),
            dict(direction="other"),
            dict(app=(1001, 1000)),
            dict(raw=2000),
        ):
            with self.assertRaises(ValueError):
                p.lag(replace(p0, **kv))

    def test_cross(self):
        with self.assertRaises(ValueError):
            p.lag(
                replace(
                    p.packet(),
                    source="hardware",
                    raw=50,
                    direction="tx",
                    app=(800, 820),
                ),
                p.Mapping(1, 50, (870, 885), 700, 850, True),
            )
        hw = replace(p.packet(), source="hardware", raw=50)
        mapper = p.Mapping(1, 50, (870, 885), 950, 1200, True)
        self.assertEqual(p.lag(hw, mapper), (105, 140))
        for kv in (
            dict(epoch=2),
            dict(raw=51),
            dict(available=1011),
            dict(expires=1010),
            dict(independent=False),
        ):
            with self.assertRaises(ValueError):
                p.lag(hw, replace(mapper, **kv))
        with self.assertRaises(ValueError):
            p.lag(p.packet(), mapper)

    def test_control(self):
        c = p.controls()
        self.assertEqual(c["delayed"]["queued_difference_ticks"], 0)
        self.assertEqual(c["delayed"]["relabeled_difference_ticks"], 20000)
        self.assertEqual(c["delayed"]["missing"], 1)
        self.assertFalse(c["qualified"])
