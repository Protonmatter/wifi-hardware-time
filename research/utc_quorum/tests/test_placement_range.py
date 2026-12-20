"""Exhaustive lattice paths independent of the real-valued state solver."""

from itertools import product
import random
import unittest
from clock_observer import placement_range as pr
from tests.test_placement_states import observations


class RangeTests(unittest.TestCase):
    def test_exact_paths(self):
        gen = random.Random(144)
        count = 0
        for _ in range(160):
            n = 5
            box = []
            for i in range(n):
                lo = 4 * i + gen.randrange(4)
                box.append((lo, lo + gen.randrange(1, 5)))
            span = [(2, 5)] * (n - 1)
            markers = {0: 1, 2: 10, 4: 16 + gen.randrange(3)}
            valid = [
                x
                for x in product(*(range(lw, h + 1) for lw, h in box))
                if all(2 <= b - a <= 5 for a, b in zip(x, x[1:]))
            ]
            if not valid:
                with self.assertRaises(ValueError):
                    pr.ranges(box, span, markers)
                continue
            count += 1
            sizes = []
            for x in valid:
                a = [x[i] - z for i, z in markers.items()]
                sizes.append(max(a) - min(a))
            widths = []
            for i in markers:
                a = [[x[i] for x in valid if x[0] == b] for b in {x[0] for x in valid}]
                widths.append(max(max(vals) - min(vals) for vals in a))
            v = pr.ranges(box, span, markers)
            self.assertEqual((v["min_span"], v["max_span"]), (min(sizes), max(sizes)))
            self.assertEqual(v["after_first"], widths)
        self.assertGreater(count, 100)

    def test_missing_state_and_singleton(self):
        v = pr.ranges([(0, 50)], [], {0: 10})
        self.assertEqual(v["min_span"], 0)
        self.assertEqual(v["max_span"], 0)
        self.assertEqual(v["after_first"], [0])
        with self.assertRaises(ValueError):
            pr.ranges([(1, 1)], [], {})

    def test_same_history_can_have_both(self):
        v = pr.ranges([(0, 100), (100, 200)], [(80, 170)], {0: 0, 1: 100})
        self.assertEqual((v["min_span"], v["max_span"]), (0, 70))
        self.assertEqual(v["after_first"], [0, 90])

    def test_rolling_pair_limits(self):
        seq = observations(100)
        controls = pr.local(seq)
        own = controls["225"]["5"]
        self.assertEqual(own["pairs"], 485)
        self.assertEqual(own["supported"], 485)
        self.assertIsNone(own["slope_micro"])
        self.assertEqual(controls["275"]["5"]["pairs"], 0)
        self.assertIsNone(controls["interleaved"]["lower_span"])
        self.assertGreater(controls["split"]["pairs"], 0)

    def test_reuse_and_loss(self):
        seq = observations(100)
        a = pr.transfer(seq, 0, 1010000000, 5, None)
        b = pr.transfer(seq, 0, 1010000000, 5, 10)
        self.assertEqual(a["selected"], 20)
        self.assertEqual(b["selected"], 100)
        self.assertEqual(b["ties"], 10)
