"""Compare adjustment cadences on matched one-second blocks from one verified 40 Hz run."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, replace
from fractions import Fraction
import logging
from pathlib import Path
import sys

from .capture import Record, encode, read, sha, write_once
from .model import Model, NS, Observation, Policy

VERSION = "wht/adjustment-cadence-v1"
NATIVE = 40
RATES = (4, 10, 20, NATIVE)
Score = dict[str, int]


def _integrate(rows: list[Observation], hz: int) -> Score | None:
    """Restart the origin only after checking continuity on the full native series."""
    m = Model()
    for i, sample in enumerate(rows[:: NATIVE // hz]):
        # A skipped native observation is intentional here. Preserve timestamps
        # and renumber only the subsequence delivered to the integrator.
        p = m.push(replace(sample, slot=i))
        if p.state != ("tracking" if i else "anchor"):
            return None
    if p.residual_fs is None or p.low_fs is None or p.high_fs is None:
        return None
    return dict(residual_fs=p.residual_fs, low_fs=p.low_fs, high_fs=p.high_fs)


def _coefficients(rows: list[Observation], hz: int) -> dict[int, Fraction]:
    """Coefficient of each native read time in wall change minus integrated rate."""
    terms: dict[int, Fraction] = {}
    previous = Fraction(0)
    for i in range(0, NATIVE, NATIVE // hz):
        rate = rows[i].ratio
        if rate != previous:
            terms[i] = rate - previous
        previous = rate
    terms[NATIVE] = -previous
    return terms


def _paired(rows: list[Observation], ref: dict[int, Fraction], hz: int) -> dict[str, str]:
    """Supplementary exact comparison with the same read time in both calculations.

    Let A be the 4 Hz residual and B the other residual. A²-B² has the sign
    of (A-B)(A+B). Find both affine ranges over the native read brackets.
    Strict ordering requires both signs fixed. A factor identically zero
    proves a tie. Units cancel. Work with twice-nanoseconds throughout.
    """
    test = _coefficients(rows, hz)
    if ref == test:
        return dict(midpoint="equal", bracket="equal")
    wall = rows[-1].best[2] - rows[0].best[2]
    ranges = []
    for sign in (-1, 1):
        center = Fraction(2 * wall * (1 + sign))
        radius = Fraction(0)
        for i in sorted(ref.keys() | test.keys()):
            c = ref.get(i, Fraction(0)) + sign * test.get(i, Fraction(0))
            lo, hi, _ = rows[i].best
            center += c * (hi + lo)
            radius += abs(c) * (hi - lo)
        ranges.append((center, radius))
    product = ranges[0][0] * ranges[1][0]
    midpoint = "smaller" if product > 0 else "larger" if product < 0 else "equal"
    if any(c == h == 0 for c, h in ranges):
        bracket = "equal"
    elif all(abs(c) > h for c, h in ranges):
        bracket = midpoint
    else:
        bracket = "unresolved"
    return dict(midpoint=midpoint, bracket=bracket)


def _block(record: Record, index: dict[int, int], second: int) -> dict:
    first = second * NATIVE
    i = index.get(first)
    if i is None or index.get(first + NATIVE) != i + NATIVE:
        return dict(second=second, reason="missing_slot")
    # Validated native slots increase strictly. Both endpoints with exactly
    # 40 intervening steps prove all scheduled slots were observed.
    points = record.points[i : i + NATIVE + 1]
    if any(p.state == "invalid" for p in points):
        return dict(second=second, reason="invalid_sample")
    if points[0].epoch != points[-1].epoch:
        return dict(second=second, reason="epoch_break")
    rows = record.rows[i : i + NATIVE + 1]
    scores = {}
    for hz in RATES:
        value = _integrate(rows, hz)
        if value is None:
            return dict(second=second, reason="retained_interval_invalid")
        scores[str(hz)] = value
    # This stratification is descriptive only. No later observation is an
    # input to an earlier prediction. Include changes first seen at the end.
    initial = rows[0].ratio
    changed = any(s.ratio != initial for s in rows[1:])
    ref = _coefficients(rows, 4)
    pairs = {str(h): _paired(rows, ref, h) for h in RATES}
    return dict(second=second, reason=None, rate_change=changed, rates=scores, pairs=pairs)


def summarize(scores: list[Score], baseline: list[Score]) -> dict:
    """Use integer nearest ranks and compare magnitudes before sorting."""
    paired = Counter({"smaller": 0, "equal": 0, "larger": 0})
    for a, b in zip(scores, baseline, strict=True):
        x, y = abs(a["residual_fs"]), abs(b["residual_fs"])
        paired["smaller" if x < y else "larger" if x > y else "equal"] += 1
    values = sorted(abs(r["residual_fs"]) for r in scores)
    n = len(values)
    return dict(
        n=n,
        median_abs_fs=values[(n - 1) // 2] if n else None,
        p95_abs_fs=values[(95 * n - 1) // 100] if n else None,
        peak_abs_fs=values[-1] if n else None,
        peak_bracket_fs=max((max(abs(r["low_fs"]), abs(r["high_fs"])) for r in scores), default=None),
        excludes_zero=sum(r["low_fs"] > 0 or r["high_fs"] < 0 for r in scores),
        rounded_vs_4hz=dict(paired),
    )


def compare(record: Record) -> dict:
    """Input must come from capture.read, which verifies all native points and hashes."""
    plan = record.plan
    if (
        plan["period_ns"] != NS // NATIVE
        or plan["reads"] != 7
        or encode(plan["policy"]) != encode(asdict(Policy()))
    ):
        raise ValueError("expected a 40 Hz, seven-read recording with the default v1 policy")
    index = {s.slot: i for i, s in enumerate(record.rows)}
    seconds = plan["seconds"]
    blocks = [_block(record, index, k) for k in range(seconds)]
    matched = [b for b in blocks if b["reason"] is None]
    groups: dict[str, dict[str, dict]] = {}
    for label, keep in (("all", None), ("changed", True), ("unchanged", False)):
        selected = [b for b in matched if keep is None or b["rate_change"] is keep]
        reference = [b["rates"]["4"] for b in selected]
        groups[label] = {}
        for hz in RATES:
            key = str(hz)
            stats = summarize([b["rates"][key] for b in selected], reference)
            for kind in ("midpoint", "bracket"):
                counts = Counter({"smaller": 0, "equal": 0, "larger": 0})
                if kind == "bracket":
                    counts["unresolved"] = 0
                counts.update(b["pairs"][key][kind] for b in selected)
                stats[kind + "_vs_4hz"] = dict(counts)
            groups[label][key] = stats
    return dict(
        schema=VERSION,
        campaign_pass=False,
        label=plan["label"],
        scheduled=seconds,
        matched=len(matched),
        coverage_ok=100 * len(matched) >= 95 * seconds,
        all_ac=all(r.power == "ac" for r in record.rows),
        excluded=dict(Counter(b["reason"] for b in blocks if b["reason"])),
        input_sha256={k: record.complete[k] for k in ("plan_sha256", "observations_sha256")},
        groups=groups,
        blocks=blocks,
    )


def select_rate(desktop: dict, loaded: dict) -> dict:
    """Apply the frozen B1 follow-up rule to two recomputed arms, conditional on the labels."""
    if (desktop["label"], loaded["label"]) != ("idle", "loaded"):
        raise ValueError("expected the desktop run followed by the loaded run")
    arms = (desktop, loaded)
    sufficient = all(a["scheduled"] == 480 and a["all_ac"] and a["coverage_ok"] for a in arms)
    candidates = []
    if sufficient:
        for hz in RATES[1:]:
            for a in arms:
                stats = a["groups"]["all"]
                ref, test = stats["4"], stats[str(hz)]
                if test["p95_abs_fs"] >= ref["p95_abs_fs"] or test["peak_abs_fs"] > ref["peak_abs_fs"]:
                    break
            else:
                candidates.append(hz)
    return dict(
        sufficient=sufficient,
        candidates_hz=candidates,
        candidate_hz=candidates[0] if candidates else None,
        workload_verified=False,
        default_changed=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--loaded", type=Path, help="second independent 480 s arm for the B1 decision")
    parser.add_argument("--output", type=Path, required=True, help="fresh private output file")
    args = parser.parse_args()
    try:
        first = read(args.directory)
        result = compare(first)
        sufficient = result["coverage_ok"]
        if args.loaded:
            second = read(args.loaded)
            if (
                first.plan["qpc_hz"] != second.plan["qpc_hz"]
                or first.complete["end_ns"] >= second.complete["start_ns"]
            ):
                raise ValueError("expected sequential arms on one QPC scale")
            loaded = compare(second)
            choice = select_rate(result, loaded)
            sufficient = choice["sufficient"]
            result = dict(
                schema="wht/b1-paired-v1", campaign_pass=False, decision=choice, desktop=result, loaded=loaded
            )
        result["analysis_sha256"] = sha(Path(__file__).read_bytes())
        write_once(args.output, encode(result))
        if args.loaded:
            result = {"schema": result["schema"], "decision": result["decision"]}
        sys.stdout.buffer.write(encode({k: v for k, v in result.items() if k != "blocks"}))
    except FileExistsError:
        logging.error("Choose a fresh output path")
        return 2
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as exc:
        logging.error("Cannot verify or score the native recording (%s)", type(exc).__name__)
        return 2
    return 0 if sufficient else 3


if __name__ == "__main__":
    sys.exit(main())
