"""Optional offline B5 reference comparison. Provenance content requires independent human review."""

from __future__ import annotations

import argparse
import json
import logging
import math
from pathlib import Path
import sys

from clock_observer.budget import placement
from clock_observer.budget_evidence import Trace, load_trial
from clock_observer.budget_report import score
from clock_observer.capture import encode, sha, write_once
from clock_observer.model import SCALE
from clock_observer.native import _integer, _require
from clock_observer.transitions import asof
from verification.cost_reference import _unique


def compare(traces: list[Trace], trial_sha: str, reference: dict, provenance: bytes) -> dict:
    """Predict at an exact QPC midpoint. The target wall value cannot enter the prediction."""
    _require(
        set(reference)
        == {
            "schema",
            "kind",
            "trial_sha256",
            "provenance_sha256",
            "same_boot",
            "independent_path",
            "calibration_included",
            "qpc_hz",
            "samples",
        }
        and reference["schema"] == "wht/budget-reference-v1"
        and reference["kind"] in ("synthetic", "external")
        and reference["trial_sha256"] == trial_sha
        and bool(provenance)
        and reference["provenance_sha256"] == sha(provenance)
        and all(reference[k] is True for k in ("same_boot", "independent_path", "calibration_included"))
        and type(reference["qpc_hz"]) is int
        and reference["qpc_hz"] > 0,
        "unsupported source or mapping",
    )
    by_id = {t.arm.native.plan["id"]: t for t in traces}
    data = reference["samples"]
    _require(
        len(by_id) == len(traces)
        and isinstance(data, list)
        and 0 < len(data) <= sum(t.arm.native.plan["seconds"] for t in traces),
        "invalid sample count",
    )
    cache: dict[str, list[dict]] = {}
    seen: set[tuple[str, int]] = set()
    answers: list[dict] = []
    for entry in data:
        _require(
            isinstance(entry, dict)
            and set(entry) == {"recording", "second", "target_twice_ns", "lo_utc_ns", "hi_utc_ns"}
            and all(_integer(entry[k]) for k in ("second", "target_twice_ns", "lo_utc_ns", "hi_utc_ns"))
            and 0 < entry["lo_utc_ns"] <= entry["hi_utc_ns"] < 2**64,
            "invalid UTC interval",
        )
        key = entry["recording"]
        k = entry["second"]
        _require(key in by_id and (key, k) not in seen, "unknown or duplicate target")
        trace = by_id[key]
        native = trace.arm.native
        _require(
            native.plan["qpc_hz"] == reference["qpc_hz"] and k < native.plan["seconds"], "clock mismatch"
        )
        seen.add((key, k))
        if key not in cache:
            cache[key] = score(trace)
        answer = dict(recording=key, second=k, policy=trace.arm.name, reason=cache[key][k]["reason"])
        answers.append(answer)
        pos = {s.slot: i for i, s in enumerate(native.rows)}
        j = pos.get((k + 1) * 4)
        if j is None or native.rows[j].q2 != entry["target_twice_ns"]:
            raise ValueError("target not aligned")
        if answer["reason"]:
            continue
        anchor = native.rows[j - 4]
        band = placement(anchor)
        if band is None:
            answer["reason"] = "unavailable_anchor"
            continue
        streams = dict(
            sparse=[trace.events[m] for m in trace.posts[j - 3 : j]],
            selected=trace.events[trace.posts[j - 4] + 1 : trace.posts[j]],
        )
        for lane, events in streams.items():
            shift = asof(anchor, events, entry["target_twice_ns"])[0]
            center = anchor.best[2] + shift
            answer[lane] = dict(
                error_low_fs=math.floor((center + band[0] - entry["hi_utc_ns"]) * SCALE),
                error_high_fs=math.ceil((center + band[1] - entry["lo_utc_ns"]) * SCALE),
            )
    return dict(
        schema="wht/budget-reference-comparison-v1",
        kind=reference["kind"],
        campaign_pass=False,
        reference_validated=False,
        utc_accuracy_ns=None,
        trial_sha256=trial_sha,
        provenance_sha256=sha(provenance),
        compared=sum(not a["reason"] for a in answers),
        samples=answers,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    for name in ("reference", "provenance", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    try:
        with args.reference.open("rb") as f:
            raw = f.read(2_000_001)
        with args.provenance.open("rb") as f:
            provenance = f.read(16_000_001)
        _require(len(raw) <= 2_000_000 and len(provenance) <= 16_000_000, "oversized input")
        seal = sha((args.trial / "complete.json").read_bytes())
        result = compare(load_trial(args.trial), seal, json.loads(raw, object_pairs_hook=_unique), provenance)
        _require(sha((args.trial / "complete.json").read_bytes()) == seal, "trial changed")
        result["reference_sha256"] = sha(raw)
        write_once(args.output, encode(result))
        return 0 if result["compared"] else 3
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        logging.error("Reference input refused (%s). Check provenance and alignment.", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
