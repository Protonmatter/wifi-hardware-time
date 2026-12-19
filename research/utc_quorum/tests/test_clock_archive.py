"""Portable parser tests and compiled controls. Never open a real trace in CI."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
import unittest
from uuid import UUID

from verification import clock_archive as ca


class Archive(unittest.TestCase):
    def test_plain_fresh_outputs_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "new.json"
            self.assertEqual(ca.output_path(p), p)
            p.write_bytes(b"keep")
            for invalid in (
                p,
                Path(d) / "data:stream",
                Path(r"\\example\share\new.json"),
            ):
                with self.assertRaises(ValueError):
                    ca.output_path(invalid)
            self.assertEqual(p.read_bytes(), b"keep")

    def test_mirror_size_and_late_byte(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a", Path(d) / "b"
            block = b"x" * (1 << 20)
            a.write_bytes(block + b"a")
            self.assertFalse(ca.same_bytes(a, a))
            for tail, expected in [
                (b"a", True),
                (b"", False),
                (b"b", False),
                (b"ab", False),
            ]:
                b.write_bytes(block + tail)
                self.assertEqual(ca.same_bytes(a, b), expected)

    def test_catalog_requires_complete_unique_review(self):
        rows = [b"VERSION:268535144"] + [
            f"{i},I,[ unit.c : 10 ] generated".encode() for i in ca.ROLES
        ]
        self.assertEqual(len(ca.definitions(b"\r\n".join(rows))), 20)
        for bad in (
            rows[:-1],
            rows + [rows[2]],
            rows[1:],
            [*rows[:-1], b"25950,broken"],
        ):
            with self.assertRaises(ValueError):
                ca.definitions(b"\n".join(bad))

    def test_full_width_fields(self):
        self.assertEqual(
            ca.decode(
                0, 1, b"WMI_VDEV_TSF_TSTAMP_ACTION_CMDID: vdev_id=0 tsf_action=4\0"
            )["action"],
            4,
        )
        self.assertEqual(
            ca.decode(
                1, 1, b"OL: receive WMI_VDEV_TSF_REPORT_EVENTID on 0, tsf: 2 1\0"
            )["tsf_raw"],
            2**32 + 2,
        )
        self.assertEqual(
            ca.decode(2, 1, b"OL: g_tsf: -1 -1; soc_timer: 8 4\0")["g_tsf_raw"],
            2**64 - 1,
        )
        self.assertEqual(
            ca.decode(3, 1, b"OL: set vdev-0 tsf_delay=1\r\n\0")["tsf_delay_raw"], 1
        )

    def test_invalid_fields_never_default(self):
        stem = b"OL: g_tsf: 0 0; soc_timer: 1 "
        for suffix in (
            b"3",
            b"3\0\0",
            b"3\0x",
            b"\0",
            b"-1\0",
            b"4294967296\0",
            b"0.0\0",
        ):
            self.assertIsNone(ca.decode(2, 1, stem + suffix))
        for invalid in (True, 4, -1):
            with self.assertRaises(ValueError):
                ca.decode(invalid, 1, b"message\0")

    def test_reconcile_all_events_and_loss(self):
        payload = b"OL: set vdev-0 tsf_delay=1\0"
        n = len(payload)
        obj = dict(
            header=[1, 10000000, 425, 0],
            status=[0, 0],
            events=2,
            buckets=[[UUID(ca.WLAN).bytes_le.hex(), 1, 0, 2, 2 * n, n, n, 0, 0]],
            selected=[[3, 10, 0, payload.hex()]],
            markers=dict.fromkeys(ca.MARKERS, 0),
        )
        result = ca.summarize(obj, None)
        self.assertEqual(result["sidecar"], "absent")
        self.assertEqual(result["unsupported"], 1)
        self.assertEqual(result["header"]["events_lost"], 425)
        side = b"".join(
            ca.encode(x)
            for x in [result["header"], ca.decode(3, 10, payload), result["summary"]]
        )
        self.assertEqual(ca.summarize(obj, side)["sidecar"], "match")
        self.assertEqual(
            ca.summarize(obj, side.replace(b"425", b"0"))["sidecar"], "different"
        )
        for change in (
            dict(status=[1, 0]),
            dict(events=1),
            dict(markers={}),
            dict(buckets=obj["buckets"] * 2),
        ):
            with self.assertRaises(ValueError):
                ca.summarize({**obj, **change}, side)
        for ext, tail in [(1, b""), (0, b"\0"), (0, b"x")]:
            obj["selected"] = [[3, 10, ext, (payload + tail).hex()]]
            result = ca.summarize(obj, side)
            self.assertEqual(result["unresolved_candidates"], 1)
            self.assertEqual(result["sidecar"], "different")

    @unittest.skipUnless(ca.compiler(), "C++17 compiler unavailable")
    def test_native_markers_and_refusal(self):
        with ca.build() as exe:
            for arg in ("relative.etl", "--live", r"\\example\path\trace.etl"):
                job = subprocess.run([exe, arg], capture_output=True, timeout=10)
                self.assertEqual((job.returncode, job.stdout), (2, b""))
