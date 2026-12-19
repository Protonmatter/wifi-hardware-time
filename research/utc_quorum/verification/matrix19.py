"""Offline B14.19B joint roster. This entry point cannot open a measurement socket."""

from __future__ import annotations
import argparse
from collections import Counter
from dataclasses import dataclass, replace
import json
import logging
from pathlib import Path
from clock_observer.capture import sha, encode, write_once
from clock_observer.clock_closure import number
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import (
    capability19 as cap,
    clock_archive as ca,
    option19 as opt,
    loopback18 as first,
    receive_study18 as later,
)

ORDER = ("off", "rx", "both", "tx", "tx", "both", "rx", "off")
WIFI = "e4fe657bf21e9f3dea9e556609c2c9b254b3742caf1ced1af5b701d37e174aad"


@dataclass(frozen=True)
class Comparison:
    """Generated intake checklist. No automatic qualification."""

    epoch: int
    map_epoch: int
    available: int
    use: int
    expiry: int
    path: str
    owned_peer: bool
    matched_bytes: bool
    same_physical_frame: bool
    resolved_retry: bool
    independent_reference: bool
    source_proved: bool
    bounded_mapping: bool
    plane_calibrated: bool
    values: tuple[int, ...]


def candidate(matrix: dict, item: Comparison, direction: str, source: str) -> bool:
    require(
        direction in ("rx", "tx") and source in ("hardware", "software"),
        "direction or clock",
    )
    flags = (
        {"all_receive"} if direction == "rx" else {"all_transmit", "tagged_transmit"}
    )
    return (
        matrix["consistency"] == "subset"
        and any(
            r["flag"] in flags
            and r["layer"] == source
            and r["active"] == r["supported"] == 1
            for r in matrix["flags"]
        )
        and (source == "software" or matrix["common_cross_scale"] is True)
        and item.path == "owned_unicast_udp"
        and all(
            x is True
            for x in (
                item.owned_peer,
                item.matched_bytes,
                item.same_physical_frame,
                item.resolved_retry,
                item.independent_reference,
                item.source_proved,
                item.bounded_mapping,
                item.plane_calibrated,
            )
        )
        and all(
            number(t)
            for t in (item.epoch, item.map_epoch, item.available, item.use, item.expiry)
        )
        and item.epoch == item.map_epoch > 0
        and item.available <= item.use < item.expiry
        and type(item.values) is tuple
        and len(item.values) >= 2
        and all(number(t) and t > 0 for t in item.values)
        and all(x < y for x, y in zip(item.values, item.values[1:]))
    )


def controls() -> dict:
    hw = dict.fromkeys(cap.GENERAL + cap.PTP, 0)
    hw["all_receive"] = hw["tagged_transmit"] = 1
    v = dict(
        hardware_capabilities=hw,
        software_capabilities=dict.fromkeys(cap.GENERAL, 0),
        hardware_clock_frequency_hz="10000000",
        supports_cross_timestamp=1,
    )
    snapshot = cap.api(0, v)
    matrix = cap.matrix(snapshot, snapshot)
    proof = Comparison(
        1,
        1,
        300,
        450,
        500,
        "owned_unicast_udp",
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        True,
        (1, 2),
    )
    negatives = [
        replace(proof, map_epoch=2),
        replace(proof, expiry=450),
        replace(proof, path="loopback"),
        replace(proof, values=(0, 1)),
        replace(proof, matched_bytes=False),
        replace(proof, same_physical_frame=False),
        replace(proof, resolved_retry=False),
        replace(proof, independent_reference=False),
        replace(proof, available=451),
    ]
    for d in ("rx", "tx"):
        if (
            not candidate(matrix, proof, d, "hardware")
            or any(candidate(matrix, b, d, "hardware") for b in negatives)
            or candidate(matrix, proof, d, "software")
        ):
            raise ArithmeticError("comparison evidence")
    return dict(
        generated=True,
        reviewable_directions=2,
        negative_per_direction=len(negatives) + 1,
        qualified=False,
    )


def combine(rows: list[dict]) -> dict:
    require(tuple(x["mode"] for x in rows) == ORDER, "incomplete or reordered controls")
    result = {}
    for mode in ORDER[:4]:
        pair = [x for x in rows if x["mode"] == mode]
        require(
            all(
                x["echoes"] == 8 and x["injected"] is False and x["qualified"] is False
                for x in pair
            ),
            "invalid session",
        )
        totals = {}
        for key in ("rx", "rx_changes", "control_bytes", "tx", "tx_changes"):
            counts: Counter[str] = Counter()
            for x in pair:
                counts.update(x[key])
            totals[key] = dict(counts)
        result[mode] = dict(
            **totals,
            echoes=16,
            tx_requested=mode in ("both", "tx"),
            rx_requested=mode in ("both", "rx"),
            tx_lookups=sum(x["tx_lookups"] for x in pair),
            unused_unavailable=sum(x["unsent_error"] == 10035 for x in pair),
        )
    return result


def analyze(paths: list[Path], digests: list[str]) -> dict:
    require(
        len(paths) == len(digests) == len(set(digests)) == 14 and digests[0] == WIFI,
        "trusted roster",
    )
    raw = []
    for p, h in zip(paths, digests, strict=True):
        require(ca.digest(p, 512000) == h, "changed input")
        body = p.read_bytes()
        require(sha(body) == h, "identity")
        raw.append(body)
    prior = json.loads(raw[0])
    old = prior["control"]
    current = cap.replay(raw[1], digests[1])
    require(
        current["snapshot"]["driver"] == prior["inventory"]["driver"]
        and current["snapshot"]["version"] == prior["inventory"]["version"],
        "driver build mismatch",
    )
    seen: set[str] = set()
    arms = []
    past = []
    for i, entry in enumerate(raw[2:]):
        if i < 2:
            summary = first.replay(entry, digests[i + 2])
        elif i < 4:
            summary = later.replay(entry, digests[i + 2])
            require(summary["odd"] is (i == 3), "prior arm")
        else:
            summary = opt.replay(entry, digests[i + 2])
        hashes = set(json.loads(entry)["hashes"])
        require(
            len(hashes) == 8 and hashes.isdisjoint(seen), "duplicated packet identity"
        )
        seen.update(hashes)
        stats = summary.get("association", summary)
        fields = ("echoes", "tx", "rx", "control_bytes", "tx_lookups", "unsent_error")
        concise = {key: stats[key] for key in fields}
        if i < 4:
            past.append(
                dict(
                    **concise,
                    rx_changes=summary.get("rx_changes"),
                    tx_changes=stats["changed"],
                )
            )
        else:
            arms.append(
                dict(
                    **concise,
                    **{
                        k: stats[k]
                        for k in (
                            "mode",
                            "rx_changes",
                            "tx_changes",
                            "qualified",
                            "injected",
                        )
                    },
                )
            )
    return dict(
        schema="wht/support-matrix-v1",
        sources={
            **current["sources"],
            **opt.sources(),
            **later.sources(),
            Path(__file__).name: sha(Path(__file__).read_bytes()),
        },
        digests=digests,
        adapter=current["matrix"],
        inventory=current["snapshot"],
        inf_keywords=prior["inventory"]["keywords"],
        prior_wifi={
            k: old[k]
            for k in (
                "capabilities",
                "attempted",
                "tx_zero",
                "tx_usable",
                "tx_overwrite_known",
                "echoes",
                "rx_calls",
                "terminal",
            )
        },
        prior_loopback=past,
        blocks=[arms[:4], arms[4:]],
        totals=combine(arms),
        unique_records=len(seen),
        comparison=controls(),
        positive_nic=None,
        eligible_peer=None,
        qualified=False,
        utc_error_ns=None,
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--inputs", nargs=14, type=Path, required=True)
    cli.add_argument("--digests", nargs=14, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        report = analyze(args.inputs, args.digests)
        write_once(target, encode(report))
        return 3
    except ArithmeticError:
        logging.error("Comparison controls disagree.")
        return 1
    except (*ERRORS, RuntimeError):
        logging.error(
            "Wrong order, incomplete or inconsistent evidence. Check the original manifest."
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
