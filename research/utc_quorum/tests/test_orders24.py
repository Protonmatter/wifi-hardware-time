"""A second enumeration by independent insertions into transaction gaps."""

from itertools import combinations_with_replacement
import unittest
from verification import orders24 as model


class ModelTests(unittest.TestCase):
    def test_complete_legal_order_set(self):
        expected = set()
        for i, p, a in combinations_with_replacement(range(9), 3):
            if 0 < a < 6:
                continue
            seq = list("LHWFKURX")
            for index, key in ((a, "A"), (p, "P"), (i, "I")):
                seq.insert(index, key)
            for e in range(12):
                expected.add("".join(seq[:e] + ["E"] + seq[e:]))
        rows = list(model.orders())
        self.assertEqual(len(rows), len(expected))
        self.assertEqual(set(rows), expected)

    def test_effect_after_an_honest_reply(self):
        obj = model.study()
        self.assertEqual(obj["counts"]["guarded_stale_at_observation"], 0)
        self.assertGreater(obj["counts"]["control_stale_at_observation"], 0)
        for seq in obj["examples"].values():
            self.assertEqual(model.run(seq, True), (True, True))

    def test_signal_and_clock_cutoffs(self):
        self.assertEqual(model.run("LHWIPEFKUARX", True), (False, False))
        self.assertEqual(model.run("LHWIPFKUARXE", True), (False, False))
        self.assertEqual(model.run("LHWIPFKUARXE", False), (True, True))
        self.assertEqual(model.run("LHWFIPKUARXE", True), (True, True))
        self.assertEqual(model.run("LHWFEKURXIPA", True), (False, False))
