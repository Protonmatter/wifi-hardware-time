"""Optional offline comparison against independently supplied UTC intervals.

The operator must establish external provenance, same-boot mapping and
calibration out of band. Synthetic inputs are permanently labeled. This
module cannot qualify a reference or alter any observer or quorum output.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import re
import sys

from clock_observer.cost import score
from clock_observer.cost_evidence import Arm, load_trial
from clock_observer.capture import encode, sha, write_once
from clock_observer.model import SCALE
from clock_observer.native import _integer, _require


def _unique(pairs: list[tuple[str, object]]) -> dict:
    value: dict = {}
    for k, v in pairs:
        _require(k not in value, "ambiguous field")
        value[k] = v
    return value


def compare(arms: list[Arm], trial_digest: str, reference: dict) -> dict:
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
        and reference["schema"] == "wht/cost-reference-v1"
        and reference["kind"] in ("synthetic", "external")
        and reference["trial_sha256"] == trial_digest
        and bool(re.fullmatch("[0-9a-f]{64}", reference["provenance_sha256"]))
        and all(reference[k] is True for k in ("same_boot", "independent_path", "calibration_included"))
        and type(reference["qpc_hz"]) is int
        and reference["qpc_hz"] > 0,
        "unsupported reference or unreviewed mapping",
    )
    index = {arm.native.plan["id"]: arm for arm in arms}
    _require(len(index) == len(arms), "duplicate recording")
    data = reference["samples"]
    _require(
        isinstance(data, list) and 0 < len(data) <= sum(a.native.plan["seconds"] for a in arms),
        "invalid reference count",
    )
    reports = []
    cache: dict[str, list[dict]] = {}
    seen: set[tuple[str, int]] = set()
    for s in data:
        _require(
            isinstance(s, dict)
            and set(s) == {"recording", "second", "target_twice_ns", "lo_utc_ns", "hi_utc_ns"}
            and all(_integer(s[k]) for k in ("second", "target_twice_ns", "lo_utc_ns", "hi_utc_ns"))
            and 0 < s["lo_utc_ns"] <= s["hi_utc_ns"] < 2**64,
            "invalid reference interval",
        )
        key = s["recording"]
        k = s["second"]
        _require(key in index and (key, k) not in seen, "unknown or duplicate target")
        seen.add((key, k))
        arm = index[key]
        rec = arm.native
        _require(rec.plan["qpc_hz"] == reference["qpc_hz"] and k < rec.plan["seconds"], "wrong grid or clock")
        if key not in cache:
            cache[key] = score(rec, arm.before, arm.name)[0]
        result = cache[key][k]
        target = next((r for r in rec.rows if r.slot == 4 * (k + 1)), None)
        if target is None or s["target_twice_ns"] != target.q2:
            raise ValueError("reference does not cover exact target")
        item = dict(recording=key, second=k, policy=arm.name, reason=result["reason"])
        if not result["reason"]:
            # R = W_target - prediction. Use entire intervals for each
            # endpoint. A common epoch bias survives even for R == 0.
            for lane in ("sparse", "selected"):
                low = (target.best[2] - s["hi_utc_ns"]) * SCALE - result[lane]["high_fs"]
                high = (target.best[2] - s["lo_utc_ns"]) * SCALE - result[lane]["low_fs"]
                item[lane] = dict(error_low_fs=low, error_high_fs=high)
        reports.append(item)
    return dict(
        schema="wht/cost-reference-comparison-v1",
        kind=reference["kind"],
        reference_validated=False,
        campaign_pass=False,
        utc_accuracy_ns=None,
        trial_sha256=trial_digest,
        provenance_sha256=reference["provenance_sha256"],
        compared=sum(not r["reason"] for r in reports),
        samples=reports,
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial", type=Path)
    p.add_argument("--reference", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args()
    try:
        with args.reference.open("rb") as source:
            raw = source.read(2_000_001)
        _require(len(raw) <= 2_000_000, "oversized reference")
        reference = json.loads(raw, object_pairs_hook=_unique)
        seal = sha((args.trial / "complete.json").read_bytes())
        blocks = load_trial(args.trial)
        result = compare([a for b in blocks for a in b.arms], seal, reference)
        _require(seal == sha((args.trial / "complete.json").read_bytes()), "trial changed")
        result["reference_sha256"] = sha(raw)
        write_once(args.output, encode(result))
        return 0 if result["compared"] else 3
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        ArithmeticError,
        AttributeError,
        OSError,
        RecursionError,
    ) as exc:
        logging.error(
            "Reference comparison refused (%s). Check time alignment and provenance.", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
