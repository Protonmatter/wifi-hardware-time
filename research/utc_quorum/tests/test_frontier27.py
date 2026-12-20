"""Independent P26 column, interval, deadline and queue frontier controls."""

from dataclasses import replace
import json
import os
from pathlib import Path
import random
import shutil
import tempfile
import unittest
from unittest.mock import patch

from clock_observer import frontier27 as f, labels22, pace23, scan26 as prior
from verification import frontier27 as study, ledger26, native26, scan26


def line() -> str:
    # The ready mark is intentionally much larger than the computed mark.
    # Using column 6 as the computation start would produce a negative cost.
    return "E 1 100 100 200 1 99999 201 204 1 205 1 ok 1000 1200 2 210 211 201 1 0 ok"


class Frontiers(unittest.TestCase):
    def test_write_once_generated_report(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "generated.json"
            with patch("sys.argv", ["frontier27", "--simulate", "--output", str(target)]):
                self.assertEqual(study.main(), 0)
                data = json.loads(target.read_bytes())
                self.assertEqual(data["controls"]["queue_cases"], 25050)
                self.assertFalse(data["qualified"])
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(study.main(), 2)

    def test_columns_and_corruption(self):
        row = f.parse_event(line())
        self.assertEqual((row.to_scan, row.processing, row.to_push), (1, 3, 1))
        self.assertTrue(row.credited)
        self.assertEqual(row.disposition, "early")
        for field, replacement in (
            (7, "205"), (8, "200"), (10, "203"),
            (18, "202"), (19, str(2**16)), (20, "1"),
        ):
            parts = line().split()
            parts[field] = replacement
            with self.subTest(field=field), self.assertRaises(ArithmeticError):
                f.parse_event(" ".join(parts))
        for changed in (line() + " 0", line().replace(" 201 204 ", " 201  204 "),
                        line().replace(" ok 1000 ", " bad 1000 ")):
            with self.assertRaises((ValueError, ArithmeticError)):
                f.parse_event(changed)

    def test_exact_integer_projection_matches_prior_oracle(self):
        rng = random.Random(271)
        for _ in range(150):
            x = rng.randrange(5_000, 200_000)
            n = rng.randrange(1, 5)
            first = x - 3_000
            points = []
            for i in range(n):
                lo = first + i * 2_000
                hi = lo + rng.randrange(0, 500)
                word = 100_000 + (lo - x) // 10 + rng.randrange(-200, 201)
                points.append((lo, hi, word))
            radius = rng.choice((100, 250, 500))
            got = f.interval(tuple(points), x, radius)
            anchors = tuple(labels22.exact.Anchor(2*a, 2*b, w)
                            for a, b, w in points)
            exact = labels22.exact.interval(anchors, x, "intersection")
            if exact is None:
                self.assertEqual(got[0], "contradiction")
            else:
                low, high = (int(v * labels22.exact.US) for v in exact)
                state = "wide" if high - low >= (2*radius - 1) * f.US_PS else "ok"
                self.assertEqual(got, (state, low, high) if state == "ok"
                                 else (state, 0, 0))

    def test_strict_deadline_and_queue_ties(self):
        event = replace(f.parse_event(line()), done=5_000_099)
        self.assertTrue(f.credit(event, "ok"))
        self.assertFalse(f.credit(event, "ok", 1))
        self.assertTrue(f.credit_with_saved_queue_wait(event, "ok", 5))
        self.assertFalse(f.credit_with_saved_queue_wait(event, "ok", 6))
        with self.assertRaises(ValueError):
            f.credit_with_saved_queue_wait(replace(event, pop=event.push-1),
                                           "ok", 1)
        self.assertFalse(f.credit(event, "wide"))
        self.assertFalse(f.credit(event, "ok", contradiction=True))
        for margin in (-1, 0, 1):
            for order in ("push-first", "pop-first"):
                measured, free = f.queue_margin(1_000 + margin, 1_000, 0, 0, order)
                self.assertEqual(measured, margin)
                self.assertEqual(free, margin > 0 or margin == 0 and order == "pop-first")
        self.assertEqual(f.queue_margin(900, 1_000, 500, 500, "pop-first"),
                         (-100, False))
        self.assertEqual(f.queue_margin(900, 1_000, 100, 0, "push-first"),
                         (0, False))
        self.assertEqual(f.queue_margin(900, 1_000, 101, 0, "push-first"),
                         (1, True))


@unittest.skipUnless(
    shutil.which("cl.exe" if os.name == "nt" else "c++"), "C++17 required"
)
class NativeColumns(unittest.TestCase):
    def test_generated_p26_event_matches_independent_parser(self):
        t = scan26.cases()["budget_at"]
        with native26.build() as exe:
            wire = native26.invoke(exe, t.request())
        checked = prior.audit(t, wire, request=t.request())
        independent = study._trial(t, wire, checked)
        self.assertEqual(independent["fixed"], checked["same_receipts"])
        words = next(s for s in wire.splitlines() if s.startswith("E "))
        event = f.parse_event(words)
        original = pace23._row(" ".join(words.split()[:18]))
        self.assertEqual((event.identity, event.x, event.low, event.high),
                         (original.id, original.x, original.low, original.high))
        self.assertEqual(event.disposition, original.disposition)
        self.assertEqual(event.computed - event.begin, event.processing)

    @unittest.skipUnless(os.name == "nt", "fixed-drive ledger fixture")
    def test_sealed_ledger_rejects_missing_extra_and_changed_trace(self):
        t = scan26.cases()["budget_at"]
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / "ledger"
            with native26.build() as exe:
                binding = {"source": "generated"}
                timing = ledger26.collect(
                    exe, folder, None, binding, {"a": t.request()},
                    lambda _name, wire, request: prior.audit(t, wire, request=request),
                    lambda: None,
                )
                report = {"binding": binding, "timing": timing}
                self.assertEqual(len(study._sealed(
                    folder, timing["manifest"], report, {"a": t}
                )), 1)
                extra = folder / "unexpected.txt"
                extra.write_bytes(b"x")
                with self.assertRaises(ValueError):
                    study._sealed(folder, timing["manifest"], report, {"a": t})
                extra.unlink()
                trace = folder / "a.txt"
                trace.write_bytes(trace.read_bytes() + b"x")
                with self.assertRaises(ValueError):
                    study._sealed(folder, timing["manifest"], report, {"a": t})
                trace.unlink()
                with self.assertRaises(ValueError):
                    study._sealed(folder, timing["manifest"], report, {"a": t})


if __name__ == "__main__":
    unittest.main()
