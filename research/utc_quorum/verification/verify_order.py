"""Independent B7 audit after canonical source, status and receipt validation.

Rebuild order, timing, power epochs and scores from raw records. Use the
B6 verifier's absolute intercepts. No production or collector imports.
"""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json
import logging
from math import ceil, floor
from pathlib import Path
import sys

from verification.verify_cost import NS, MS, FS, check, digest, _rank, ratio
from verification.verify_placement import (
    Recording,
    _canonical,
    _mid,
    _rate,
    _band,
    _epochs,
    _usable,
)

WORK = ("idle", "loaded", "loaded", "idle", "idle", "loaded")
GAPS = ("burst", "spaced")
LANES = ("single", "intersection")


def order(index: int) -> list[list[int]]:
    result: list[list[int]] = []
    for block in range(6):
        perm = []
        for value in range(16):
            gap, offset = divmod(value, 8)
            token = "B7.1|%d|%d|%d|%d" % (index, block, gap, offset + 1)
            perm.append((sha256(token.encode()).hexdigest(), gap, offset + 1))
        result.extend([a, b] for _, a, b in sorted(perm))
    return result


def _status(p: dict) -> tuple | None:
    if (
        p["line"] != p["online"]
        or p["line"] not in (0, 1)
        or p["flags"] == 255
        or p["saver"] not in (0, 1)
        or p["charging"] == p["discharging"] == 1
        or p["ntstatus"]
        or p["error"]
    ):
        return None
    if (
        p["status_end"] - p["begin"] > 25 * MS
        or p["battery_end"] - p["battery_begin"] > 25 * MS
        or p["battery_end"] - p["begin"] > 500 * MS
    ):
        return None
    return tuple(
        p[k] for k in ("line", "flags", "saver", "present", "charging", "discharging")
    )


def _power(rows: list[dict]) -> dict:
    changes = []
    stale = invalid = epochs = 0
    rates = []
    for j, p in enumerate(rows):
        previous = rows[j - 1] if j else None
        boundary = bool(
            previous
            and (
                previous["slot"] + 1 != p["slot"]
                or p["battery_end"] - previous["battery_end"] > 500 * MS
            )
        )
        stale += int(boundary)
        prior = _status(previous) if previous and not boundary else None
        state = _status(p)
        if state is None:
            invalid += 1
        elif state != prior:
            epochs += 1
            if prior is not None and previous:
                changes.append(
                    dict(
                        from_slot=previous["slot"],
                        to_slot=p["slot"],
                        width_ns=p["battery_end"] - previous["begin"],
                        line_changed=prior[0] != state[0],
                    )
                )
        if p["present"] and p["rate"] is not None and p["rate"] != 2**31:
            rates.append(
                int.from_bytes(p["rate"].to_bytes(4, "little"), "little", signed=True)
            )
    return dict(
        samples=len(rows),
        invalid=invalid,
        epochs=epochs,
        stale=stale,
        changes=len(changes),
        line_changes=sum(c["line_changed"] for c in changes),
        transitions=changes,
        reported_ac=sum(s["line"] == 1 for s in rows),
        reported_battery=sum(s["line"] == 0 for s in rows),
        flags=dict(Counter(str(s["flags"]) for s in rows)),
        percent=dict(Counter(str(s["percent"]) for s in rows)),
        charging=sum(s["charging"] == 1 for s in rows),
        discharging=sum(s["discharging"] == 1 for s in rows),
        disagreements=sum(
            s["line"] in (0, 1) and s["online"] in (0, 1) and s["line"] != s["online"]
            for s in rows
        ),
        rate_samples=len(rates),
        min_rate_mw=min(rates, default=None),
        max_rate_mw=max(rates, default=None),
        peak_line_ns=max(s["status_end"] - s["begin"] for s in rows),
        peak_battery_ns=max(s["battery_end"] - s["battery_begin"] for s in rows),
    )


def supported(power: list[dict], a: int, b: int) -> bool:
    before = max((j for j, s in enumerate(power) if s["battery_end"] <= a), default=-1)
    after = next((j for j, s in enumerate(power) if s["begin"] >= b), len(power))
    if before < 0 or after >= len(power):
        return False
    row = power[before]
    if (
        a - row["battery_end"] > 500 * MS
        or power[after]["begin"] - b > 500 * MS
        or row["line"] != 1
        or not _status(row)
    ):
        return False
    return all(
        _status(p) == _status(q)
        and p["slot"] + 1 == q["slot"]
        and q["battery_end"] - p["battery_end"] <= 500 * MS
        for p, q in zip(power[before:after], power[before + 1 : after + 1], strict=True)
    )


def _values(rec: Recording, i: int, read: list[int], power: list[dict]) -> dict:
    j = i + 4
    a, b = rec.rows[i], rec.rows[j]
    x, y, w = read
    first, last = rec.posts[i] - 1, rec.posts[j]
    if 0 in rec.states[i : j + 1] or rec.states[i] != rec.states[j]:
        return dict(reason="discontinuity")
    if not 950 * MS <= F(x + y, 2) - _mid(a) <= 1050 * MS:
        return dict(reason="horizon")
    if any(not _usable(q) for q in rec.events[first : last + 1]):
        return dict(reason="invalid_query")
    if any(
        ratio(rec.events[k - 1]) != ratio(rec.events[k]) for k in rec.posts[i : j + 1]
    ):
        return dict(reason="guard_disagreement")
    if any(rec.late[first:last]):
        return dict(reason="late_return")
    lower, upper = _band(a, 7)
    if lower - upper > 200:
        return dict(reason="anchor")
    if y - x > 250000:
        return dict(reason="witness_stall")
    if not supported(power, rec.events[first]["begin"], rec.events[last]["available"]):
        return dict(reason="power_boundary")
    change = rec.switches(i, j)[0]
    single = min(a["reads"], key=lambda p: p[1] - p[0])[2] - _mid(a) * _rate(a) + change
    joint = (lower + upper) / 2 + change
    center = w - _rate(b) * F(x + y, 2)
    lo, hi = w - 100 - _rate(b) * y, w + 100 - _rate(b) * x
    errs = {}
    bands = {}
    for key, pred in zip(LANES, (single, joint), strict=True):
        errs[key] = round(FS * (center - pred))
        bands[key] = [floor(FS * (lo - pred)), ceil(FS * (hi - pred))]
    delta = abs(joint - single)
    margins = [abs(e - single) - abs(e - joint) for e in (lo, hi)]
    label = (
        "equal"
        if not delta
        else "win"
        if min(margins) > 0
        else "loss"
        if max(margins) < 0
        else "unresolved"
    )
    maximum = (delta.numerator - 1) // (2 * delta.denominator)
    return dict(
        reason="",
        changed=len(set(map(ratio, rec.rows[i : j + 1]))) > 1,
        error_fs=errs,
        interval_fs=bands,
        resolved=label,
        separation_fs=round(delta * FS),
        total_ns=maximum if maximum >= 0 else None,
        transfer_ns=maximum - 5 if maximum >= 5 else None,
    )


def items(rec: Recording, index: int, start: int, power: list[dict]) -> list[dict]:
    assigned = order(index)
    raw = rec.rows
    rec.rows = []
    for row in raw:
        k, phase = divmod(row["slot"], 5)
        witness = assigned[k][1] if phase == 4 else 8
        rec.rows.append(
            dict(row, reads=[r for j, r in enumerate(row["reads"], 1) if j != witness])
        )
    rec.states = _epochs(rec.rows)
    result = []
    for k, (gap, pos) in enumerate(assigned):
        item: dict = dict(run=index, k=k, position=pos, mode=GAPS[gap])
        result.append(item)
        end = k * 5 + 4
        if end in rec.index:
            reads = raw[rec.index[end]]["reads"]
            gaps = [reads[z + 1][0] - reads[z][1] for z in range(7)]
            check(not gap or min(gaps) >= MS, "spaced read gap")
            item["latency"] = dict(
                widths_ns=[b - a for a, b, _ in reads],
                gaps_ns=gaps,
                span_ns=reads[-1][1] - reads[0][0],
                late_ns=reads[0][0] - start - end * 250 * MS,
                cpu_permille=raw[rec.index[end - 1]]["cpu_permille"]
                if end - 1 in rec.index
                else None,
            )
        if not all(t in rec.index for t in range(end - 4, end + 1)):
            item["reason"] = "missing_slot"
            continue
        item.update(
            _values(
                rec, rec.index[end - 4], raw[rec.index[end]]["reads"][pos - 1], power
            )
        )
    return result


def _pred(rows: list[dict]) -> dict:
    retained = [s for s in rows if s["reason"] == ""]
    result: dict = dict(
        scheduled=len(rows),
        eligible=len(retained),
        excluded=dict(Counter(v["reason"] for v in rows if v["reason"])),
        changed=sum(1 for s in retained if s["changed"]),
        directions=dict(Counter(s["resolved"] for s in retained)),
    )
    for key in LANES:
        errors = [abs(v["error_fs"][key]) for v in retained]
        minimum = []
        maximum = []
        for v in retained:
            low, high = v["interval_fs"][key]
            magnitude = abs(low), abs(high)
            minimum.append(0 if low <= 0 <= high else min(magnitude))
            maximum.append(max(magnitude))
        result[key] = dict(
            median_fs=_rank(errors, 50),
            p95_fs=_rank(errors),
            peak_fs=max(errors, default=None),
            p95_range_fs=[_rank(minimum), _rank(maximum)],
        )
    return result


def _resolution(rows: list[dict]) -> dict:
    valid = [r for r in rows if not r["reason"]]
    sep = [s["separation_fs"] for s in valid]
    radii = [s["total_ns"] for s in valid if s["total_ns"] is not None]
    transfer = [v - 5 for v in radii if v >= 5]
    counts = {
        str(k): sum(r >= k for r in radii) for k in (0, 1, 5, 10, 25, 50, 100, 250)
    }
    return dict(
        count=len(sep),
        median_separation_fs=_rank(sep, 50),
        p95_separation_fs=_rank(sep),
        separable=counts,
        with_transfer=len(transfer),
        median_transfer_ns=_rank(transfer, 50),
        max_transfer_ns=max(transfer, default=None),
    )


def _cpu(data: list[dict]) -> dict:
    cpu = [s["cpu_permille"] for s in data]
    return dict(
        count=len(data),
        min_permille=min(cpu, default=None),
        max_permille=max(cpu, default=None),
        first_p95_ns=_rank([s["widths_ns"][0] for s in data]),
        later_p95_ns=_rank([sorted(s["widths_ns"][1:])[3] for s in data]),
    )


def _delays(rows: list[dict]) -> dict:
    data = [s["latency"] for s in rows if "latency" in s]
    # Input is already ordered by recording and target. Stable sort preserves ties.
    cpu = sorted(
        (x for x in data if x["cpu_permille"] is not None),
        key=lambda x: x["cpu_permille"],
    )
    n = len(cpu) // 4
    gaps = [v for r in data for v in r["gaps_ns"]]
    later = [sorted(s["widths_ns"][1:])[3] for s in data]
    delta = [s["widths_ns"][0] - t for s, t in zip(data, later, strict=True)]
    by_pos = []
    for j in range(8):
        widths = [s["widths_ns"][j] for s in data]
        by_pos.append(dict(median_ns=_rank(widths, 50), p95_ns=_rank(widths)))
    return dict(
        count=len(data),
        cpu_missing=len(data) - len(cpu),
        cpu_low=_cpu(cpu[:n]),
        cpu_high=_cpu(cpu[-n:] if n else []),
        positions=by_pos,
        later_median_ns=_rank(later, 50),
        first_wider=sum(v > 0 for v in delta),
        paired_excess_median_ns=_rank(delta, 50),
        gap_median_ns=_rank(gaps, 50),
        gap_p95_ns=_rank(gaps),
        min_gap_ns=min(gaps, default=None),
        max_gap_ns=max(gaps, default=None),
        span_p95_ns=_rank([s["span_ns"] for s in data]),
        late_p95_ns=_rank([s["late_ns"] for s in data]),
    )


def _group(runs: list[dict]) -> dict:
    summary: dict = dict(
        minimum_eligible=min(r["predictions"]["eligible"] for r in runs)
    )
    for name in GAPS:
        blocks = [[x for x in r["items"] if x["mode"] == name] for r in runs]
        pooled = [x for block in blocks for x in block]
        stats = [_pred(t) for t in blocks]
        summary[name] = dict(
            predictions=_pred(pooled),
            latency=_delays(pooled),
            resolution=_resolution(pooled),
            by_position=[
                _pred([s for s in pooled if s["position"] == i]) for i in range(1, 9)
            ],
            lower_runs=sum(
                bool(t["eligible"])
                and t["single"]["p95_fs"] > t["intersection"]["p95_fs"]
                for t in stats
            ),
            run_medians=[_delays(b)["later_median_ns"] for b in blocks],
        )
    return summary


def decision(groups: dict) -> dict:
    by = {}
    for label in ("idle", "loaded"):
        g = groups[label]
        adequate = g["minimum_eligible"] >= 90
        placement = {}
        for name in GAPS:
            m = g[name]
            adequate = (
                adequate
                and m["latency"]["count"] == 144
                and all(t["eligible"] > 13 for t in m["by_position"])
            )
            a, b = (m["predictions"][key] for key in LANES)
            placement[name] = (
                bool(a["p95_fs"])
                and F(b["p95_fs"], a["p95_fs"]) <= F(19, 20)
                and a["median_fs"] >= b["median_fs"]
                and m["lower_runs"] > 1
            )
        x, y = g["burst"], g["spaced"]
        lat = x["latency"]
        cold = (
            bool(lat["count"])
            and F(lat["first_wider"], lat["count"]) >= F(3, 4)
            and lat["paired_excess_median_ns"] > 0
        )
        base = lat["later_median_ns"]
        gap = y["latency"]["later_median_ns"]
        rise = (
            bool(base)
            and bool(gap)
            and F(gap, base) >= F(3, 2)
            and all(
                a is not None and b is not None and b > a
                for a, b in zip(x["run_medians"], y["run_medians"], strict=True)
            )
        )
        by[label] = dict(
            coverage=adequate, first=cold, spacing=rise, placement=placement
        )
    complete = all(v["coverage"] for v in by.values())
    return dict(
        by_workload=by,
        sufficient=complete,
        first_penalty=complete and all(v["first"] for v in by.values()),
        spacing_penalty=complete and all(v["spacing"] for v in by.values()),
        placement_follow_up=complete
        and all(all(v["placement"].values()) for v in by.values()),
    )


def _read(path: Path, limit: int) -> bytes:
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("oversized evidence")
    return raw


def audit_run(path: Path, index: int, receipt: dict, power: list[dict]) -> dict:
    raw = Recording(path, receipt)
    start = json.loads((path / "local" / "complete.json").read_bytes())["start_ns"]
    rows = items(raw, index, start, power)
    worker = receipt["worker"]
    return dict(
        index=index,
        label=WORK[index - 1],
        items=rows,
        predictions=_pred(rows),
        native_groups=len(raw.rows),
        epochs=max(raw.states),
        queries=len(raw.events),
        waits=raw.waits,
        worker_cpu_ns=worker["cpu_ns"] if worker else None,
        worker_elapsed_ns=worker["end_ns"] - worker["start_ns"] if worker else None,
        cycles=receipt["stop"][2] - receipt["start"][2],
        cpu_ns=receipt["stop"][1] - receipt["start"][1],
    )


def verify(folder: Path, report: dict) -> dict:
    plan = _read(folder / "trial.json", 64000)
    meta = json.loads(plan)
    seal = _read(folder / "complete.json", 64000)
    done = json.loads(seal)
    pkg = Path(__file__).resolve().parents[1]
    protocol = digest((pkg / "docs" / "EXPERIMENT-B7.md").read_bytes())
    check(
        meta["schema"] == done["schema"] == "wht/order-trial-v1"
        and meta["plan_sha256"] == protocol
        and done["trial_sha256"] == digest(plan)
        and meta["seconds"] == 120
        and meta["reads"] == 8
        and meta["warm_s"] == 5
        and meta["period_ms"] == 250
        and len(done["receipts"]) == len(meta["runs"]) == 6,
        "design",
    )
    status = folder / "power"
    pdata = _read(status / "status.jsonl", 4000000)
    pseal = _read(status / "complete.json", 4096)
    pplan = _read(status / "plan.json", 4096)
    power_done = json.loads(pseal)
    power = [json.loads(line) for line in pdata.splitlines()]
    check(
        done["power_sha256"] == digest(pseal)
        and json.loads(pplan)["trial_sha256"] == digest(plan)
        and power_done["reason"] == "stop"
        and power_done["status_sha256"] == digest(pdata)
        and power_done["plan_sha256"] == digest(pplan)
        and len(power) == power_done["count"],
        "power evidence",
    )
    runs = []
    previous = power[0]["battery_end"]
    for i, label in enumerate(WORK, 1):
        path = folder / f"run-{i:02}"
        raw = _read(path / "receipt.json", 64000)
        r = json.loads(raw)
        check(
            digest(raw) == done["receipts"][i - 1]
            and r["index"] == i
            and r["label"] == label
            and r["mode"] == "adaptive",
            "receipt",
        )
        check(
            _canonical(meta["runs"][i - 1])
            == _canonical(
                dict(label=label, index=i, mode="adaptive", targets=order(i))
            ),
            "assignment",
        )
        begin, end = r["begin_ns"], r["saved"][3]
        w = r["worker"]
        check(
            (w is None) == (label == "idle") and r["start"][0] - begin >= 5 * NS,
            "workload",
        )
        if w:
            check(
                w["start_ns"] <= begin < end <= w["end_ns"]
                and w["reason"] == "finished"
                and w["cpu_ns"] > 0
                and w["batches"] > 0
                and w["end_ns"] - w["start_ns"] <= 135 * NS,
                "worker overlap",
            )
            begin, end = w["start_ns"], w["end_ns"]
        check(previous < begin < end <= power[-1]["begin"], "monitor coverage")
        previous = end
        run = audit_run(path, i, r, power)
        check(_canonical(report["runs"][i - 1]) == _canonical(run), f"recording {i}")
        runs.append(run)
    groups = {
        label: _group([r for r in runs if r["label"] == label])
        for label in ("idle", "loaded")
    }
    names = (
        "order_report.py",
        "order_evidence.py",
        "read_order.py",
        "placement.py",
        "placement_evidence.py",
        "budget_evidence.py",
        "native.py",
        "cost_evidence.py",
        "transition_evidence.py",
        "transitions.py",
    )
    sources = {k: digest((pkg / "clock_observer" / k).read_bytes()) for k in names}
    verdict = decision(groups)
    result = _resolution([x for r in runs for x in r["items"]])
    expected = dict(
        schema="wht/order-report-v1",
        trial_sha256=digest(seal),
        plan_sha256=protocol,
        power_sha256=digest(pseal),
        analysis_sha256=sources,
        default_changed=False,
        campaign_pass=False,
        utc_accuracy_ns=None,
        external_reference="unavailable",
        runs=runs,
        groups=groups,
        power=_power(power),
        decision=verdict,
        resolution=result,
    )
    check(
        _canonical(expected) == _canonical(report),
        "statistics, power, decision or claims",
    )
    return dict(
        trial_sha256=digest(seal),
        decision=verdict,
        assigned=576,
        eligible=result["count"],
        signed_errors=2 * result["count"],
        power_samples=len(power),
        waits=sum(r["waits"] for r in runs),
        rate_calls=sum(r["queries"] for r in runs),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("report", type=Path)
    a = parser.parse_args()
    try:
        raw = _read(a.report, 4000000)
        report = json.loads(raw)
        if _canonical(report) != raw:
            raise ValueError("noncanonical report")
        answer = verify(a.trial, report)
        sys.stdout.write(json.dumps(answer, sort_keys=True) + "\n")
        return 0 if answer["decision"]["sufficient"] else 3
    except AssertionError as exc:
        logging.error("B7 audit disagreement (%s).", exc)
        return 1
    except (
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
    ) as exc:
        logging.error("Invalid B7 input (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
