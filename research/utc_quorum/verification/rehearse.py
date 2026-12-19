"""Offline B1 rehearsal. All clocks and packets are synthetic. No station acquisition."""

from __future__ import annotations

import argparse
from dataclasses import replace
import logging
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Callable

from clock_observer.capture import encode, sha
from clock_observer.joint import SessionMismatch, combine
from clock_observer.model import Model
from clock_observer.station import DIGEST, PIN, upstream
from tests.test_joint_clock import simulated_session


def require(ok: bool, message: str) -> None:
    if not ok:
        raise AssertionError(message)


def rehearse(settle: Callable) -> dict:
    """Exercise the real writer, NTP loader and settlement with synthetic screened samples."""
    with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
        rec, net, station = simulated_session(Path(a), rounds=49)
        r2, n2, s2 = simulated_session(Path(b), adjusted=10_000_010, rounds=49)
    base = combine(rec, net, station, settle)
    other = combine(r2, n2, s2, settle)
    for result in (base, other):
        require(len(result["windows"]) == result["joint_windows"] == 8, "incomplete rehearsal")
        require(result["post_acquisition_joint"] == 3, "wrong acquisition count")
        require(result["changes"]["usable"] == 2, "wrong difference count")
        require(not result["campaign_pass"] and result["utc_accuracy_ns"] is None, "unexpected claim")
    controls = {}
    for key in ("network", "station"):
        before = encode([w[key] for w in base["windows"]])
        after = encode([w[key] for w in other["windows"]])
        require(before == after, f"adjustment changed {key}")
        controls[key] = sha(before)
    for left, right in zip(base["changes"]["rows"][-2:], other["changes"]["rows"][-2:], strict=True):
        require(left["local"]["predicted_fs"] != right["local"]["predicted_fs"], "no local response")
        require(left["local"]["observed_fs"] == right["local"]["observed_fs"], "wall input changed")
        for key in ("network", "station"):
            require(left[key] == right[key], f"unexpected {key} response")
            require(left[key]["low_ns"] <= 0 <= left[key]["high_ns"], f"{key} excluded known change")

    # The last three midpoints are at 333, 393 and 453 seconds on the synthetic clock.
    gap = replace(station, samples=tuple(s for s in station.samples if s.sequence != 360))
    gap_result = combine(rec, net, gap, settle)
    require(
        gap_result["joint_windows"] == 8 and gap_result["changes"]["usable"] == 1,
        "interior station gap not isolated",
    )
    delayed = replace(
        station,
        samples=tuple(
            replace(s, available_qpc=399 * station.hz) if 394 <= s.sequence <= 398 else s
            for s in station.samples
        ),
    )
    late = combine(rec, net, delayed, settle)
    require(
        "station" in late["windows"][6]["unavailable"] and late["changes"]["usable"] == 0,
        "late settlement was retimed",
    )

    invalid = replace(
        net, windows=[replace(w, invalidated="synthetic step") if w.index == 6 else w for w in net.windows]
    )
    require(combine(rec, invalid, station, settle)["changes"]["usable"] == 0, "invalidated window bridged")
    rows = [replace(r, power="battery") if r.slot == 1568 else r for r in rec.rows]
    model = Model()
    power = replace(rec, rows=rows, points=[model.push(r) for r in rows])
    require(combine(power, net, station, settle)["changes"]["usable"] == 0, "power transition bridged")
    try:
        combine(replace(rec, complete={**rec.complete, "origins": {}}), net, station, settle)
    except SessionMismatch:
        pass
    else:
        raise AssertionError("unwitnessed session accepted")

    return dict(
        schema="wht/b1-synthetic-rehearsal-v1",
        evidence="synthetic only, station input starts after screening",
        pin=PIN,
        source_sha256=DIGEST,
        unchanged_series_sha256=controls,
        joint_windows=base["joint_windows"],
        post_acquisition_joint=base["post_acquisition_joint"],
        usable_changes=base["changes"]["usable"],
        negative_controls=[
            "station_gap",
            "late_delivery",
            "invalidation",
            "power_transition",
            "missing_markers",
        ],
        campaign_pass=False,
        utc_accuracy_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wht", required=True, type=Path, help="trusted full-history Git checkout")
    args = parser.parse_args()
    try:
        with upstream(args.wht) as api:
            result = rehearse(api.settle)
        sys.stdout.buffer.write(encode(result))
    except AssertionError as exc:
        logging.error("Synthetic control failed (%s)", exc)
        return 1
    except (
        ArithmeticError,
        KeyError,
        TypeError,
        ValueError,
        OSError,
        ImportError,
        subprocess.SubprocessError,
    ) as exc:
        logging.error("Unable to verify offline inputs (%s)", type(exc).__name__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
