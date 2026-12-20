"""Withheld observation and prospective reference controls."""

from __future__ import annotations
from dataclasses import replace
import json
from pathlib import Path
import unittest
from verification import study20, holdout22 as cli
from clock_observer import holdout22 as model
from clock_observer.joint_fit import Point


class Holdout(unittest.TestCase):
    def test_shift_does_not_wrap_at_uint64_boundary(self):
        for value in (2**64 - 1 - 10000, 2**64 - 10000, 2**64 - 1):
            a = model.exact.Anchor(0, 0, value)
            s = model.fifo.Slice(0, 11, "active", (1,), (a,))
            self.assertEqual(
                model.classify([s], [0], Point(0, 10, value, 7)),
                ("contained", "disjoint"),
            )

    def test_mixed_intervals_are_inconclusive(self):
        parts = [
            model.fifo.Slice(0, 5, "active", (1,), (model.exact.Anchor(0, 0, 1000),)),
            model.fifo.Slice(
                5, 11, "active", (2,), (model.exact.Anchor(10, 10, 2000),)
            ),
        ]
        self.assertEqual(
            model.classify(parts, [0, 5], Point(0, 10, 1000, 7)),
            ("overlap", "disjoint"),
        )

    def test_interval_not_midpoint(self):
        anchors = (model.exact.Anchor(0, 0, 1000),)
        for word, expected in [
            (975, "contained"),
            (1025, "contained"),
            (1026, "overlap"),
            (1027, "disjoint"),
        ]:
            self.assertEqual(model.compare_word(anchors, 0, 1, word), expected)
        self.assertEqual(model.compare_word(anchors, 0, 1000, 1040), "overlap")
        with self.assertRaises(ValueError):
            model.compare_word(anchors, 0, 0, 1050)

    def test_full_bracket_required(self):
        a = model.exact.Anchor(0, 0, 1000)
        p = Point(0, 10, 1000, 7)
        s = model.fifo.Slice(0, 11, "active", (1,), (a,))
        self.assertEqual(model.classify([s], [0], p), ("contained", "disjoint"))
        self.assertEqual(
            model.classify([replace(s, stop=10)], [0], p), ("incomplete", "incomplete")
        )
        bad = replace(s, anchors=(a, model.exact.Anchor(20, 20, 1100)))
        self.assertEqual(
            model.classify([bad], [0], p), ("contradiction", "contradiction")
        )

    def test_held_out_word_cannot_change_fit(self):
        original = study20.generated(True)
        rows = list(original.events)
        first = rows[0]
        self.assertIsNotNone(first.p)
        rows[0] = replace(first, p=replace(first.p, tsf=first.p.tsf + 10000))
        alternate = replace(original, events=tuple(rows))
        keep, x = model.split(original, 0)
        again, y = model.split(alternate, 0)
        self.assertEqual(keep, again)
        self.assertNotEqual(x, y)
        self.assertEqual(sum(e.p is None for e in keep.events), 1)
        self.assertTrue(all(p not in [e.p for e in keep.events] for p in x))
        with self.assertRaises(ValueError):
            model.split(original, 5)

    def test_calibration_is_not_granted(self):
        profile = json.loads(
            (
                Path(cli.__file__).parents[1] / "docs" / "PROFILE-B14.22.json"
            ).read_bytes()
        )
        self.assertFalse(profile["authority_to_acquire"])
        self.assertEqual(profile["width_strict_us"], 2 * profile["radius_us"] - 1)
        self.assertEqual(
            (
                profile["lag_ticks"],
                profile["validation_ticks"],
                profile["queue_capacity"],
            ),
            (model.fifo.LAG, model.fifo.DELAY, 16),
        )
        self.assertEqual(model.FOLDS, profile["development_folds"])
        r = model.audit(study20.generated(False))
        self.assertEqual(r["total"], 24)
        self.assertEqual(r["original"]["contained"], 22)
        self.assertEqual(r["shifted"]["disjoint"], 22)
