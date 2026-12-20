"""B14.20B. The delivery frontier, decision and effect are distinct."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from clock_observer.correction20 import (
    Change,
    Frontier,
    Guarantee,
    Origin,
    contradicted,
    read,
)
from verification import corrections20 as c


class Chronology(unittest.TestCase):
    def setUp(self) -> None:
        self.o = Origin(12, 1, 6, 101, 10)
        self.a = Change(self.o, 102, 12, 13, -200)
        self.b = Change(self.o, 103, 14, 15, 50)
        self.f = Frontier(self.o, 103, 15, 16, True)
        self.g = Guarantee(self.f, 24, 19, 5000, True)

    def test_live_fence_and_bounded_prefix(self) -> None:
        for limit in (0, 1, 5000):
            g = replace(self.g, cumulative_ns=limit)
            for tick in range(20, 25):
                r = read(self.o, (self.a, self.b), self.f, 20, tick, g)
                self.assertEqual(
                    (r.known_ns, r.residual_ns, r.retrospective), (-150, limit, False)
                )
        empty = Frontier(self.o, 101, 11, 11, True)
        self.assertEqual(
            read(self.o, (), empty, 12, 12, Guarantee(empty, 12, 11, 0, True)).known_ns,
            0,
        )

    def test_trust_deadline_and_suffix(self) -> None:
        for g in (
            None,
            replace(self.g, trusted=False),
            replace(self.g, end=23),
            replace(self.g, ready=20),
            replace(self.g, ready=15),
            replace(self.g, frontier=replace(self.f)),
            replace(self.g, cumulative_ns=-1),
        ):
            with self.assertRaisesRegex(ValueError, "unprotected|protection"):
                read(self.o, (self.a, self.b), self.f, 20, 24, g)
        with self.assertRaises(ValueError):
            read(self.o, (self.a, self.b), self.f, 20, 19, self.g)

    def test_untrusted_or_incomplete_frontier(self) -> None:
        for f in (
            replace(self.f, through=17),
            replace(self.f, ready=20),
            replace(self.f, lost=1),
            replace(self.f, sequence=104),
            replace(self.f, trusted=False),
            replace(self.f, through=13),
        ):
            with self.assertRaises(ValueError):
                read(self.o, (self.a, self.b), f, 20, 24, replace(self.g, frontier=f))

    def test_replay_omission_and_delivery_order(self) -> None:
        for rows in (
            (self.a,),
            (self.b, self.a),
            (self.a, self.a),
            (self.a, replace(self.b, effect=11)),
            (replace(self.a, ready=16), self.b),
            (self.a, replace(self.b, ready=13)),
            (self.a, replace(self.b, ready=20)),
            (self.a, replace(self.b, sequence=105)),
            (self.a, replace(self.b, delta_ns=True)),
            (self.a, replace(self.b, delta_ns=2**63)),
        ):
            with self.assertRaises(ValueError):
                read(self.o, rows, self.f, 20, 24, self.g)

    def test_scope(self) -> None:
        for foreign in (
            replace(self.o, station=13),
            replace(self.o, bank=0),
            replace(self.o, generation=7),
            replace(self.o, tick=9),
        ):
            with self.assertRaises(ValueError):
                read(
                    self.o,
                    (self.a, replace(self.b, origin=foreign)),
                    self.f,
                    20,
                    24,
                    self.g,
                )
            with self.assertRaises(ValueError):
                read(foreign, (self.a, self.b), self.f, 20, 24, self.g)

    def test_frontier_before_action_cannot_finalize(self) -> None:
        with self.assertRaises(ValueError):
            read(self.o, (self.a, self.b), self.f, 25, 24, retrospective=True)
        with self.assertRaises(ValueError):
            read(self.o, (self.a, self.b), self.f, 25, 14, self.g, retrospective=True)
        for tick, value in ((11, 0), (12, -200), (13, -200), (14, -150), (15, -150)):
            r = read(self.o, (self.a, self.b), self.f, 25, tick, retrospective=True)
            self.assertEqual(
                (r.known_ns, r.residual_ns, r.retrospective), (value, 0, True)
            )

    def test_indistinguishable_prefix_and_late_falsification(self) -> None:
        prefix = (self.a, self.b)
        live = read(self.o, prefix, self.f, 20, 24, self.g)
        final = Frontier(self.o, 105, 27, 29, True)
        for delta in (5000, 5001, -5000, -5001):
            late = Change(self.o, 104, 24, 26, delta)
            undo = Change(self.o, 105, 25, 27, -delta)
            rows = (*prefix, late, undo)
            at = read(self.o, rows, final, 30, 24, retrospective=True)
            after = read(self.o, rows, final, 30, 25, retrospective=True)
            self.assertEqual(contradicted(live, at), abs(delta) > 5000)
            self.assertEqual(after.known_ns, live.known_ns)
            with self.assertRaises(ValueError):
                contradicted(live, after)
            with self.assertRaises(ValueError):
                contradicted(at, live)

    def test_whole_suffix_budget_not_per_change(self) -> None:
        live = read(self.o, (self.a, self.b), self.f, 20, 24, self.g)
        rows = (
            self.a,
            self.b,
            Change(self.o, 104, 21, 28, 3000),
            Change(self.o, 105, 22, 29, 3000),
        )
        final = read(
            self.o,
            rows,
            Frontier(self.o, 105, 26, 30, True),
            31,
            24,
            retrospective=True,
        )
        self.assertTrue(contradicted(live, final))


class Archive(unittest.TestCase):
    def test_ascii_wide_mixed_case_and_truncation(self) -> None:
        self.assertEqual(len(set(c.LABELS)), 32)
        for name in c.LABELS:
            narrow = name.upper().encode()
            wide = name.upper().encode("utf-16le")
            self.assertEqual(c.contexts(narrow)[name], [1, 0])
            for lead in (b"", b"!"):
                self.assertEqual(c.contexts(lead + wide)[name], [0, 1])
                self.assertEqual(c.contexts(lead + wide[:-1])[name], [0, 0])
        self.assertTrue(c.scanner())
        with patch.object(c, "SCANNER_SHA", "0" * 64), self.assertRaises(ValueError):
            c.scanner()

    def test_receipt_and_branch(self) -> None:
        receipt = (
            b"sha256\t" + c.ca.DRIVER.encode() + b"\nexample\tname\tcompleted\tcomplete"
        )
        text = " ".join(c.REPORTS["handler"][2]).encode()
        c.context_check(receipt, text, "example", "handler")
        for rec, raw in (
            (receipt + b"\n" + receipt, text),
            (receipt[1:], text),
            (receipt, text.replace(b"is null", b"\nis null")),
        ):
            with self.assertRaises(ValueError):
                c.context_check(rec, raw, "example", "handler")

    def test_catalog_require_unique_complete_signatures(self) -> None:
        rows = [f"{n},{sig},[ synthetic ]".encode() for n, (_, sig) in c.ADDED.items()]
        self.assertEqual(len(c.catalog(b"\n".join(rows))), 11)
        for subset in (
            rows[1:],
            rows + rows[:1],
            [*rows[:-1], rows[-1].replace(b"III", b"ii")],
        ):
            with self.assertRaises(ValueError):
                c.catalog(b"\n".join(subset))

    def test_trace_eligibility(self) -> None:
        markers = dict.fromkeys(c.LABELS, 0)
        old = dict(
            header=dict(
                clock_type=1, perf_frequency_hz=10, events_lost=1, buffers_lost=0
            ),
            markers=markers,
            summary={"events": 1},
            selected=1,
            decoded={"delay": 1},
        )
        raw = b"OL: set vdev-0 tsf_delay=2\0"
        data = dict(
            status=[0, 0],
            header=[1, 10, 1, 0],
            buckets=[[0, 0, 0, 1]],
            events=1,
            markers=markers,
            selected=[[3, 10, 0, raw.hex()]],
        )
        self.assertEqual(c.reconcile(data, old), {"delay": 1})
        bad: dict
        for bad in (
            dict(status=[1, 0]),
            dict(header=[1, 10, 0, 0]),
            dict(selected=[]),
            dict(selected=[[3, 10, 0, raw[:-1].hex()]]),
            dict(selected=[[3, 10, 1, raw.hex()]]),
            dict(markers={**markers, "tsf_delay=": 1}),
            dict(events=2),
        ):
            with self.assertRaises(ValueError):
                c.reconcile({**data, **bad}, old)

    def test_cli_refusal_and_simulation(self) -> None:
        with TemporaryDirectory() as d:
            output = Path(d) / "result.json"
            argv = ["study", "--output", str(output)]
            for extra in (
                [],
                ["--simulate", "--audit", d],
                [
                    "--audit",
                    d,
                    "--fixtures",
                    d,
                    "--dispatch",
                    d,
                    "--handler",
                    d,
                    "--roots",
                    d,
                    d,
                    d,
                ],
            ):
                with patch("sys.argv", argv + extra), self.assertLogs(level="ERROR"):
                    self.assertEqual(c.main(), 2)
                self.assertFalse(output.exists())
            with patch("sys.argv", argv + ["--simulate"]):
                self.assertEqual(c.main(), 0)
                raw = output.read_bytes()
                self.assertFalse(json.loads(raw)["qualified"])
                self.assertEqual(len(json.loads(raw)["controls"]["rejected"]), 11)
                with self.assertLogs(level="ERROR"):
                    self.assertEqual(c.main(), 2)
                self.assertEqual(output.read_bytes(), raw)
