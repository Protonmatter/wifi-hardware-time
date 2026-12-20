"""Independent B4 arithmetic and policy audit. Standard library only.

Use after the primary loader has checked provenance, power, workers, epochs
and chronological integrity. This verifier reads the private records again.
It has no capture or production-estimator imports.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from fractions import Fraction as F
import hashlib
import json
import logging
from math import floor, ceil
from pathlib import Path
import sys

MS = 10**6
NS = 10**9
FS = 10**6
MODES = ("base", "ms50", "ms20", "ms10", "ms5", "adaptive")


def check(test: bool, reason: str) -> None:
    if not test:
        raise AssertionError(reason)


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def ratio(q: dict) -> F | None:
    if q["error"] or q["disabled"] or not (q["adjusted"] and q["nominal"]):
        return None
    return F(q["nominal"], q["adjusted"])


def intervals(events: list[dict], mode: str) -> list[int]:
    """Derive relative spacing directly from rational rate changes."""
    previous = None
    at = None
    result = []
    for event in events:
        rate = ratio(event)
        now = event["available"]
        if rate is None:
            at = None
        elif previous is not None and previous != rate:
            at = now
        previous = rate
        if mode == "base":
            step = 250 * MS
        elif mode != "adaptive":
            step = int(mode[2:]) * MS
        else:
            step = 50 * MS
            if at is not None:
                phase = now - at
                # First possible opportunity whose right edge has not passed.
                k = max(1, (phase - 40 * MS + NS - 1) // NS)
                if k <= 4:
                    to_open = k * NS - 80 * MS - phase
                    step = 5 * MS if to_open <= 0 else min(step, to_open)
        result.append(step)
    return result


def _validate_calls(events: list[dict], steps: list[int], waits: list[list[int]], mode: str) -> None:
    index = -1
    for start, wanted, returned, wall in waits:
        while index + 1 < len(events) and events[index + 1]["available"] <= start:
            index += 1
        deadline = wall
        if index >= 0 and mode != "base":
            due = events[index]["available"] + steps[index]
            if wall - due > 500_000:
                deadline = due
        check(wanted == deadline and start < wanted and returned >= start, "wait deadline")
    for i, q in enumerate(events):
        if "guard" in q and q["guard"] is None:
            check(i > 0 and q["begin"] >= events[i - 1]["available"] + steps[i - 1], "early periodic read")


def _rank(values: list[int], pct: int = 95) -> int | None:
    return sorted(values)[-1 - len(values) * (100 - pct) // 100] if values else None


def _extremes(rows: list[dict], events: list[dict], item: dict) -> None:
    """A slope change contributes for the remainder of the horizon.
    Compute each trajectory at all four exact shared endpoint corners.
    """
    a, b = [min(r["reads"], key=lambda z: z[1] - z[0]) for r in (rows[0], rows[-1])]
    first = ratio(rows[0])
    if first is None:
        raise AssertionError("invalid anchor")
    lanes = []
    for key, stream in (("sparse", rows[1:-1]), ("selected", events)):
        freq = first
        extra = F(0)
        for q in stream:
            when = q["available"]
            if when <= rows[0]["available"] or when > b[0]:
                continue
            new = ratio(q)
            if new is None:
                raise AssertionError("invalid rate inside retained second")
            extra += (new - freq) * when
            freq = new
        # Elapsed wall = f_last*b - f_first*a - sum(delta_f*t).
        corners = [(b[2] - a[2] + extra + first * x - freq * y) * FS for x in a[:2] for y in b[:2]]
        check(
            item[key]
            == dict(
                residual_fs=round(sum(corners) / 4), low_fs=floor(min(corners)), high_fs=ceil(max(corners))
            ),
            "error or interval differs",
        )
        lanes.append(corners)
    x, y = lanes
    mid = abs(sum(x)) - abs(sum(y))
    label = "smaller" if mid > 0 else "equal" if mid == 0 else "larger"
    check(item["midpoint"] == label, "paired midpoint sign")
    factors = [[u + sign * v for u, v in zip(x, y, strict=True)] for sign in (-1, 1)]
    if any(min(k) == max(k) == 0 for k in factors):
        label = "equal"
    elif any(min(k) <= 0 <= max(k) for k in factors):
        label = "unresolved"
    check(item["bracket"] == label, "shared placement sign")


def _check_seconds(
    rows: list[dict], points: list[dict], events: list[dict], steps: list[int], scores: list[dict], mode: str
) -> None:
    slots = {r["slot"]: n for n, r in enumerate(rows)}
    pos = {q["slot"]: i for i, q in enumerate(events) if "slot" in q}
    check(len(scores) == 15, "wrong second count")
    for k, s in enumerate(scores):
        check(s["second"] == k, "seconds out of order")
        indices = range(4 * k, 4 * k + 5)
        if any(j not in slots for j in indices):
            check(s["reason"] == "missing_slot", "missing slot admitted")
            continue
        window = [rows[slots[j]] for j in indices]
        native = [points[slots[j]] for j in indices]
        left = pos[4 * k] - int(mode != "base")
        right = pos[4 * k + 4]
        calls = events[left : right + 1]
        reason = ""
        if any(p["state"] == "invalid" for p in native) or len({p["epoch"] for p in native}) > 1:
            reason = "discontinuity"
        elif not 1_900_000_000 <= native[-1]["q2"] - native[0]["q2"] <= 2_100_000_000:
            reason = "horizon"
        elif any(ratio(q) is None or q["available"] - q["begin"] > 5 * MS for q in calls):
            reason = "invalid_query"
        elif mode != "base" and any(ratio(events[pos[j] - 1]) != ratio(events[pos[j]]) for j in indices):
            reason = "guard_disagreement"
        elif any(
            events[j + 1]["available"] - events[j]["available"] > steps[j] + 15 * MS
            for j in range(left, right)
        ):
            reason = "query_gap"
        check(s["reason"] == reason, "second classification")
        if reason:
            check(set(s) == {"second", "reason"}, "excluded second scored")
        else:
            _extremes(window, calls, s)


def _stats(items: list[dict], stats: dict) -> None:
    good = [s for s in items if not s["reason"]]
    check(stats["eligible"] == len(good) and stats["scheduled"] == len(items), "observation counts")
    check(stats["excluded"] == dict(Counter(s["reason"] for s in items if s["reason"])), "exclusions")
    for name in ("midpoint", "bracket"):
        check(stats[name] == dict(Counter(s[name] for s in good)), "pair counts")
    for name in ("sparse", "selected"):
        x = [abs(s[name]["residual_fs"]) for s in good]
        lo = [max(0, s[name]["low_fs"], -s[name]["high_fs"]) for s in good]
        hi = [max(s[name]["high_fs"], -s[name]["low_fs"]) for s in good]
        check(
            stats[name]
            == dict(
                p95_fs=_rank(x),
                median_fs=_rank(x, 50),
                peak_fs=max(x, default=None),
                p95_range_fs=[_rank(lo), _rank(hi)],
            ),
            "absolute error summaries",
        )


def _changes(events: list[dict], steps: list[int], points: list[dict], mode: str) -> list[dict]:
    """Rebuild report-time brackets from the ordered sequence of query records."""
    positions = [i for i, e in enumerate(events) if "slot" in e]
    output = []
    for index, (a, b) in enumerate(zip(positions, positions[1:]), 1):
        start = a - int(mode != "base")
        slot = events[b]["slot"]
        item = dict(slot=slot, status="stable")
        output.append(item)
        if (
            slot != events[a]["slot"] + 1
            or points[index]["state"] != "tracking"
            or any(
                events[j + 1]["available"] - events[j]["available"] > steps[j] + 15 * MS
                for j in range(start, b)
            )
        ):
            item["status"] = "gap"
        elif mode == "base":
            item["status"] = "no_extra_stable" if ratio(events[a]) == ratio(events[b]) else "no_extra_change"
        elif any(ratio(q) is None or q["available"] - q["begin"] > 5 * MS for q in events[start : b + 1]):
            item["status"] = "invalid_query"
        elif ratio(events[start]) != ratio(events[a]) or ratio(events[b - 1]) != ratio(events[b]):
            item["status"] = "guard_disagreement"
        else:
            sequence = [events[start], *events[a + 1 : b]]
            states = [ratio(q) for q in sequence]
            if states[0] == states[-1]:
                if len(set(states)) != 1:
                    item["status"] = "hidden_excursion"
            else:
                k = states.index(states[-1])
                if len(set(states[:k])) != 1 or len(set(states[k:])) != 1:
                    item["status"] = "multiple"
                else:
                    item.update(
                        status="simple",
                        width_ns=sequence[k]["available"] - sequence[k - 1]["begin"],
                        earlier_return_ns=events[b]["available"] - sequence[k]["available"],
                    )
    return output


def _measure(folder: Path, receipt: dict, arm: dict) -> dict:
    mode = arm["policy"]
    side = (folder / "timing.json").read_bytes()
    done = (folder / "local" / "complete.json").read_bytes()
    raw = (folder / "local" / "observations.jsonl").read_bytes()
    native = json.loads(done)
    check(
        receipt["policy"] == mode
        and digest(side) == receipt["timing_sha256"]
        and digest(done) == receipt["native_sha256"]
        and digest(raw) == native["observations_sha256"],
        "input binding",
    )
    lines = [json.loads(row) for row in raw.splitlines()]
    rows = [r["observation"] for r in lines]
    points = [r["local"] for r in lines]
    trace = json.loads(side)
    extra = trace["queries"]
    waits = trace["waits"]
    check((not extra) == (mode == "base"), "unexpected instrumentation")
    events = sorted(rows + extra, key=lambda q: (q["available"], q["begin"]))
    steps = intervals(events, mode)
    _validate_calls(events, steps, waits, mode)
    _check_seconds(rows, points, events, steps, arm["seconds"], mode)
    check(arm["changes"] == _changes(events, steps, points, mode), "transition windows")
    _stats(arm["seconds"], arm["scores"])
    a, b, c = (receipt[n] for n in ("start", "stop", "saved"))
    reads = [min(r["reads"], key=lambda z: z[1] - z[0]) for r in rows]
    return dict(
        elapsed_twice_ns=(b[0] - a[0]) + (b[3] - a[3]),
        cpu_ns=b[1] - a[1],
        cycles=b[2] - a[2],
        flush_cpu_ns=c[1] - b[1],
        flush_cycles=c[2] - b[2],
        observations=len(rows),
        missed=61 - len(rows),
        extra=len(extra),
        waits=len(waits),
        bytes_written=len(raw) + len(side),
        sidecar_bytes=len(side),
        read_ns=[b - a for a, b, _ in reads],
        delay_ns=[r["available"] - ts[0] for r, ts in zip(rows, reads)],
        late_ns=[row["reads"][0][0] - native["start_ns"] - row["slot"] * 250 * MS for row in rows],
        overshoot_ns=[max(0, t[2] - t[1]) for t in waits],
        gap_ns=[y["available"] - x["available"] for x, y in zip(events, events[1:])],
    )


def _cost(raw: list[dict], reported: dict) -> None:
    for name, v in raw[0].items():
        if isinstance(v, list):
            data = [i for r in raw for i in r[name]]
            check(
                reported[name] == dict(median=_rank(data, 50), p95=_rank(data), peak=max(data, default=None)),
                "timing distribution",
            )
        else:
            check(reported[name] == sum(r[name] for r in raw), "accounting total")
    dt = reported["elapsed_twice_ns"]
    for name, value in (
        ("waits_per_s", 2 * NS * reported["waits"]),
        ("cycles_per_s", 2 * NS * reported["cycles"]),
        ("cpu_ms_per_min", 120_000 * reported["cpu_ns"]),
    ):
        check(reported[name] == float(F(value, dt)), "accounting normalization")


def _decide(groups: dict, summary: dict, reported: dict) -> None:
    all_covered = True
    defined = all(
        summary[label]["ms5"]["cost"][k] > 0 for label in ("idle", "loaded") for k in ("cycles", "waits")
    )
    passed = {m: True for m in MODES[1:]}
    worst = {m: F(0) for m in MODES[1:]}
    controls = []
    for label in ("idle", "loaded"):
        for mode in MODES:
            arms = groups[label, mode]
            cell = summary[label][mode]
            _stats([s for a in arms for s in a["seconds"]], cell["scores"])
            score = cell["scores"]
            valid = min(a["scores"]["eligible"] for a in arms) >= 13 and score["eligible"] >= 86
            all_covered &= valid
            wins = sum(
                a["scores"]["eligible"] > 0
                and a["scores"]["selected"]["p95_fs"] < a["scores"]["sparse"]["p95_fs"]
                for a in arms
            )
            benefit = (
                valid
                and wins >= 4
                and score["selected"]["p95_fs"] < score["sparse"]["p95_fs"]
                and score["selected"]["peak_fs"] <= score["sparse"]["peak_fs"]
            )
            check(
                (cell["benefit"], cell["covered"], cell["lower_p95_runs"]) == (benefit, valid, wins),
                "cell benefit",
            )
            c = cell["cost"]
            ref = summary[label]["ms5"]["cost"]
            base = summary[label]["base"]["cost"]
            cheaper = defined
            for key in ("cycles", "waits"):
                actual = F(c[key], c["elapsed_twice_ns"])
                other = F(ref[key], ref["elapsed_twice_ns"])
                cheaper &= actual <= other / 2
                compare = float(actual / other) if other else None
                check(cell[key + "_ratio_ms5"] == compare, "relative cost")
                check(
                    cell[key + "_delta_per_s"]
                    == float(2 * NS * (actual - F(base[key], base["elapsed_twice_ns"]))),
                    "baseline cost difference",
                )
                if key == "cycles" and mode != "base" and other:
                    worst[mode] = max(worst[mode], actual / other)
            misses = c["missed"] <= base["missed"]
            check(cell["no_more_misses"] == misses and cell["cost_ok"] == cheaper, "cost gate")
            if mode == "ms5":
                controls.append(benefit)
            if mode != "base":
                passed[mode] &= benefit and cheaper and misses
    choices = [m for m in passed if passed[m] and all_covered and defined]
    choice = min(choices, key=lambda m: (worst[m], MODES.index(m))) if choices else None
    check(
        reported
        == dict(
            coverage_ok=all_covered,
            reference_cost_available=defined,
            sufficient=all_covered and defined,
            candidates=choices,
            selected=choice,
            ms5_benefit=all_covered and all(controls),
        ),
        "selection decision",
    )


def verify(folder: Path, report: dict) -> dict:
    check(
        report["schema"] == "wht/cost-comparison-v1"
        and report["campaign_pass"] is False
        and report["utc_accuracy_ns"] is None
        and report["default_changed"] is False,
        "invalid claim",
    )
    raw = (folder / "complete.json").read_bytes()
    check(digest(raw) == report["trial_sha256"], "different recording")
    seals = json.loads(raw)["receipts"]
    check(len(seals) == 12 and len(report["arms"]) == 72, "trial size")
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    costs: dict[tuple[str, str], list[dict]] = defaultdict(list)
    checked = 0
    for i, seal in enumerate(seals):
        path = folder / f"block-{i+1:02}"
        receipt = (path / "receipt.json").read_bytes()
        check(digest(receipt) == seal, "receipt digest")
        data = json.loads(receipt)
        label = "loaded" if i % 2 else "idle"
        # Reverse each even block. Recover the cyclic shift by row.
        row = i // 2
        offset = row // 2 + 3 * (row % 2)
        order = [MODES[(offset + k) % 6] for k in (0, 1, -1, 2, -2, 3)]
        if i % 2:
            order.reverse()
        for j, mode in enumerate(order):
            arm = report["arms"][6 * i + j]
            check(
                (arm["block"], arm["position"], arm["policy"], arm["label"]) == (i + 1, j + 1, mode, label),
                "treatment order",
            )
            metric = _measure(path / mode, data["arms"][j], arm)
            _cost([metric], arm["cost"])
            checked += arm["scores"]["eligible"]
            groups[label, mode].append(arm)
            costs[label, mode].append(metric)
    for (label, mode), group in costs.items():
        _cost(group, report["cells"][label][mode]["cost"])
        history = [s for a in groups[label, mode] for s in a["changes"]]
        widths = [s["width_ns"] for s in history if s["status"] == "simple"]
        cell = report["cells"][label][mode]
        check(cell["changes"] == dict(Counter(s["status"] for s in history)), "transition counts")
        check(
            cell["transition_ns"]
            == dict(median=_rank(widths, 50), p95=_rank(widths), peak=max(widths, default=None)),
            "transition distribution",
        )
    _decide(groups, report["cells"], report["decision"])
    return dict(
        arms=72,
        verified_seconds=checked,
        excluded=1080 - checked,
        endpoint_corners=4 * checked,
        decision=report["decision"],
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("trial", type=Path)
    p.add_argument("report", type=Path)
    args = p.parse_args()
    try:
        result = verify(args.trial, json.loads(args.report.read_bytes()))
        sys.stdout.write(json.dumps(result, sort_keys=True) + "\n")
        return 0 if result["decision"]["sufficient"] else 3
    except AssertionError as exc:
        logging.error("B4 verification mismatch (%s)", exc)
        return 1
    except (KeyError, ValueError, TypeError, IndexError, OSError, ArithmeticError, AttributeError) as exc:
        logging.error("Cannot read private B4 inputs (%s)", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
