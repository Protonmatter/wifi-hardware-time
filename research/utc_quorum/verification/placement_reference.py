"""Optional B6 comparison with a separately calibrated clock. Offline evidence only."""

from __future__ import annotations

import argparse
import json
import logging
import math
from pathlib import Path
import sys

from clock_observer.capture import encode, sha, write_once
from clock_observer.model import SCALE
from clock_observer.native import _integer, _require
from clock_observer.placement import direction, forecast, score
from clock_observer.placement_evidence import Study, load_trial
from verification.cost_reference import _unique


def compare(
    studies: list[Study],
    seal: str,
    ref: dict,
    provenance: bytes,
    calibration: bytes,
    mapping: bytes,
) -> dict:
    """Compare predictions at the held-out QPC coordinate.

    The supplied UTC bracket already includes calibration. Only the
    separately declared transfer uncertainty is added here.
    """
    _require(
        set(ref)
        == {"schema", "kind", "trial_sha256", "provenance_sha256", "qpc_hz", "samples"}
        and ref["schema"] == "wht/placement-reference-v1"
        and ref["kind"] in ("external", "synthetic")
        and ref["trial_sha256"] == seal
        and ref["provenance_sha256"] == sha(provenance)
        and _integer(ref["qpc_hz"])
        and ref["qpc_hz"] > 0,
        "reference binding",
    )
    meta = json.loads(provenance, object_pairs_hook=_unique)
    _require(
        bool(calibration.strip())
        and bool(mapping.strip())
        and calibration != mapping
        and isinstance(meta, dict)
        and set(meta)
        == {
            "schema",
            "kind",
            "trial_sha256",
            "same_boot",
            "independent_path",
            "calibration_included",
            "transfer_convention",
            "calibration_sha256",
            "mapping_sha256",
        }
        and meta["schema"] == "wht/placement-provenance-v1"
        and meta["trial_sha256"] == seal
        and meta["kind"] == ref["kind"]
        and meta["transfer_convention"] == "separate"
        and all(
            meta[k] is True
            for k in ("same_boot", "independent_path", "calibration_included")
        )
        and meta["calibration_sha256"] == sha(calibration)
        and meta["mapping_sha256"] == sha(mapping),
        "calibration and transfer binding",
    )
    by_id = {s.trace.arm.native.plan["id"]: s for s in studies}
    samples = ref["samples"]
    _require(
        len(by_id) == len(studies)
        and isinstance(samples, list)
        and 0
        < len(samples)
        <= sum(s.trace.arm.native.plan["seconds"] for s in studies),
        "reference count",
    )
    scored: dict[str, list[dict]] = {}
    seen: set[tuple[str, int]] = set()
    answers = []
    for row in samples:
        _require(
            isinstance(row, dict)
            and set(row)
            == {
                "recording",
                "second",
                "target_twice_ns",
                "lo_utc_ns",
                "hi_utc_ns",
                "transfer_ns",
            }
            and isinstance(row["recording"], str)
            and row["recording"] in by_id
            and all(_integer(row[k]) for k in row if k != "recording"),
            "reference fields",
        )
        key, k = row["recording"], row["second"]
        s = by_id[key]
        t = s.trace
        native = t.arm.native
        _require(
            ref["qpc_hz"] == native.plan["qpc_hz"]
            and k < native.plan["seconds"]
            and (key, k) not in seen,
            "duplicate or wrong clock",
        )
        seen.add((key, k))
        lo = row["lo_utc_ns"] - row["transfer_ns"]
        hi = row["hi_utc_ns"] + row["transfer_ns"]
        _require(
            0 < lo <= row["lo_utc_ns"] <= row["hi_utc_ns"] <= hi < 2**64,
            "invalid interval",
        )
        j = next((i for i, a in enumerate(native.rows) if a.slot == 4 * (k + 1)), None)
        if j is None or row["target_twice_ns"] != sum(s.witness[j][:2]):
            raise ValueError("misaligned target")
        if key not in scored:
            scored[key] = score(s)
        answer = dict(recording=key, second=k, reason=scored[key][k]["reason"])
        answers.append(answer)
        if answer["reason"]:
            continue
        # Eligibility matches the field analysis. The prediction takes
        # only the start, subsequent rates and the specified time.
        history = t.events[t.posts[j - 4] + 1 : t.posts[j]]
        p, q = forecast(native.rows[j - 4], history, row["target_twice_ns"])
        for lane, value in (("S8", p), ("I8", q)):
            answer[lane] = [
                math.floor((value - hi) * SCALE),
                math.ceil((value - lo) * SCALE),
            ]
        answer["resolved"] = direction(p, q, lo, hi)
    return dict(
        schema="wht/placement-reference-comparison-v1",
        kind=ref["kind"],
        trial_sha256=seal,
        provenance_sha256=sha(provenance),
        reference_validated=False,
        campaign_pass=False,
        utc_accuracy_ns=None,
        compared=sum(not a["reason"] for a in answers),
        samples=answers,
    )


def _file(path: Path, maximum: int) -> bytes:
    with path.open("rb") as f:
        data = f.read(maximum + 1)
    _require(0 < len(data) <= maximum, "missing or oversized input")
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    for key in ("reference", "provenance", "calibration", "mapping", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    a = parser.parse_args()
    try:
        raw = _file(a.reference, 2_000_000)
        seal = sha(_file(a.trial / "complete.json", 64_000))
        report = compare(
            load_trial(a.trial),
            seal,
            json.loads(raw, object_pairs_hook=_unique),
            _file(a.provenance, 1_000_000),
            _file(a.calibration, 16_000_000),
            _file(a.mapping, 16_000_000),
        )
        _require(sha((a.trial / "complete.json").read_bytes()) == seal, "trial changed")
        report["reference_sha256"] = sha(raw)
        write_once(a.output, encode(report))
        return 0 if report["compared"] else 3
    except (
        ValueError,
        OSError,
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        logging.error(
            "B6 comparison refused (%s). Check hashes, target and transfer evidence.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
