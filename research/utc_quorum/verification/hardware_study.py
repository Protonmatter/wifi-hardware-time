"""B14.1 offline equipment trade study. No acquisition or purchasing decision."""

from __future__ import annotations

import argparse
from dataclasses import asdict
from fractions import Fraction
import logging
from pathlib import Path

from clock_observer import hardware as h
from clock_observer.application import CAP, number, require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.model import NS
from clock_observer.placement_evidence import _bytes
from clock_observer.reference import MAX_ROUTE, MAX_SOURCE
from clock_observer.witness import canonical
from verification.reference_replay import b12, local_report

SECONDS = (5, 30, 60, 100, 110, 120)
PROTOCOL = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.1.md"


def sensitivity(guards: list[int], slots: int) -> dict:
    """Count possible starting budgets without inventing a future endpoint."""
    require(
        number(slots)
        and len(guards) <= slots
        and all(number(g) and g <= CAP for g in guards),
        "invalid historical release guards",
    )
    return dict(
        slots=slots,
        released=len(guards),
        min_guard_ns=min(guards, default=None),
        max_guard_ns=max(guards, default=None),
        within_guard={
            str(s): sum(h.margins(s * NS, 0, 0, 0, g)[1] >= 0 for g in guards)
            for s in SECONDS
        },
    )


def history(folder: Path) -> dict:
    # First reproduce every caller disposition. Re-bind the second read to those
    # exact bytes before extracting any guards. Preserve all scheduled slots.
    verified = local_report(folder)
    seal = _bytes(folder / "complete.json")
    require(sha(seal) == verified["seal"], "changed receipt")
    periods, all_guards = [], []
    for i, record in enumerate(canonical(seal)["periods"], 1):
        raw = _bytes(folder / f"period-{i}.json", 4_000_000)
        require(sha(raw) == record["sha256"], "changed period")
        rows = canonical(raw)["events"]
        guards = [
            row["caller"]["guard"]
            for row in rows
            if row is not None and row["caller"]["check"] == "ok"
        ]
        periods.append(sensitivity(guards, len(rows)))
        all_guards.extend(guards)
    return dict(
        seal=verified["seal"],
        sufficient=verified["sufficient"],
        inputs="recorded local schedule with synthetic application inputs",
        periods=periods,
        total=sensitivity(all_guards, sum(p["slots"] for p in periods)),
    )


def routes() -> dict:
    # Same hypothetical charges across methods to isolate enclosure width.
    terms = {
        "source": dict(radius_ns=20_000, residual_bias_ns=0),
        "transfer": dict(radius_ns=15_000, residual_bias_ns=0),
        "calibration": dict(radius_ns=5_000, residual_bias_ns=0),
    }
    domain = h.Domain("demo", "timer", 1)
    event = (10, 11)

    def marks(a: str, b: str, span: int) -> tuple[h.Mark, h.Mark]:
        return (
            h.Mark(domain, a, 1, 9, NS, True),
            h.Mark(domain, b, 2, 12, NS + span, True),
        )

    def route(
        candidates: list[str],
        blockers: list[str],
        test: str,
        pair: tuple[h.Mark, h.Mark],
        latch: h.Latch | None = None,
    ) -> dict:
        if latch:
            budget = h.latched(event, *pair, latch, Fraction(1), 10, terms)
        else:
            budget = h.enclose(event, *pair, terms)
        return dict(
            candidates=candidates,
            blockers=blockers,
            next_test=test,
            decision="hold",
            example=dict(
                synthetic=True,
                fixed_ns=terms,
                marks=[asdict(m) for m in pair],
                event=list(event),
                pulse=asdict(latch) if latch else None,
                ns_per_tick=1 if latch else None,
                rate_ppb=10 if latch else None,
                association_ns=budget.association,
                holdover_ns=budget.holdover,
                radius_ns=budget.radius,
                fits=budget.fits,
            ),
        )

    return {
        "A": route(
            ["Realtek RTL8156 family if available", "StarTech US1GC30B2"],
            ["wired route", "two distinct server-stamped transactions", "new intake"],
            "Bound full server TX to next server RX span around each target.",
            marks("server-tx", "server-rx", 200_001),
        ),
        "B": route(
            ["NVIDIA MCX623106PN-CDAT", "Intel E810-XXVDA4T"],
            [
                "supported PCIe path",
                "ARM64 edge API",
                "identical unslewed hardware counter",
            ],
            "Match a labeled PPS input to two fresh cross records on this host.",
            marks("cross", "cross", 30_000),
            h.Latch(domain, NS // 2, NS + NS // 2, "input", True),
        ),
        "C": route(
            ["Microchip bc637PCIe", "u-blox EVK-F9T-20 (event marker only)"],
            [
                "fresh device time calls",
                "ARM64 interface",
                "separate R12 Ethernet",
                "new intake",
            ],
            "Demonstrate synchronous read placement using independent edge evidence.",
            marks("device", "device", 20_000),
        ),
    }


def report(folder: Path | None = None) -> dict:
    design = []
    for seconds in SECONDS:
        room, guard = h.margins(seconds * NS, MAX_ROUTE, MAX_ROUTE, 0, 0)
        design.append(
            dict(
                seconds=seconds,
                growth_ns=CAP - guard,
                max_start_ns=guard,
                equal_radius_limit_ns=min(MAX_ROUTE, (CAP - guard) // 2),
                margin_at_route_limit_ns=room,
            )
        )
    return dict(
        schema="wht/hardware-study-v1",
        plan_sha256=sha(PROTOCOL.read_bytes()),
        source_candidates=[
            "Safran SecureSync 2400 GNSS",
            "Microchip SyncServer S650 GNSS",
        ],
        common_blockers=[
            "GNSS stratum 1 with PPS input",
            "simultaneous independent Ethernet",
            "UTC labels, calibration and transfer bounds",
        ],
        source_limit_ns=MAX_SOURCE,
        route_limit_ns=MAX_ROUTE,
        app_cap_ns=CAP,
        hypothesis_ppt=h.HYPOTHESIS_PPT,
        design=design,
        routes=routes(),
        local=history(folder) if folder else None,
        physical_events=0,
        physically_verified=False,
        procurement="hold",
        campaign_pass=False,
        calibrated_rate_ppm=None,
        utc_error_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--local", type=Path)
    args = parser.parse_args()
    try:
        result = report(args.local)
        write_once(args.output, encode(result))
        return 3 if result["local"] and not result["local"]["sufficient"] else 0
    except (ArithmeticError, b12.Disagreement):
        logging.error("Historical release or numerical disagreement.")
        return 1
    except (*ERRORS, RuntimeError) as exc:
        logging.error(
            "Design refused (%s). Check B13.3 seals and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
