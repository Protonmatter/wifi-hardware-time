"""Separate system-delivery and centered estimator-discrimination scenarios."""

from __future__ import annotations

import argparse
from fractions import Fraction as F
import json
import logging
from pathlib import Path
import sys

from verification.cost_reference import _unique
from .capture import encode, sha, write_once
from .model import SCALE
from .native import _integer, _rank, _require
from .placement_evidence import _bytes

BASE = {"windows": 50000, "station": 300000, "network": 400000, "reference": 100000}
ROUTES = {
    "station_application": tuple(BASE),
    "station_qpc": ("station", "network", "reference"),
    "network_qpc": ("network", "reference"),
}
OBJECTIVE = 1_000_000
MARGIN = 150_000
RADII = (0, 1, 5, 10, 25, 50, 100, 250)


def allocation(route: str = "station_application") -> dict:
    """A proposed allocation, with no assertion of measured component bounds."""
    _require(route in ROUTES, "unknown delivery path")
    caps = {k: BASE[k] for k in ROUTES[route]}
    return dict(
        schema="wht/delivery-review-v1",
        kind="unavailable",
        route=route,
        allocations_ns=caps,
        objective_ns=OBJECTIVE,
        minimum_margin_ns=MARGIN,
        missing=list(caps),
        terms={},
        within_allocations=None,
        bound_ns=None,
        headroom_ns=None,
        campaign_pass=False,
        utc_accuracy_ns=None,
    )


def assess(data: dict, evidence: dict[str, bytes]) -> dict:
    """No borrowed margin or bias cancellation. Review artifacts remain private."""
    ids = ("boot", "epoch", "event")
    _require(
        isinstance(data, dict)
        and set(data)
        == {"schema", "kind", "route", "independent_reference", "components", *ids}
        and data["schema"] == "wht/timing-budget-v1"
        and data["kind"] in ("synthetic", "external")
        and all(
            isinstance(data[k], str) and bool(data[k].strip()) and len(data[k]) <= 128
            for k in ids
        )
        and isinstance(data["route"], str)
        and type(data["independent_reference"]) is bool,
        "invalid review context",
    )
    report = allocation(data["route"])
    report["kind"] = data["kind"]
    entries = data["components"]
    caps = report["allocations_ns"]
    _require(
        isinstance(entries, dict)
        and entries.keys() <= caps.keys()
        and (entries.get("reference") is None or data["independent_reference"]),
        "unexpected component on route",
    )
    seen = set()
    for key in caps:
        term = entries.get(key)
        if term is None:
            continue
        _require(
            isinstance(term, dict)
            and set(term)
            == {*ids, "bias_ns", "half_width_ns", "reviewed", "source_sha256"}
            and all(term[k] == data[k] for k in ids)
            and term["reviewed"] is True
            and type(term["bias_ns"]) is int
            and abs(term["bias_ns"]) < 2**63
            and _integer(term["half_width_ns"])
            and term["half_width_ns"] < 2**63,
            "invalid component or association",
        )
        blob = evidence.get(key)
        _require(
            bool(blob)
            and blob is not None
            and sha(blob) == term["source_sha256"]
            and term["source_sha256"] not in seen,
            "wrong or duplicate evidence",
        )
        seen.add(term["source_sha256"])
        worst = abs(term["bias_ns"]) + term["half_width_ns"]
        report["terms"][key] = dict(
            bias_ns=term["bias_ns"],
            half_width_ns=term["half_width_ns"],
            source_sha256=term["source_sha256"],
            worst_ns=worst,
            within=worst <= caps[key],
        )
        report["missing"].remove(key)
    if not report["missing"]:
        bound = sum(v["worst_ns"] for v in report["terms"].values())
        report.update(
            bound_ns=bound,
            headroom_ns=OBJECTIVE - bound,
            within_allocations=OBJECTIVE - bound >= MARGIN
            and all(v["within"] for v in report["terms"].values()),
        )
    return report


def resolution(separations: list[F]) -> dict:
    """Exact threshold before nearest-even rounding for display."""
    if any(x < 0 for x in separations):
        raise ValueError("absolute differences required")
    values = [round(x * SCALE) for x in separations]
    return dict(
        count=len(values),
        median_separation_fs=_rank(values, 50),
        p95_separation_fs=_rank(values),
        separable={str(h): sum(x > 2 * h for x in separations) for h in RADII},
        scenario_ns=dict(calibration=2, transfer=6, reserve=2, total=10),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        raw = _bytes(args.manifest, 64000)
        meta = json.loads(raw, object_pairs_hook=_unique)
        entries = meta["components"]
        # Only fixed filenames in the explicitly supplied private directory.
        sources = {
            k: _bytes(args.evidence / (k + ".bin"), 16_000_000)
            for k in BASE
            if entries.get(k) is not None
        }
        data = assess(meta, sources)
        data["manifest_sha256"] = sha(raw)
        write_once(args.output, encode(data))
        if data["missing"]:
            return 3
        return 0 if data["within_allocations"] else 1
    except (
        OSError,
        TypeError,
        ValueError,
        KeyError,
        ArithmeticError,
        IndexError,
        AttributeError,
        RecursionError,
    ) as exc:
        logging.error(
            "Budget review refused (%s). Check context, digests and route.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
