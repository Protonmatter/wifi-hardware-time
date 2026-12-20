"""Rehearse or parse a private evidence bundle. No hardware authentication."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
import logging
from pathlib import Path
import sys

from clock_observer import witness as w
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.model import NS
from clock_observer.placement_evidence import _bytes


def event(key: dict, index: int, q: int) -> dict:
    return dict(**key, id=f"event-{index}", lo=q, hi=q)


def estimate(
    value: int | None,
    radius: int | None,
    available: int,
    validated: int,
    status: str = "tracking",
    generation: int = 1,
    expiry: int | None = None,
) -> dict:
    return dict(
        status=status,
        ns=value,
        radius_ns=radius,
        available=available,
        validated=validated,
        generation=generation,
        expiry=validated + NS if expiry is None else expiry,
    )


def freeze(key: dict, events: list[dict], predictions: list[dict]) -> dict[str, bytes]:
    plan = dict(
        schema=w.VERSION,
        kind="synthetic",
        **key,
        path="wifi-sim",
        roles=dict(
            voters=[f"op{i}.example" for i in range(4)],
            rate=[f"op{i}.example" for i in range(4)],
            tuning=["fixed-protocol"],
            controller=["simulated-controller"],
        ),
        schedule=events,
    )
    w.verify_plan(plan)
    return dict(plan=encode(plan), predictions=encode(w.frozen(plan, predictions)))


def attach(
    frozen: dict[str, bytes],
    truths: Sequence[int | None],
    *,
    radii: tuple[int, ...] = (20_000, 15000, 5000, 5000, 5000),
) -> tuple[dict[str, bytes], bytes, dict[str, bytes]]:
    """Only synthetic exercises can construct these fixture records."""
    p = w.canonical(frozen["plan"])
    w.require(
        p["kind"] == "synthetic" and set(frozen) == {"plan", "predictions"},
        "synthetic inputs only",
    )
    values = [v for v in truths if v is not None]
    require_min = min(values) // NS * NS
    parts = dict(frozen)
    blobs = {}

    def artifact(item: dict) -> str:
        raw = encode(item)
        blobs[sha(raw)] = raw
        return sha(raw)

    terms = {
        k: dict(radius_ns=n, residual_bias_ns=0)
        for k, n in zip(w.TERMS, radii, strict=True)
    }
    source = "independent-gnss"
    cal = dict(
        kind="synthetic",
        run="cal-" + p["run"],
        source=source,
        source_class="GNSS",
        stratum=1,
        pps=True,
        from_ns=require_min - NS,
        through_ns=max(values) + 2 * NS,
        used_pulses=[require_min - 5 * NS],
        terms=terms,
    )
    cal["raw_sha256"] = artifact(dict(stage="calibration", **cal))
    parts["calibration"] = encode(cal)
    parts["mapping"] = encode(
        dict(
            plan_sha256=sha(parts["plan"]),
            calibration_sha256=sha(parts["calibration"]),
            source=source,
            path="isolated-wired",
            transport="Ethernet",
            independent=True,
            layer=p["layer"],
            association="same-event",
            utc_label="UTC",
            raw_sha256=artifact(
                dict(
                    stage="mapping",
                    kind=p["kind"],
                    run=p["run"],
                    independent=True,
                    association="same-event",
                    utc_label="UTC",
                    plan_sha256=sha(parts["plan"]),
                    calibration_sha256=sha(parts["calibration"]),
                    layer=p["layer"],
                    source=source,
                    path="isolated-wired",
                    transport="Ethernet",
                )
            ),
        )
    )
    samples = []
    for e, value in zip(p["schedule"], truths, strict=True):
        if value is None:
            continue
        stamp, elapsed = divmod(value, NS)
        samples.append(
            dict(
                event=e,
                pulse_utc_ns=stamp * NS,
                since_pulse_ns=elapsed,
                lock=True,
                leap="clear",
                step=False,
                available=e["hi"] + 500_000,
                raw_sha256=artifact(
                    dict(
                        stage="event",
                        kind=p["kind"],
                        event=e,
                        label=value,
                        source=source,
                        available=e["hi"] + 500_000,
                        lock=True,
                        leap="clear",
                        step=False,
                    )
                ),
            )
        )
    parts["witness"] = encode(
        dict(
            mapping_sha256=sha(parts["mapping"]),
            predictions_sha256=sha(parts["predictions"]),
            capture_sha256=artifact(
                dict(
                    stage="capture",
                    kind=p["kind"],
                    run=p["run"],
                    source=source,
                    events=[s["raw_sha256"] for s in samples],
                )
            ),
            run=p["run"],
            source=source,
            rows=samples,
        )
    )
    return parts, w.seal(parts), blobs


def fixture() -> tuple[dict[str, bytes], bytes, dict[str, bytes]]:
    key = dict(
        run="scoring", boot="boot-2", epoch=3, hz=10**7, layer="application-event"
    )
    events = []
    predictions = []
    cases = [(0, 300000), (300000, 0), (0, 0), (-20000, 20000), (None, 0), (1000, 2000)]
    for i, (a, b) in enumerate(cases):
        q = (i + 1) * NS
        e = event(key, i, q)
        events.append(e)
        base = 1_800_000_000 * NS + q
        app = (
            estimate(None, None, q - 100, q + 1000, "stale")
            if a is None
            else estimate(base + a, 150000, q - 100, q + 1000)
        )
        predictions.append(
            dict(
                event=e,
                application=app,
                comparison=estimate(base + b, 50000, q - 100, q + 1000),
            )
        )
    frozen = freeze(key, events, predictions)
    answers = [1_800_000_000 * NS + e["lo"] for e in events[:-1]]
    return attach(frozen, [*answers, None])


def verify_artifacts(parts: dict[str, bytes], read: Callable[[str], bytes]) -> int:
    """Require each declared capture, calibration, mapping and event blob once."""
    witness = w.canonical(parts["witness"])
    hashes = [w.canonical(parts[k])["raw_sha256"] for k in ("calibration", "mapping")]
    hashes += [witness["capture_sha256"]] + [r["raw_sha256"] for r in witness["rows"]]
    cal = w.canonical(parts["calibration"])
    mapping = w.canonical(parts["mapping"])
    documents = [
        dict(
            stage="calibration", **{k: v for k, v in cal.items() if k != "raw_sha256"}
        ),
        dict(
            stage="mapping",
            kind=cal["kind"],
            run=witness["run"],
            **{k: v for k, v in mapping.items() if k != "raw_sha256"},
        ),
        dict(
            stage="capture",
            kind=cal["kind"],
            run=witness["run"],
            source=witness["source"],
            events=[r["raw_sha256"] for r in witness["rows"]],
        ),
    ]
    for r in witness["rows"]:
        documents.append(
            dict(
                stage="event",
                kind=cal["kind"],
                event=r["event"],
                label=r["pulse_utc_ns"] + r["since_pulse_ns"],
                source=witness["source"],
                available=r["available"],
                lock=r["lock"],
                leap=r["leap"],
                step=r["step"],
            )
        )
    total = 0
    for digest, expected in zip(hashes, documents, strict=True):
        w.require(w.digest(digest), "noncanonical artifact identity")
        data = read(digest)
        total += len(data)
        w.require(
            0 < len(data) <= 16_000_000
            and total <= 64_000_000
            and sha(data) == digest
            and data == encode(expected),
            "missing or altered evidence",
        )
    return len(hashes)


def load(folder: Path) -> dict:
    root = folder.resolve(strict=True)

    def file(relative: str) -> bytes:
        p = root / relative
        w.require(
            p.resolve(strict=True).is_relative_to(root)
            and p.is_file()
            and not p.is_symlink(),
            "unsafe bundle member",
        )
        return _bytes(p, 16_000_000)

    parts = {k: file(k + ".json") for k in w.FILES}
    result = w.review(parts, file("receipt.json"))
    result["artifacts"] = verify_artifacts(
        parts, lambda digest: file("artifacts/" + digest + ".bin")
    )
    return result


def rehearse() -> dict:
    parts, seal, blobs = fixture()
    result = w.review(parts, seal)
    result["artifacts"] = verify_artifacts(parts, blobs.__getitem__)
    expected = dict(
        application=1, comparison=1, unresolved=1, tie=1, abstained=1, missing_witness=1
    )
    if result["outcomes"] != expected:
        raise ArithmeticError("fixture score")
    return result


def export_example(folder: Path) -> None:
    """Create an explicitly synthetic worked example. Publish its receipt last."""
    parts, seal, blobs = fixture()
    folder.mkdir(exist_ok=False)
    (folder / "artifacts").mkdir()
    for name, raw in parts.items():
        write_once(folder / (name + ".json"), raw)
    for digest, raw in blobs.items():
        write_once(folder / "artifacts" / (digest + ".bin"), raw)
    write_once(folder / "receipt.json", seal)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--rehearse", action="store_true")
    modes.add_argument("--bundle", type=Path)
    parser.add_argument("--example-dir", type=Path, help="Fresh folder for --rehearse only")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.example_dir is not None and not args.rehearse:
        parser.error("--example-dir requires --rehearse")
    try:
        result = rehearse() if args.rehearse else load(args.bundle)
        if args.example_dir is not None:
            export_example(args.example_dir)
            if load(args.example_dir) != result:
                raise ArithmeticError("example round trip")
        write_once(args.output, encode(result))
        return (
            0
            if args.rehearse
            or (
                result["within_allocations"] and result["paired"] == result["scheduled"]
            )
            else 3
        )
    except ArithmeticError:
        logging.error("Independent witness fixture failed")
        return 1
    except ERRORS as exc:
        logging.error(
            "Witness refused (%s). Check typed evidence, raw artifacts and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
