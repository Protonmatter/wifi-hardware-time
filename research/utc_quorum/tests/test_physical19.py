"""Independent checks for B14.19B4–5. No hardware, socket or recording access."""

from dataclasses import replace
from fractions import Fraction as F
import json
import unittest

from clock_observer import physical19 as p
from tests.test_event_evidence18 import examples, upper
from tests.test_recent_anchors import window


def width(row: dict, age_ps: int) -> F:
    """Check both signed edges via the independent overshoot polynomial."""
    a, b = {
        "nominal": (0, 0),
        "unknown": (200, 200),
        "plus_cap": (200, -200),
        "minus_cap": (-200, 200),
    }[row["rate"]]
    placement = row["placement_us"]
    t, d = F(age_ps, p.PS), F(placement, p.US)
    return 2 * (placement + row["jump_us"]) + 1 + upper(a, t + d) + upper(b, t - d)


class IntakeTests(unittest.TestCase):
    def test_adjusted_and_clipped(self) -> None:
        x = p.example()
        self.assertEqual(p.admit([x]), [(183 * p.US, 217 * p.US)])
        self.assertEqual(
            p.admit([replace(x, lower=217 * p.US)]), [(217 * p.US, 217 * p.US)]
        )
        self.assertEqual(
            p.admit([replace(x, upper=200 * p.US)]), [(183 * p.US, 200 * p.US)]
        )
        with self.assertRaises(ValueError):
            p.admit([replace(x, lower=217 * p.US + 1)])

    def test_no_freshness_by_echo(self) -> None:
        x = p.example()
        e = x.expected
        for edge in (
            replace(e, challenge=2),
            replace(e, frame=3),
            replace(e, attempt=2),
            replace(e, direction="rx"),
            replace(e, link=4),
            replace(e, bank=5),
            replace(e, epoch=6),
            replace(e, sequence=7),
        ):
            for bad in (
                replace(x, expected=edge, observed=(edge,)),
                replace(x, observed=(edge,)),
            ):
                with self.subTest(edge=edge), self.assertRaises(ValueError):
                    p.admit([bad])
        for ledger in (
            [],
            [x, x],
            [replace(x, observed=())],
            [replace(x, observed=(x.expected, x.expected))],
            [replace(x, latch=replace(x.latch, challenge=True))],
        ):
            with self.assertRaises(ValueError):
                p.admit(ledger)

    def test_epoch_and_one_use(self) -> None:
        x = p.example()

        def next_record(edge: p.Edge) -> p.Proof:
            return replace(
                x,
                issued=1,
                word=x.word + 1,
                expected=edge,
                latch=edge,
                observed=(edge,),
            )

        y = replace(x.expected, challenge=2, sequence=7)
        self.assertEqual(len(p.admit([x, next_record(y)])), 2)
        for e in (
            replace(y, epoch=4),
            replace(y, sequence=6),
            replace(y, bank=8),
            replace(y, link=2),
            replace(y, challenge=x.expected.challenge),
        ):
            with self.assertRaises(ValueError):
                p.admit([x, next_record(e)])
        z = next_record(replace(y, epoch=6, sequence=1, bank=8))
        self.assertEqual(len(p.admit([x, replace(z, word=1)])), 2)
        with self.assertRaises(ValueError):
            p.admit([x, replace(z, word=1), next_record(replace(y, challenge=3))])

    def test_known_at_use(self) -> None:
        x = p.example()
        valid = replace(
            x,
            reference_ready=x.use,
            receipt=x.use,
            mapping_ready=x.use,
            expiry=x.use + 1,
        )
        self.assertTrue(p.admit([valid]))
        for bad in (
            replace(valid, expiry=x.use),
            replace(valid, reference_ready=x.use + 1),
            replace(valid, mapping_ready=x.use + 1),
            replace(valid, receipt=x.use + 1),
            replace(valid, valid_from=184 * p.US),
            replace(valid, path_min=x.path_max + 1),
            replace(valid, bias=-1),
            replace(valid, calibration=True),
            replace(valid, word=2**64),
            replace(valid, issued=x.lower + 1),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                p.admit([bad])
        report = p.controls()["intake"]
        self.assertFalse(report["qualified"])
        self.assertEqual(len(report["rejected"]), 15)
        self.assertEqual(report["common_bias_gap_ps"], 8 * p.US)


class ProjectionTests(unittest.TestCase):
    def test_periodic_crossings(self) -> None:
        data = p.controls()
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertEqual(len(data["periodic"]), 64)
        for row in data["periodic"]:
            start = max(10 * row["placement_us"], 10_000 * row["delay_ms"])
            self.assertEqual(row["ticks"], 5_000_000 * (1 + row["missed"]))
            self.assertEqual(row["gap"], row["ticks"] - row["guarded"])
            for key, cap in (("midpoint", 200), ("guarded", 199)):
                ps = row[key + "_stop_ps"]
                self.assertLess(width(row, ps - 1), cap)
                self.assertGreaterEqual(width(row, ps), cap)
                stop = (row[key] + start) * p.TICK
                self.assertLess(width(row, stop - p.TICK), cap)
                if row[key] < row["ticks"]:
                    self.assertGreaterEqual(width(row, stop), cap)
        values = {
            x["rate"]: x["guarded"]
            for x in data["periodic"]
            if x["placement_us"] == x["jump_us"] == 25
            and not x["missed"]
            and not x["delay_ms"]
        }
        self.assertEqual(
            values,
            dict(nominal=3699750, unknown=2449750, minus_cap=4949500, plus_cap=4949495),
        )

    def test_slew_requirement(self) -> None:
        x, y = window(0), window(1)
        y = replace(y, p=replace(y.p, tsf=x.p.tsf + 995689, soc=x.p.soc + 995793))
        k = p._lower(x, y)
        d = F("0.995828844304")
        self.assertEqual(k * d * d / 4, F("113.844304"))
        for row in p.controls()["k_limits"]:
            limit = F(row["exclusive_k_ppm_s"])
            t = F(row["last_required_age_ticks"], p.HZ)
            self.assertEqual(limit * (t * t + F(25, p.US) ** 2), 98)
            self.assertLess(limit, k)

    def test_archive_and_expiry(self) -> None:
        rows = examples()
        end = rows[-1].stop + 20
        result = p.session(rows, 0, end)
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertFalse(result["qualified"])
        self.assertEqual(result["epochs"], 1)
        self.assertEqual(result["accepted"], 3)
        self.assertEqual(len(result["coverage"]), 32)
        split = p.session([*rows[:2], replace(rows[-1], epoch=2)], 0, end)
        self.assertEqual(split["epochs"], 2)
        for bad, start, stop in (
            ([], 0, end),
            (rows, True, end),
            (rows, rows[0].p.lo + 1, end),
            (rows, 0, rows[-1].stop - 1),
            ([window(0, width=499)], 0, end),
            ([replace(rows[0], stop=rows[0].p.lo + 3 * p.HZ + 1)], 0, end + 3 * p.HZ),
            (list(reversed(rows)), 0, end),
        ):
            with self.assertRaises(ValueError):
                p.session(bad, start, stop)

    def test_every_tick_around_off_grid_crossing(self) -> None:
        # Synthetic three-window replay with a 1 ps non-grid placement.
        c = 3 * p.TICK + 1
        q = 4_949_996
        end = q + 30
        events = [
            (c, q, q + 12),
            (q * p.TICK, q + 14, q + 15),
            ((q + 15) * p.TICK, q + 18, end),
        ]
        for row in p._scores(events, q, end):
            positions = set()
            for center, start, stop in events:
                for tick in range(start, stop):
                    age = tick * p.TICK - center
                    if (
                        age >= max(row["placement_us"] * p.US, row["delay_ms"] * 10**9)
                        and width(row, age) < 199
                    ):
                        positions.add(tick)
            self.assertEqual(row["guarded"], len(positions))
            markers = [q - 1, *sorted(positions), end]
            self.assertEqual(
                row["gap"], max(b - a - 1 for a, b in zip(markers, markers[1:]))
            )
