"""B14.4B timing identities, frozen delay models and conditional scores."""

from dataclasses import replace
from fractions import Fraction as F
import unittest

from clock_observer import capture_phase as cp, soc_clock as sc


def sample(i, width=2300, *, extra=0):
    c = 10_000_000 + i * 10_000_380 + extra
    tag = sc.Tag(
        i + 1,
        c - 300,
        c + width,
        c + width + 240_000,
        c,
        1_000_000 + i * 999_995,
        1_000_000 + i * 1_000_000,
    )
    return cp.Timing(
        tag,
        c + 3000,
        c + 4000,
        c + width + 190_000,
        c + width + 240_000,
        c + width + 245_000,
    )


def changing(n=100):
    # Known 1/4 change share, with an unknown constant placement delay.
    return [
        sample(i, 2300 + 4 * ((i * 17) % 53), extra=-((i * 17) % 53)) for i in range(n)
    ]


class Timeline(unittest.TestCase):
    def test_overlap_identity_and_tail(self):
        rows = changing()
        report = cp.latencies(rows)
        self.assertEqual(report["submit_to_command"]["median_ns"], 30000)
        self.assertEqual(report["report_to_receipt"]["p95_ns"], 19_000_000)
        self.assertEqual(report["receipt_to_delay"]["max_ns"], 5_000_000)
        self.assertEqual(report["delay_after_processing"], 0)
        self.assertEqual(report["report_before_completion"], len(rows))
        t = rows[1]
        rows[1] = replace(t, processed=t.receipt + 1, completed=t.tag.command + 10)
        sw = cp.latencies(rows)
        self.assertEqual(sw["delay_after_processing"], 1)
        self.assertEqual(sw["report_before_completion"], len(rows) - 1)
        self.assertEqual(rows[1].available, t.delay)

    def test_timeline_malformed(self):
        t = sample(1)
        for key, bad in (
            ("receipt", t.tag.hi - 1),
            ("delay", t.receipt - 1),
            ("processed", t.controller - 1),
            ("completed", t.controller + 1),
            ("completed", True),
            ("tag", replace(t.tag, ready=t.delay - 1)),
            ("processed", 10**11),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                cp.latencies([sample(0), replace(t, **{key: bad}), sample(2)])

    def test_previous_beacon_only(self):
        rows = changing(4)
        at = rows[1].tag.lo
        before = [(at - 1, 950000)]
        match = cp.triples(rows, before)
        self.assertEqual(match, cp.triples(rows, before + [(rows[-1].tag.lo, 123)]))
        self.assertTrue(match[0].cached)
        self.assertFalse(cp.triples(rows, [(at, 950000)])[0].cached)

    def test_gap_and_split_no_crossing(self):
        rows = changing()
        self.assertEqual(len(cp.triples(rows, [])), 98)
        self.assertEqual(len(cp.triples(rows[:50], [])), 48)
        del rows[32]
        self.assertEqual(len(cp.triples(rows, [])), 95)
        a, b = cp.partition(rows, [])
        self.assertEqual((len(a), len(b)), (45, 48))


class Prediction(unittest.TestCase):
    def test_exact_known_share(self):
        rows = changing()
        train, test = cp.partition(rows, [])
        models = cp.learn(train)
        self.assertEqual(models["fraction"]["width"], F(1, 4))
        a = cp.evaluate(models, test)
        self.assertEqual(a["methods"]["fraction"]["point"]["max_ns"], 0)
        self.assertEqual(a["methods"]["fraction"]["upper"]["max_ns"], 2101)
        self.assertEqual(a["necessary_fraction"]["feasible"], True)

    def test_fixed_fraction_empty_and_flat(self):
        x = cp.triples(changing(), [])[0]
        self.assertFalse(cp.consistency([replace(x, z=10**10)])["feasible"])
        flat = cp.triples([sample(i) for i in range(12)], [])
        self.assertEqual(cp.consistency(flat)["informative"], 0)
        self.assertNotIn("fraction", cp.learn(flat))
        with self.assertRaises(ValueError):
            cp.learn([])

    def test_weights_frozen_before_evaluation(self):
        rows = changing()
        left, right = cp.partition(rows, [])
        models = cp.learn(left)
        rows[-1] = sample(99, width=7500, extra=-250)
        new_left, new_right = cp.partition(rows, [])
        self.assertEqual(cp.learn(new_left), models)
        self.assertNotEqual(right, new_right)
        self.assertNotEqual(cp.evaluate(models, right), cp.evaluate(models, new_right))

    def test_multiple_features_and_zero_columns(self):
        x = cp.triples(changing(), [])[0]
        rows = [replace(x, z=1000, values=(20, 0, 0, 0, 0, 0, 0, 0)) for _ in range(3)]
        fit = cp.ridge(rows, cp.NAMES)
        self.assertEqual(fit, {"width": F(5000, 101)})
        self.assertEqual(cp.ridge(rows, ("submit",)), {})
        with self.assertRaises(ValueError):
            cp.ridge(rows, ("width", "width"))

    def test_common_phase_translation(self):
        rows = changing()
        shifted = [
            replace(t, tag=replace(t.tag, soc=t.tag.soc + 100, tsf=t.tag.tsf + 100))
            for t in rows
        ]
        self.assertEqual(cp.triples(rows, []), cp.triples(shifted, []))

    def test_target_counters_excluded_from_features(self):
        rows = changing(30)
        old = cp.triples(rows, [])
        last = rows[-1]
        rows[-1] = replace(
            last, tag=replace(last.tag, soc=last.tag.soc + 60, tsf=last.tag.tsf - 50)
        )
        new = cp.triples(rows, [])
        self.assertEqual(old[-1].values, new[-1].values)
        self.assertNotEqual(old[-1].z, new[-1].z)
        self.assertEqual(old[:-1], new[:-1])

    def test_ten_percent_inclusive_and_tail_veto(self):
        example = cp.triples(changing(3), [])[0]

        def point(target):
            return replace(
                example, z=target, allowance=10, values=(0, 10, 0, 0, 0, 0, 0, 0)
            )

        models = {k: {"width": F(0)} for k in cp.FIXED}
        models["test"] = {"submit": F(1)}
        good = [point(90)] * 20
        self.assertTrue(cp.evaluate(models, good)["methods"]["test"]["advance"])
        self.assertFalse(
            cp.evaluate(models, good + [point(-90)])["methods"]["test"]["advance"]
        )
        self.assertFalse(
            cp.evaluate(models, [point(91)] * 20)["methods"]["test"]["advance"]
        )
