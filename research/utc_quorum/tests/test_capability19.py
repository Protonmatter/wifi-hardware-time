"""Synthetic API output only. Never compile or execute an interface query."""

from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import unittest

from verification import capability19 as c


def caps(hw=(), sw=()):
    return dict(
        hardware_clock_frequency_hz="10000000",
        supports_cross_timestamp=0,
        hardware_capabilities={k: int(k in hw) for k in c.PTP + c.GENERAL},
        software_capabilities={k: int(k in sw) for k in c.GENERAL},
    )


def record():
    d = dict(
        index=9,
        guid="00000000-0000-0000-0000-000000000001",
        luid="901",
        driver=c.DRIVER,
        version="1.0.4374.1300",
        physical_entries=2,
        up=1,
        ethernet_up=0,
        keywords=dict.fromkeys(c.KEYS),
    )
    rows = [
        dict(
            schema="ndis-query/v1",
            operation=op,
            interface_index=9,
            interface_guid=d["guid"],
            interface_luid="901",
            oid=f"0x{0x00a00001+i:08x}",
            qpc_frequency_hz="10000000",
            qpc_before=str(i * 100),
            qpc_after=str(50 + i * 100),
            markers_requested=False,
            activity_id=f"00000000-0000-0000-0000-00000000000{i+2}",
            pid=200,
            tid=201,
            kernel_activity_binding_established=False,
            marker_begin_status=0,
            marker_end_status=0,
            activity_restore_status=0,
            unregister_status=0,
            return_code=23,
            values=None,
        )
        for i, op in enumerate(c.OPS)
    ]
    return dict(
        schema="wht/adapter-read-v1",
        before=d,
        after=dict(d),
        sources=c.pins(),
        image=c.IMAGE,
        records=rows,
    )


def read(info):
    data = c.encode(info)
    return c.replay(data, c.sha(data))


class Capability(unittest.TestCase):
    def test_distinct_states(self):
        for rc, status in [(23, "query_error"), (50, "not_supported")]:
            v = c.api(rc, None)
            self.assertEqual(v["state"], status)
            self.assertIsNone(v["values"])
        v = c.api(0, caps())
        m = c.matrix(v, v)
        self.assertEqual(len(m["flags"]), 14)
        self.assertTrue(all(r["active"] == 0 for r in m["flags"]))
        for rc, x in [(23, caps()), (0, None), (False, caps()), (0, {})]:
            with self.assertRaises(ValueError):
                c.api(rc, x)

    def test_protocol(self):
        ptp = c.api(0, caps(("ptp_ipv4_event_receive",)))
        m = c.matrix(ptp, ptp)
        self.assertEqual(
            [k["flag"] for k in m["flags"] if k["active"]], ["ptp_ipv4_event_receive"]
        )
        self.assertIsNone(m["provenance"])
        both = c.api(0, caps(c.GENERAL, c.GENERAL))
        hw = c.api(0, caps(c.GENERAL))
        self.assertFalse(c.matrix(both, hw)["qualified"])
        for a, b in [(both, both), (ptp, hw)]:
            with self.assertRaises(ValueError):
                c.matrix(a, b)

    def test_bad_snapshot(self):
        original = record()
        for k, v in [
            ("luid", "902"),
            ("driver", ""),
            ("index", True),
            ("physical_entries", 0),
        ]:
            bad = deepcopy(original)
            bad["after"][k] = v
            with self.assertRaises(ValueError):
                read(bad)
        for k, v in [
            ("interface_luid", "902"),
            ("interface_index", 9.0),
            ("operation", "cross"),
            ("return_code", True),
            ("qpc_before", "49"),
            ("qpc_frequency_hz", "1"),
            ("markers_requested", True),
            ("unregister_status", 1),
        ]:
            bad = deepcopy(original)
            bad["records"][1][k] = v
            with self.assertRaises(ValueError):
                read(bad)

    def test_absent_information(self):
        with (
            patch.object(c, "identity", side_effect=AssertionError),
            patch.object(c, "capture", side_effect=AssertionError),
        ):
            out = read(record())
            self.assertNotIn("guid", out["snapshot"])
            self.assertTrue(
                all(
                    v["supported"] is None and v["active"] is None
                    for v in out["matrix"]["flags"]
                )
            )
            with (
                patch(
                    "sys.argv",
                    [
                        "tool",
                        "--query",
                        "folder",
                        "--digest",
                        "x",
                        "--output",
                        "absent.json",
                    ],
                ),
                self.assertLogs(level="ERROR"),
            ):
                self.assertEqual(c.main(), 2)

    def test_first_mismatch_stops(self):
        item = record()
        item["records"][0]["interface_luid"] = "910"
        with TemporaryDirectory() as d, patch.object(c.subprocess, "run") as run:
            exe = Path(d) / "image"
            exe.write_bytes(b"dummy")
            run.return_value = c.subprocess.CompletedProcess(
                [], 0, c.encode(item["records"][0]), b""
            )
            with (
                patch.object(c, "IMAGE", c.sha(exe.read_bytes())),
                self.assertRaises(ValueError),
            ):
                c.collect(Path(d), Path(d), exe, item["before"])
            run.assert_called_once()

    def test_unknown_support(self):
        hw = c.api(0, caps(c.GENERAL))
        self.assertEqual(c.matrix(c.api(50, None), hw)["consistency"], "conflicting")
        self.assertEqual(c.matrix(c.api(23, None), hw)["consistency"], "uncorroborated")
        item = caps()
        item["supports_cross_timestamp"] = 1
        item["hardware_clock_frequency_hz"] = "0"
        self.assertFalse(c.matrix(c.api(0, item), c.api(0, item))["common_cross_scale"])

    def test_frequencies(self):
        a, b = caps(), caps()
        a["supports_cross_timestamp"] = b["supports_cross_timestamp"] = 1
        a["hardware_clock_frequency_hz"] = "100"
        with self.assertRaises(ValueError):
            c.matrix(c.api(0, a), c.api(0, b))
        for val in ("", "1.2", "01", 1, str(2**64)):
            with self.assertRaises(ValueError):
                c.decimal(val)
        a["hardware_capabilities"]["all_receive"] = True
        with self.assertRaises(ValueError):
            c.api(0, a)

    def test_missing_flag(self):
        a = caps()
        del a["software_capabilities"]["all_transmit"]
        with self.assertRaises(ValueError):
            c.api(0, a)
