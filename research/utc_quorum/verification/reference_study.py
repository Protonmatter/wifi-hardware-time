"""Freeze independent predictions, then score a separate PPS observation stream."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

from clock_observer import qualification, reference as ref
from clock_observer.application import require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.placement_evidence import _bytes
from clock_observer.witness import canonical
from verification import reference_fixture as sim, reference_replay as replay
from verification.reference_adapter import verify_cross

SCHEMA = "wht/held-out-reference-v1"


def prepare(calibration: bytes, predictions: bytes) -> tuple[dict, list, dict]:
    data = canonical(predictions)
    events, local = replay.replay(data)
    ref.calibrate(data["plan"], canonical(calibration))
    return data, events, local


def freeze_bytes(kind: str, cal: bytes, pred: bytes, sources: dict) -> bytes:
    return encode(
        dict(
            schema=SCHEMA,
            kind=kind,
            calibration_sha256=sha(cal),
            predictions_sha256=sha(pred),
            native=sources,
        )
    )


def receipt_bytes(kind: str, frozen: bytes, wire: bytes, sources: dict) -> bytes:
    return encode(
        dict(
            schema=SCHEMA,
            kind=kind,
            freeze_sha256=sha(frozen),
            reference_sha256=sha(wire),
            native=sources,
        )
    )


def compute(calibration: bytes, predictions: bytes, reference: bytes) -> dict:
    """In-memory synthetic controls only. Use load() for a recorded bundle."""
    require(
        canonical(predictions)["plan"]["kind"] == "synthetic",
        "external evidence requires verified artifacts",
    )
    frozen = freeze_bytes("synthetic", calibration, predictions, {})
    receipt = receipt_bytes("synthetic", frozen, reference, {})
    return _compute_bound(calibration, predictions, reference, frozen, receipt)


def _compute_bound(
    calibration: bytes,
    predictions: bytes,
    reference: bytes,
    frozen: bytes,
    receipt: bytes,
) -> dict:
    data, events, local = prepare(calibration, predictions)
    plan = data["plan"]
    samples = ref.map_reference(
        plan, canonical(calibration), predictions, canonical(reference), data["events"]
    )
    score = qualification.assess(events, samples)
    enough = score["references"] == score["planned"] and all(
        h["fit_upper_ns"]["n"]
        for h in score["horizons"]
        if h["seconds"] in qualification.HORIZONS
    )
    fixed = canonical(calibration)["terms"]
    fixed_cost = {
        k: v["radius_ns"] + abs(v["residual_bias_ns"]) for k, v in fixed.items()
    }
    return dict(
        schema=SCHEMA,
        kind=plan["kind"],
        calibration_sha256=sha(calibration),
        predictions_sha256=sha(predictions),
        reference_sha256=sha(reference),
        freeze_sha256=sha(frozen),
        receipt_sha256=sha(receipt),
        fixed_charges_ns=fixed_cost,
        reference_and_fit_sufficient=bool(enough),
        application_replayed=True,
        observations=local,
        score=score,
        sufficient=bool(
            enough and local["adjustment_sufficient"] and not local["late_returns"]
        ),
        controller_verdict=None,
        physically_verified=False,
        campaign_pass=False,
        utc_accuracy_ns=None,
        calibrated_rate_ppm=None,
        change_guard=False,
        limits="Conditional interval scores. No independent authentication, proven blinding or physical qualification.",
    )


def read(root: Path, name: str) -> bytes:
    base = root.resolve(strict=True)
    p = base / name
    require(
        p.is_file()
        and not p.is_symlink()
        and p.resolve(strict=True).is_relative_to(base),
        "invalid bundle member",
    )
    return _bytes(p, 16_000_000)


def evidence(root: Path, kind: str, names: tuple[str, ...]) -> dict:
    if kind == "synthetic":
        return {}
    require(kind == "external", "unexpected evidence class")
    result = {}
    for name in names:
        raw = read(root, name + ".bin")
        require(bool(raw), "missing native evidence")
        result[name] = sha(raw)
    require(len(set(result.values())) == len(names), "duplicate evidence")
    return result


def inputs(root: Path) -> tuple[bytes, bytes, bytes]:
    cal = read(root, "calibration.json")
    predictions = read(root, "predictions.json")
    data, _, local = prepare(cal, predictions)
    kind = data["plan"]["kind"]
    names = ("calibration", "windows", "voters") + (
        ("station",) if local["station_observations"] else ()
    )
    frozen = freeze_bytes(kind, cal, predictions, evidence(root, kind, names))
    return cal, predictions, frozen


def bound(root: Path) -> tuple[dict, bytes]:
    # Finish validation of the frozen input before reading any held-out bytes.
    cal, pred, frozen = inputs(root)
    require(frozen == read(root, "freeze.json"), "changed prediction population")
    wire = read(root, "reference.json")
    kind = canonical(frozen)["kind"]
    sources = evidence(root, kind, ("pps", "cross"))
    if kind == "external":
        native = read(root, "cross.bin")
        require(sha(native) == sources["cross"], "cross data changed during replay")
        verify_cross(native, canonical(wire))
    require(
        not set(sources.values()).intersection(canonical(frozen)["native"].values()),
        "reused calibration or predictions",
    )
    receipt = receipt_bytes(kind, frozen, wire, sources)
    result = _compute_bound(cal, pred, wire, frozen, receipt)
    return result, receipt


def load(root: Path) -> dict:
    report, receipt = bound(root)
    require(receipt == read(root, "receipt.json"), "changed witness receipt")
    return report


def example(root: Path) -> None:
    root.mkdir(exist_ok=False)
    cal, pred = sim.frozen()
    write_once(root / "calibration.json", cal)
    write_once(root / "predictions.json", pred)
    write_once(root / "freeze.json", inputs(root)[2])
    write_once(root / "reference.json", sim.attach(pred))
    write_once(root / "receipt.json", bound(root)[1])


def rehearse() -> dict:
    cal, pred = sim.frozen()
    clean = compute(cal, pred, sim.attach(pred))
    fast = compute(cal, pred, sim.attach(pred, 150))
    wrong = compute(cal, pred, sim.attach(pred, 20, -2_000_000))
    if (
        not clean["sufficient"]
        or clean["observations"]["outcomes"] != {"ok": 108, "stale": 152}
        or fast["score"]["horizons"][1]["nominal_counts"].get("violated") != 240
        or wrong["score"]["phase"]["application_band"].get("violated") != 108
    ):
        raise ArithmeticError("unexpected synthetic classification")
    return clean


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    choices = parser.add_mutually_exclusive_group(required=True)
    choices.add_argument("--rehearse", action="store_true")
    for name in ("local", "bundle", "freeze", "seal"):
        choices.add_argument("--" + name, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--example-dir", type=Path)
    args = parser.parse_args()
    if args.example_dir and not args.rehearse:
        parser.error("--example-dir requires --rehearse")
    try:
        if args.freeze:
            require(
                not any(
                    (args.freeze / name).exists()
                    for name in (
                        "reference.json",
                        "receipt.json",
                        "pps.bin",
                        "cross.bin",
                        "freeze.json",
                    )
                ),
                "freeze before witness import",
            )
            write_once(args.output, inputs(args.freeze)[2])
            return 0
        if args.seal:
            result, receipt = bound(args.seal)
            write_once(args.output, receipt)
        else:
            if args.rehearse:
                result = rehearse()
                if args.example_dir:
                    example(args.example_dir)
                    if result != load(args.example_dir):
                        raise ArithmeticError("example round trip")
            elif args.local:
                result = replay.local_report(args.local)
            else:
                result = load(args.bundle)
            write_once(args.output, encode(result))
        return 0 if result["sufficient"] else 3
    except (ArithmeticError, replay.b12.Disagreement):
        logging.error("B13.3 numerical or release disagreement")
        return 1
    except (*ERRORS, RuntimeError) as exc:
        logging.error(
            "B13.3 refused (%s). Check the input identities, timing, seals and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
