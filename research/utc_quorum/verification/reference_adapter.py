"""Offline adapter for the existing Windows ndis-query/v1 cross-timestamp records."""

from __future__ import annotations

import json
import re
from uuid import UUID

from clock_observer.application import number, require
from clock_observer.capture import encode, sha
from clock_observer.preflight import _unique
from clock_observer.witness import fields

STATUS = (
    "return_code",
    "marker_begin_status",
    "marker_end_status",
    "activity_restore_status",
    "unregister_status",
)
VALUES = ("system_timestamp_1", "hardware_clock_timestamp", "system_timestamp_2")


def decimal(value: str) -> int:
    require(
        type(value) is str
        and bool(re.fullmatch("[1-9][0-9]{0,19}", value))
        and number(int(value)),
        "invalid native timestamp",
    )
    return int(value)


def clock_id(guid: str, luid: str, index: int) -> str:
    require(
        type(guid) is str
        and str(UUID(guid)) == guid
        and UUID(guid).int > 0
        and number(index)
        and 0 < index <= 0x7FFFFFFF,
        "bad adapter identity",
    )
    return "nic-" + sha(encode([guid, decimal(luid), index]))


def verify_cross(raw: bytes, wire: dict) -> None:
    """Require the original adapter, both counters and enclosing native calls."""
    calls = raw.splitlines()
    require(
        len(calls) == 2 * sum(row is not None for row in wire["rows"]), "cross count"
    )
    seen: set[str] = set()
    previous = 0
    for row in wire["rows"]:
        if row is None:
            continue
        for side in ("before", "after"):
            line = calls[len(seen)]
            require(0 < len(line) <= 8192, "cross length")
            c = json.loads(line, object_pairs_hook=_unique)
            fields(
                c,
                {
                    "schema",
                    "operation",
                    "interface_guid",
                    "interface_index",
                    "interface_luid",
                    "activity_id",
                    "oid",
                    "pid",
                    "tid",
                    "qpc_frequency_hz",
                    "qpc_before",
                    "qpc_after",
                    "values",
                    "markers_requested",
                    "kernel_activity_binding_established",
                    *STATUS,
                },
            )
            require(
                c["schema"] == "ndis-query/v1"
                and c["operation"] == "cross"
                and c["oid"] == "0x00a00003"
                and clock_id(
                    c["interface_guid"], c["interface_luid"], c["interface_index"]
                )
                == wire["counter"]
                and c["qpc_frequency_hz"] == "10000000"
                and all(type(c[k]) is int and c[k] == 0 for k in STATUS)
                and all(number(c[k]) and c[k] > 0 for k in ("pid", "tid"))
                and type(c["markers_requested"]) is bool
                and c["kernel_activity_binding_established"] is False,
                "wrong cross-timestamp record",
            )
            activity = c["activity_id"]
            require(
                type(activity) is str
                and str(UUID(activity)) == activity
                and UUID(activity).int > 0
                and activity not in seen,
                "duplicate activity",
            )
            seen.add(activity)
            fields(c["values"], set(VALUES))
            triple = [decimal(c["values"][name]) for name in VALUES]
            start = decimal(c["qpc_before"])
            end = decimal(c["qpc_after"])
            require(
                encode(triple) == encode(row[side])
                and previous < start <= triple[0] <= triple[2] <= end
                and end * 100 <= row["available"]
                and (
                    end * 100 < row["event"]["lo"]
                    if side == "before"
                    else start * 100 > row["event"]["hi"]
                ),
                "cross timing or normalization mismatch",
            )
            previous = end
