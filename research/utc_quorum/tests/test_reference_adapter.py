"""Private adapter import controls. All data here are generated in memory."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from clock_observer.capture import encode, sha
from verification import (
    reference_adapter as adapter,
    reference_fixture as fixture,
    reference_study as study,
)


def simulated_import(root):
    # Exercise the native-import branch. No hardware provenance is claimed.
    cal, pred = fixture.frozen()
    c = json.loads(cal)
    p = json.loads(pred)
    w = json.loads(fixture.attach(pred))
    index = 7
    guid = str(UUID(int=42))
    counter = adapter.clock_id(guid, "101", index)
    c["kind"] = p["plan"]["kind"] = w["kind"] = "external"
    c["counter"] = w["counter"] = counter
    roster = p["plan"]["roster"]
    hosts = dict(zip(roster, [f"unit{i}.lab" for i in range(4)], strict=True))
    p["plan"]["roster"] = {k: f"10.0.0.{i+1}" for i, k in enumerate(hosts.values())}
    for role in ("voters", "rate"):
        p["plan"]["roles"][role] = list(hosts.values())
    # Nonzero server processing and different root allowances preserve
    # causal endpoints and midpoints for this admission control.
    for update in p["updates"]:
        for row in update["rows"]:
            row["host"] = hosts[row["host"]]
            row["address"] = p["plan"]["roster"][row["host"]]
            row["t2"] -= 100
            row["t3"] += 100
            row["allowance"] += 100
    p["plan"]["calibration_sha256"] = w["calibration_sha256"] = sha(encode(c))
    w["predictions_sha256"] = sha(encode(p))
    for name, data in [("predictions", p), ("calibration", c), ("reference", w)]:
        (root / (name + ".json")).write_bytes(encode(data))
    for name in ("calibration", "voters", "windows", "station", "pps"):
        (root / (name + ".bin")).write_bytes(("generated test " + name).encode())
    rows = []
    for x in w["rows"]:
        for k in ("before", "after"):
            a, h, b = x[k]
            rows.append(
                dict(
                    schema="ndis-query/v1",
                    operation="cross",
                    interface_index=index,
                    interface_guid=guid,
                    interface_luid="101",
                    activity_id=str(UUID(int=len(rows) + 500)),
                    oid="0x00a00003",
                    pid=100,
                    tid=200,
                    qpc_frequency_hz="10000000",
                    qpc_before=str(a - 1),
                    qpc_after=str(b + 1),
                    return_code=0,
                    values=dict(
                        system_timestamp_1=str(a),
                        hardware_clock_timestamp=str(h),
                        system_timestamp_2=str(b),
                    ),
                    markers_requested=False,
                    marker_begin_status=0,
                    marker_end_status=0,
                    activity_restore_status=0,
                    unregister_status=0,
                    kernel_activity_binding_established=False,
                )
            )
    (root / "cross.bin").write_bytes(b"".join(encode(row) for row in rows))
    (root / "freeze.json").write_bytes(study.inputs(root)[2])
    (root / "receipt.json").write_bytes(study.bound(root)[1])
    return rows, w


class Adapter(unittest.TestCase):
    def test_external_contract_never_authenticates(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            simulated_import(root)
            with self.assertRaises((TypeError, ValueError)):
                study.compute(
                    *(
                        (root / (name + ".json")).read_bytes()
                        for name in ("calibration", "predictions", "reference")
                    ),
                    bindings=(b"bad", b"bad"),
                )
            with self.assertRaises(ValueError):
                study.compute(
                    *(
                        (root / (name + ".json")).read_bytes()
                        for name in ("calibration", "predictions", "reference")
                    )
                )
            first = study.load(root)
            self.assertTrue(first["sufficient"])
            self.assertFalse(first["physically_verified"])
            self.assertIsNone(first["utc_accuracy_ns"])
            self.assertEqual(
                first["receipt_sha256"], sha((root / "receipt.json").read_bytes())
            )
            native = root / "pps.bin"
            native.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                study.load(root)
            (root / "receipt.json").write_bytes(study.bound(root)[1])
            self.assertNotEqual(
                first["receipt_sha256"], study.load(root)["receipt_sha256"]
            )
            native.write_bytes((root / "calibration.bin").read_bytes())
            with self.assertRaises(ValueError):
                study.bound(root)

    def test_mismatched_capture_data(self):
        with TemporaryDirectory() as tmp:
            rows, w = simulated_import(Path(tmp))
            for change in (
                dict(interface_index=8),
                dict(return_code=False),
                dict(activity_id=rows[1]["activity_id"]),
                dict(qpc_frequency_hz="999"),
                dict(unregister_status=1),
                dict(qpc_after="1"),
                dict(values=dict(rows[0]["values"], hardware_clock_timestamp="0")),
            ):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    adapter.verify_cross(
                        b"".join(
                            encode(r) for r in [dict(rows[0], **change), *rows[1:]]
                        ),
                        w,
                    )
            with self.assertRaises(ValueError):
                adapter.verify_cross(b"".join(encode(r) for r in rows[:-1]), w)
