"""Generated transport, boundary and decoder checks. No real ETLs."""

from __future__ import annotations
import subprocess
import unittest

from clock_observer import source_discrimination as sd
from verification import scan_archive as sa


class Scan(unittest.TestCase):
    def test_command_exclusion_and_ties(self):
        t = sd.MS
        self.assertEqual(
            sd.candidates([1, 2, 2 + 20 * t, 3 + 20 * t], [2], 20), [1, 3 + 20 * t]
        )
        with self.assertRaises(ValueError):
            sd.candidates([2, 2], [], 20)

    def test_template_at_boundaries(self):
        t = sd.MS
        for x, y in [(0, 450), (100, 650), (100, 550)]:
            s, pairs = sd.template([0], [x * t, y * t], (0, 650 * t))
            self.assertEqual((s["matched"], pairs), (1, [(0, x * t, y * t)]))
            self.assertEqual(
                sd.template([0], [x * t, y * t], (0, 650 * t - 1))[0]["censored"], 1
            )
        for rr in (
            [0, 450 * t - 1],
            [1, 550 * t + 2],
            [100 * t + 1, 551 * t],
            [1, 500 * t, 510 * t],
        ):
            self.assertEqual(sd.template([0], rr, (0, 650 * t))[0]["other"], 1)

    def test_missing_members_and_reused_candidates(self):
        t = sd.MS
        s, _ = sd.template(
            [0, 1000 * t, 2000 * t], [1000 * t, 2000 * t, 2500 * t], (0, 3000 * t)
        )
        self.assertEqual((s["empty"], s["single"], s["matched"]), (1, 1, 1))
        s, _ = sd.template([0, 1], [10 * t, 500 * t], (0, 1000 * t))
        self.assertEqual((s["shared"], s["matched"]), (2, 0))
        s, _ = sd.template([0, 200 * t], [10 * t, 500 * t], (0, 1000 * t))
        self.assertEqual(s["matched"], 0)

    def test_censored_window_cannot_own_or_hide_competing_candidates(self):
        t = sd.MS
        s, _ = sd.template([1000 * t, 1500 * t], [1050 * t, 1550 * t], (0, 1800 * t))
        self.assertEqual((s["matched"], s["censored"], s["shared"]), (0, 1, 1))
        s, _ = sd.template([19 * t], [50 * t, 550 * t], (0, 800 * t), lookback=20)
        self.assertEqual(s["censored"], 1)
        r = sd.relationships([1000 * t, 1500 * t], [1550 * t], (0, 650), (0, 1800 * t))
        self.assertEqual((r["unique"], r["reused"]), (0, 1))

    def test_worker_output_and_header_coverage(self):
        raw = [
            dict(
                kind="header",
                clock_type=1,
                perf_frequency_hz=10000000,
                events_lost=425,
                buffers_lost=0,
            ),
            dict(kind="command", raw_timestamp=10),
            dict(kind="report", raw_timestamp=11),
            dict(
                kind="summary",
                events=10,
                wlan_events=8,
                other_events=2,
                process_status=0,
                close_status=0,
                matches=2,
            ),
        ]
        data = b"1 10 1 0\n2 11 1 0\n3 14 1 0\n5 15 1 0\nend 10 8 4 1 10000000 425 0 8 16\n"
        starts, _, counts = sa.unpack(data, raw)
        self.assertEqual(
            (starts, counts["near_starts"], counts["loss"]), ([14], 1, 425)
        )
        for a, b in [
            (b"11", b"16"),
            (b"425", b"0"),
            (b"14", b"+1_4"),
            (b"16\n", b"16"),
            (b"16\n", b"12\n"),
            (b"end", b"missing"),
            (b"4 1 10000000", b"3 1 10000000"),
            (b"1 10 1 0", b"1 10 19 0"),
            (b"1 10 1 0", b"1 10 1 1"),
            (b"3 14 1 0", b"3 14 19 0"),
            (b"3 14 1 0", b"4 14 1 0"),
            (b"3 14 1 0", b"3 9 1 0"),
        ]:
            with self.assertRaises(ValueError):
                sa.unpack(data.replace(a, b), raw)
        with self.assertRaises(ValueError):
            sa.unpack(b"", raw)

    @unittest.skipUnless(sa.ca.compiler(), "C++17 compiler unavailable")
    def test_native_selfcheck_and_refusal(self):
        with sa.build() as exe:
            for arg in ("--live", "relative.etl", r"\\example\share\saved.etl"):
                proc = subprocess.run([exe, arg], timeout=10, capture_output=True)
                self.assertEqual((proc.returncode, proc.stdout), (2, b""))
