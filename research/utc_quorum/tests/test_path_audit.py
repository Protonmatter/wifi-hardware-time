"""Offline path scopes, non-coincident sessions and missing-evidence denominators."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.test_admission import V1
from tests.test_joint_clock import fixture, fake_settle, simulated_session
from verification import path_audit as a


class Replay(unittest.TestCase):
    def test_split_and_outside(self):
        _, net, _ = fixture()
        w = net.windows[0]
        self.assertEqual(a.radius_ns(w), 5000)
        for shift in (-2_000_000, 2_000_000):
            outside = replace(w, o_ns=w.o_ns + shift, bound_pieces=2)
            self.assertEqual(
                a.radius_ns(outside), 2_000_000 + (5000 if shift < 0 else 4000)
            )
        for bad in (
            replace(w, formed=False),
            replace(w, timescale="system"),
            replace(w, bound_lo_ns=None),
            replace(w, o_ns=True),
            replace(w, bound_hi_ns=0),
        ):
            with self.assertRaises(ValueError):
                a.radius_ns(bad)

    def test_states_and_nulls(self):
        _, net, _ = fixture()
        w = net.windows[0]
        rows = [
            replace(w, formed=False),
            replace(w, index=1, acquiring=True),
            replace(w, index=2, reacquiring=True),
            replace(w, index=3, invalidated="reset"),
            replace(w, index=4),
        ]
        data = a.screen(rows, {4})
        self.assertIsNone(data["radius_ns"]["median2"])
        self.assertEqual(data["complete"], 5)
        self.assertEqual(
            data["states"],
            dict.fromkeys(
                ("unformed", "acquiring", "reacquiring", "invalid", "link_unknown"), 1
            ),
        )
        self.assertEqual(data["within_400us"], 0)
        self.assertEqual(data["acquisition_within_400us"], 1)
        self.assertEqual(a.screen(rows, set())["within_400us"], 1)

    def test_station_delay_and_missing(self):
        _, _, station = fixture()
        # Move the grid off the synthetic one-second read times.
        track = replace(station, first=station.first + station.hz // 2)
        okay = a.station_summary(track, fake_settle)
        self.assertEqual(okay["within_300us"], 2)
        shifted = a.station_summary(station, fake_settle, offset_ms=500)
        self.assertEqual(shifted["delivery_ns"], okay["delivery_ns"])
        with self.assertRaises(ValueError):
            a.station_summary(track, fake_settle, offset_ms=-1)

        def late(*args, **kwargs):
            result = fake_settle(*args, **kwargs)
            result.settled_at_qpc += 4 * station.hz
            return result

        bad = a.station_summary(track, late)
        self.assertEqual(bad["states"], {"stale_delivery": 2})
        self.assertIsNone(bad["half_span_ns"]["median2"])
        missing = replace(track, samples=track.samples[:4])
        self.assertEqual(
            a.station_summary(missing, fake_settle)["states"], {"unbracketed": 2}
        )
        with self.assertRaises(ValueError):
            a.station_summary(replace(track, hz=0), fake_settle)

    def test_matching_input_hashes(self):
        _, _, station = fixture()
        with (
            patch.object(a, "upstream"),
            patch.object(a, "load_station") as loader,
            patch.object(a, "station_summary", return_value={"evidence": "x"}),
        ):
            for n in (1, 4, 6):
                with self.assertRaisesRegex(ValueError, "five distinct"):
                    a.analyze(Path(), [Path()] * n, Path(), Path())
            tracks = [
                replace(station, marker=str(i), digests={"raw-timing.jsonl": str(i)})
                for i in range(5)
            ]
            for copy in (
                replace(
                    tracks[0],
                    marker="different",
                    digests={"raw-timing.jsonl": "0", "workload.json": "x"},
                ),
                replace(tracks[0], digests={"raw-timing.jsonl": "new"}),
            ):
                loader.side_effect = tracks[:4] + [copy]
                with self.assertRaisesRegex(ValueError, "distinct"):
                    a.analyze(Path(), [Path()] * 5, Path(), Path())
            loader.side_effect = tracks
            with (
                patch.object(
                    a, "pilot", side_effect=[dict(evidence="a"), dict(evidence="b")]
                ),
                self.assertRaisesRegex(ValueError, "changed"),
            ):
                a.analyze(Path(), [Path()] * 5, Path(), Path())

    def test_complete_network_and_legacy_separation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            simulated_session(root)
            path = root / "demo.jsonl"
            data = a.pilot(path, 60)
            self.assertEqual(data["complete"], 1)
            self.assertEqual(data["states"], {"acquiring": 1})
            self.assertEqual(
                data["source_widths_ns"]["total"]["n"],
                data["windows"][0]["bound_voters"],
            )
            self.assertGreater(data["source_widths_ns"]["total"]["n"], 0)
            with self.assertRaises(ValueError):
                a.legacy_hour(path)
            old = root / "legacy.jsonl"
            old.write_bytes((json.dumps(V1) + "\n").encode())
            self.assertEqual(a.legacy_hour(old)["timescale"], "system")
            with self.assertRaises((ValueError, OSError)):
                a.pilot(old, 60)
