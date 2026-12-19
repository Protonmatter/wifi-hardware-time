"""B14.8A. Offline clock hypotheses and physical-evidence controls only."""

from __future__ import annotations

import argparse
from fractions import Fraction as F
import inspect
import logging
from pathlib import Path
import subprocess
from typing import Any

from clock_observer import clock_closure as cc
from clock_observer.station_handoff import require
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from verification import clock_archive

PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B14.8A.md"


def controls() -> dict:
    phases = []
    for p in (0, 48):
        pairs = [(n, (5 * n + p) // 96) for n in range(96, 192)]
        allowed = cc.phases(pairs)
        if allowed != (p, p) or cc.phases([*pairs, (192, 11)]) is not None:
            raise ArithmeticError("common phase")
        phases.append(list(allowed))
    widths = []
    for s in range(5, 10):
        a, b = cc.inverse(s)
        if not (
            5 * (a - 1) // 96 < s == 5 * a // 96 == 5 * b // 96 < 5 * (b + 1) // 96
        ):
            raise ArithmeticError("inverse conversion")
        widths.append(b - a + 1)
    examples = cc.mechanisms()
    if len({tuple(v["words"]) for v in examples.values()}) != 1 or widths != [
        20,
        19,
        19,
        19,
        19,
    ]:
        raise ArithmeticError("alias witness")

    # A shared reference error cancels.
    def reading(value: int, origin: str, sign: int) -> cc.Reading:
        return cc.Reading(value, "test", 1, 1, origin, 0, 1000, 50, (("common", sign),))

    residual = cc.closure(
        reading(1300, "tsf", 200),
        reading(1000, "reference", 200),
        reading(300, "independent_offset", 0),
        500,
    )
    if residual != (-150, 150):
        raise ArithmeticError("closure")
    # Ordinary no-wrap branch of the public two-offset example. The
    # separately obtained host timestamp is never substituted for Q.
    ticks = 1921
    q_us = ticks * 10 // 192
    chain = cc.closure(
        reading(120 * cc.PS, "tsf", 0),
        reading(q_us * cc.PS, "reference", 0),
        reading(23 * cc.PS, "independent_offset", 0),
        500,
        global_offset=reading(-3 * cc.PS, "global_offset", 0),
    )
    if chain != (-200, 200) or not cc.inverse(q_us)[0] <= ticks <= cc.inverse(q_us)[1]:
        raise ArithmeticError("two-offset control")
    return dict(
        phase_intersections=phases,
        counts_by_mod5=widths,
        mechanisms=examples,
        closure_ps=list(residual),
        two_offset_closure_ps=list(chain),
        observed_hardware=False,
    )


def session(folder: Path, api: Any, seen: set[str]) -> dict:
    # The existing archive validators depend on Windows. Generated controls
    # and saved-text unit tests must not initialize those clock bindings.
    from clock_observer import (
        capture_identity as ci,
        capture_records as cr,
        soc_clock as sc,
        station,
    )
    from verification import (
        cadence_study as cadence,
        capture_identity_study as identity,
        phase_study as phase,
    )
    from verification.stability_study import STATION

    require(
        (cc.TICK, cc.SLOW, cc.FAST, cc.PPM) == (ci.TICK, ci.SLOW, ci.FAST, ci.PPM),
        "model mismatch",
    )
    key, rows, _, _, _ = cadence._measure(folder, api, seen)
    pins = station._hashes(folder)
    require(sha(encode(pins)) == key, "session change")

    def read(name: str) -> list[dict]:
        return phase.sidecar(folder, pins, name + ".jsonl")

    req, slots, live, raw = map(
        read, ("requests", "sampler-schedule", "live-observer", "raw-timing")
    )
    require(
        raw[0]["kind"] == "header"
        and raw[-1]["kind"] == "summary"
        and raw[0]["clock_type"] == 1
        and raw[0]["perf_frequency_hz"] == sc.HZ
        and raw[0]["events_lost"] == raw[0]["buffers_lost"] == 0,
        "historical trace header",
    )
    commands, groups = cr.parse(raw[1:-1], [v for v in live if v["kind"] in cr.FIELDS])
    ledger = identity.account(commands, groups, req, slots, rows)
    schedule = {x["report_raw_qpc"] for x in slots}
    extra = cc.excursions([cc.Group(g.at, g.tsf, g.soc) for g in groups], schedule)
    require(
        len(extra) == ledger["unassigned"] and station._hashes(folder) == pins,
        "unassigned count or changed session",
    )
    segments = sc.segments(rows)
    admitted = [
        [cc.Tag(v.seq, v.lo, v.hi, v.tsf, v.soc) for v in seg] for seg in segments
    ]
    # Separate, exploratory host-only inequality. The earlier scheduled
    # request supplies a lower bound only under the stated freshness premise.
    earlier = [v for v in groups if v.at in schedule]
    others = [v for v in groups if v.at not in schedule]
    accepted = {r.hi for r in rows}
    for v, details in zip(others, extra, strict=True):
        index = details["after"] - 1
        anchor = earlier[index]
        require(anchor.at == slots[index]["report_raw_qpc"], "wrong anchor")
        details["anchor_accepted"] = anchor.at in accepted
        details["causal_attoseconds"] = cc.causal_excess(
            req[index]["qpc_request_before"], v.at, anchor.tsf, v.tsf
        )
    baseline = [
        cc.causal_excess(x.lo, y.hi, x.tsf, y.tsf)
        for segment in segments
        for x, y in zip(segment, segment[1:])
    ]
    pairs = [
        dict(gap_ticks=y.at - x.at, intervening=b["after"] - a["after"])
        for x, y, a, b in zip(
            others[::2], others[1::2], extra[::2], extra[1::2], strict=True
        )
    ]
    comparisons = ci.pair_scan(segments)
    for conflict in comparisons["conflicts"]["100"]:
        # Minimum *additional* TSF difference allowance to touch the conditional
        # duration interval, with clock rate and all other terms held fixed.
        gap = F(*conflict["excess_tsf_ps"])
        conflict["extra_tsf_attoseconds"] = int(gap * 10**6)
    maps = []
    for group, points in zip(segments, admitted, strict=True):
        # A singleton supplies no increment constraints.
        if len(group) == 1:
            maps.append(
                dict(observations=1, affine_compatible=None, fixed_compatible=None)
            )
            continue
        fit = cc.mapping(points)
        proof = ci.witness(group)
        fit["witness"] = proof
        maps.append(fit)
    return dict(
        session=key,
        mode=STATION[key],
        raw_sha256=pins["raw-timing.jsonl"],
        ledger=ledger,
        unit_test=cc.units(admitted),
        segments=maps,
        comparisons=comparisons,
        exploratory=dict(
            scheduled=len(baseline),
            positive=sum(v > 0 for v in baseline),
            maximum_attoseconds=max(baseline),
            extra_pairs=pairs,
        ),
        extra=extra,
    )


def intersection(rows: list[dict]) -> dict | None:
    if not rows:
        return None
    low = max(v["excess_attoseconds"][0] for v in rows)
    high = min(v["excess_attoseconds"][1] for v in rows)
    return dict(
        count=len(rows),
        low=low,
        high=high,
        feasible=low <= high,
        integer_us_feasible=-(-low // 10**12) <= high // 10**12,
    )


def history(repo: Path, folders: list[Path]) -> dict:
    from clock_observer import station
    from verification.stability_study import STATION

    require(
        len(folders) == len({f.resolve(strict=True) for f in folders}) == len(STATION),
        "five sessions required",
    )
    seen: set[str] = set()
    with station.upstream(repo) as api:
        sessions = [session(f, api, seen) for f in folders]
    require(seen == set(STATION), "session roster")
    sessions.sort(key=lambda s: s["ledger"]["attempts"])
    extras = [v for s in sessions for v in s["extra"]]
    opposing = [v for v in extras if (v["entering"], v["leaving"]) == ("high", "low")]
    return dict(
        sessions=sessions,
        station_pin=station.PIN,
        common_excess_attoseconds=dict(
            all_extras=intersection(extras), high_then_low=intersection(opposing)
        ),
    )


def report(repo: Path | None, folders: list[Path] | None) -> dict:
    require((repo is None) == (folders is None), "partial inputs")
    files = [
        PLAN,
        PLAN.with_name("CAUSAL-CONTROL-B14.8A.md"),
        Path(inspect.getfile(clock_archive)),
        Path(__file__),
        Path(inspect.getfile(cc)),
        Path(inspect.getfile(require)),
    ]
    if repo is not None:
        from clock_observer import capture_identity, capture_records, soc_clock, station
        from verification import (
            cadence_study,
            capture_identity_study,
            phase_study,
            soc_study,
            stability_study,
        )

        files.extend(
            Path(inspect.getfile(m))
            for m in (
                capture_identity,
                capture_records,
                soc_clock,
                station,
                cadence_study,
                capture_identity_study,
                phase_study,
                soc_study,
                stability_study,
            )
        )
    pins = {p.name: sha(p.read_bytes()) for p in files}
    example = controls()
    data = history(repo, folders) if repo is not None and folders is not None else None
    require(all(sha(p.read_bytes()) == pins[p.name] for p in files), "source changed")
    return dict(
        schema="wht/clock-closure-v1",
        sources=pins,
        controls=example,
        historical=data,
        historical_independent_offset=None,
        physical_skew_ps=None,
        atomic_established=False,
        qualified=False,
        acquisition_authorized=False,
        change_policy=False,
        utc_error_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--wht", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        require(
            args.simulate == (args.wht is None and args.station is None),
            "choose one mode",
        )
        clock_archive.output_path(args.output)
        result = report(args.wht, args.station)
        write_once(clock_archive.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Clock control or witness verification failed.")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Clock study refused (%s). Check archive pins, order and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
