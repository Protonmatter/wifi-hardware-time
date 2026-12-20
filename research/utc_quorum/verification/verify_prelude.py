"""Independent B8 reconstruction, after the primary verified-evidence reader.

The order and placement verifiers provide raw standard-library readers,
absolute-time intercepts and a second implementation of status coverage.
No native module or production estimator is imported here.
"""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
from itertools import groupby, product
from math import ceil, floor
import json
import logging
from pathlib import Path
import sys

from verification.verify_cost import FS, MS, NS, check, digest, _rank, ratio
from verification.verify_placement import (
    Recording,
    _canonical,
    _epochs,
    _band,
    _best,
    _mid,
    _rate,
    _usable,
)
from verification.verify_order import WORK, _power, _status, supported, _read

ARMS = ("none", "one", "two", "qpc", "one1", "qpc1", "one5", "qpc5")
PATHS = ("python", "native")
PAIRS = (
    "one_vs_none",
    "one_vs_qpc",
    "two_vs_one",
    "one1_vs_qpc1",
    "one5_vs_qpc5",
    "one1_vs_one",
    "one5_vs_one",
)


def order(run: int) -> list[list[str]]:
    result: list[list[str]] = []
    for block in range(6):
        keyed = []
        for path, variant in product(PATHS, ARMS):
            token = "B8.1|%d|%d|%s|%s" % (run, block, path, variant)
            keyed.append((digest(token.encode()), [path, variant]))
        result.extend(v for _, v in sorted(keyed))
    return result


def _clock_states(rows: list[dict]) -> list[int]:
    # The earlier strict epoch checker requires AC. Treat each constant
    # raw source separately, including legitimate battery-only segments.
    states: list[int] = []
    offset = 0
    for source, group in groupby(rows, key=lambda x: x["power"]):
        local = _epochs(
            [dict(r, power="ac" if source == "battery" else source) for r in group]
        )
        states.extend(k + offset if k else 0 for k in local)
        offset += max(local)
    return states


def passive(rows: list[dict], p: list[dict], origin: int, seal: str) -> dict:
    check(
        len(rows) == len(p) and all(a["slot"] == b["slot"] for a, b in zip(rows, p)),
        "status pairing",
    )
    status = _power(p)
    clocks = _clock_states(rows)
    valid = [
        _status(q) is not None and epoch != 0 and int(r["power"] == "ac") == q["line"]
        for q, epoch, r in zip(p, clocks, rows)
    ]
    joined = [
        valid[j]
        and valid[j + 1]
        and clocks[j] == clocks[j + 1]
        and _status(a) == _status(b)
        and b["slot"] == a["slot"] + 1
        and b["battery_end"] - a["battery_end"] <= NS // 2
        for j, (a, b) in enumerate(zip(p, p[1:]))
    ]

    def metrics(a: int, b: int) -> dict:
        data: dict[str, list[int]] = {
            k: []
            for k in (
                "first_ns",
                "best_ns",
                "post_delay_ns",
                "late_ns",
                "cpu_permille",
                "abs_rate_change_ppb",
                "abs_residual_fs",
            )
        }
        for j in range(a, b):
            r = rows[j]
            x, y, _ = r["reads"][0]
            data["first_ns"].append(y - x)
            data["best_ns"].append(min(v - u for u, v, _ in r["reads"]))
            data["post_delay_ns"].append(r["available"] - _best(r)[0])
            data["late_ns"].append(x - origin - 250 * MS * r["slot"])
            if r["cpu_permille"] is not None:
                data["cpu_permille"].append(r["cpu_permille"])
            if j > a and joined[j - 1]:
                last = rows[j - 1]
                rate = _rate(last)
                data["abs_rate_change_ppb"].append(round(abs(rate - _rate(r)) * NS))
                e = (_best(r)[2] - rate * _mid(r)) - (
                    _best(last)[2] - rate * _mid(last)
                )
                data["abs_residual_fs"].append(round(abs(e) * FS))
        return dict(
            groups=b - a,
            steps=len(data["abs_residual_fs"]),
            metrics={
                k: dict(
                    count=len(v),
                    median=_rank(v, 50),
                    p95=_rank(v),
                    peak=max(v, default=None),
                )
                for k, v in data.items()
            },
        )

    indices = {s["slot"]: i for i, s in enumerate(p)}
    pos = [indices[c["to_slot"]] for c in status["transitions"]]
    events = []
    for i in pos:
        item = dict(slot=p[i]["slot"], reason="")
        if i < 4 or i + 4 > len(p):
            item["reason"] = "truncated"
        elif any(0 < abs(i - j) < 8 for j in pos):
            item["reason"] = "overlap"
        elif not all(joined[i - 4 : i - 1] + joined[i : i + 3]):
            item["reason"] = "boundary"
        else:
            item.update(before=metrics(i - 4, i), after=metrics(i, i + 4))
        events.append(item)
    return dict(
        schema="wht/power-events-v1",
        watch_sha256=seal,
        status=status,
        clock_epochs=max(clocks),
        all=metrics(0, len(rows)),
        events=events,
        paired=sum(not v["reason"] for v in events),
        declined=dict(Counter(v["reason"] for v in events if v["reason"])),
    )


def _predict(
    rec: Recording, i: int, target: list[int], p: list[dict]
) -> tuple[dict, F | None]:
    a, b = rec.rows[i], rec.rows[i + 4]
    x, y, w = target
    left, right = rec.posts[i] - 1, rec.posts[i + 4]
    if 0 in rec.states[i : i + 5] or rec.states[i] != rec.states[i + 4]:
        return dict(reason="discontinuity"), None
    if not 950 * MS <= F(x + y, 2) - _mid(a) <= 1050 * MS:
        return dict(reason="horizon"), None
    if not all(map(_usable, rec.events[left : right + 1])):
        return dict(reason="invalid_query"), None
    if any(
        ratio(rec.events[j - 1]) != ratio(rec.events[j]) for j in rec.posts[i : i + 5]
    ):
        return dict(reason="guard_disagreement"), None
    if any(rec.late[left:right]):
        return dict(reason="late_return"), None
    if y - x > 250000:
        return dict(reason="witness_stall"), None
    lo, hi = _band(a, 7)
    if lo - hi > 200:
        return dict(reason="anchor"), None
    if not supported(p, rec.events[left]["begin"], rec.events[right]["available"]):
        return dict(reason="power_boundary"), None
    intercept = _best(a)[2] - _rate(a) * _mid(a)
    shifted = intercept + rec.switches(i, i + 4)[0]
    lower = w - 100 - _rate(b) * y - shifted
    upper = w + 100 - _rate(b) * x - shifted
    return dict(
        reason="",
        error_fs=round((lower + upper) * FS / 2),
        low_fs=floor(lower * FS),
        high_fs=ceil(upper * FS),
        changed=len(set(map(ratio, rec.rows[i : i + 5]))) > 1,
    ), abs(intercept - (lo + hi) / 2)


def _batch(
    row: dict,
    batch: dict,
    guard: int,
    start: int,
    prior: dict | None,
    assignment: list[str],
) -> dict:
    path, key = assignment
    pre = batch["preliminary"]
    check(
        [batch["path"], batch["variant"]] == [path, key]
        and batch["slot"] == row["slot"],
        "treatment",
    )
    check(
        len(pre) == (0 if key == "none" else 2 if key == "two" else 1),
        "preliminary count",
    )
    reads = row["reads"][:7]
    points = [guard, batch["begin"]]
    for x, y, w in pre:
        points.extend([x, w, y] if key.startswith("qpc") else [x, y])
    for x, y, _ in reads:
        points.extend((x, y))
    points.extend([batch["end"], row["reads"][7][0]])
    check(points == sorted(points), "burst chronology")
    first = reads[0][0]
    return dict(
        first_ns=reads[0][1] - first,
        best_ns=min(y - x for x, y, _ in reads),
        span_ns=reads[-1][1] - first,
        dispatch_ns=batch["end"] - batch["begin"],
        late_ns=first - start - row["slot"] * 250 * MS,
        gap_ns=first - pre[-1][1] if pre else None,
        cpu_permille=prior["cpu_permille"] if prior else None,
    )


def metrics(data: list[dict]) -> dict:
    valid = [d for d in data if not d["reason"]]
    timed = [s["timing"] for s in data if "timing" in s]
    result: dict = dict(
        assigned=len(data),
        observed=len(timed),
        eligible=len(valid),
        transitions=sum(v["changed"] for v in valid),
        exclusions=dict(Counter(d["reason"] for d in data if d["reason"])),
    )
    for k in (
        "first_ns",
        "best_ns",
        "span_ns",
        "dispatch_ns",
        "gap_ns",
        "late_ns",
        "cpu_permille",
    ):
        vals = [v[k] for v in timed if v[k] is not None]
        result[k] = dict(median=_rank(vals, 50), p95=_rank(vals), count=len(vals))
    errors = [abs(v["error_fs"]) for v in valid]
    mins = []
    maxs = []
    for v in valid:
        x, y = v["low_fs"], v["high_fs"]
        mins.append(0 if x <= 0 <= y else min(abs(x), abs(y)))
        maxs.append(max(abs(x), abs(y)))
    result["error_fs"] = dict(
        median=_rank(errors, 50),
        p95=_rank(errors),
        peak=max(errors, default=None),
        p95_range=[_rank(mins), _rank(maxs)],
    )
    return result


def audit_run(
    path: Path, index: int, receipt: dict, power: list[dict]
) -> tuple[dict, list[F]]:
    stream = Recording(path, receipt)
    origin = json.loads((path / "local" / "complete.json").read_bytes())["start_ns"]
    raw = stream.rows
    stream.rows = [
        dict(r, reads=r["reads"][1:] if r["slot"] % 5 == 4 else r["reads"][:7])
        for r in raw
    ]
    stream.states = _epochs(stream.rows)
    meta = json.loads((path / "timing.json").read_bytes())["bursts"]
    batches = {v["slot"]: v for v in meta}
    check(
        list(batches) == [s["slot"] for s in raw if s["slot"] % 5 == 4]
        and len(batches) == len(meta),
        "batch slots",
    )
    items = []
    gaps = []
    positions = stream.index
    for k, assignment in enumerate(order(index)):
        path_name, arm = assignment
        item: dict = dict(k=k, run=index, path=path_name, variant=arm)
        items.append(item)
        end = 5 * k + 4
        if end in positions:
            j = positions[end]
            prior = raw[positions[end - 1]] if end - 1 in positions else None
            item["timing"] = _batch(
                raw[j],
                batches[end],
                stream.events[stream.posts[j] - 1]["available"],
                origin,
                prior,
                assignment,
            )
        if any(v not in positions for v in range(end - 4, end + 1)):
            item["reason"] = "missing_slot"
            continue
        out, sep = _predict(
            stream, positions[end - 4], raw[positions[end]]["reads"][0], power
        )
        item.update(out)
        if sep is not None:
            gaps.append(sep)
    w = receipt["worker"]
    return dict(
        index=index,
        label=WORK[index - 1],
        items=items,
        metrics=metrics(items),
        queries=len(stream.events),
        waits=stream.waits,
        groups=len(raw),
        epochs=max(stream.states),
        cpu_ns=receipt["stop"][1] - receipt["start"][1],
        cycles=receipt["stop"][2] - receipt["start"][2],
        worker_cpu_ns=w["cpu_ns"] if w else None,
        worker_elapsed_ns=w["end_ns"] - w["start_ns"] if w else None,
    ), gaps


def _contrast(data: list[dict], a: tuple[str, str], b: tuple[str, str]) -> dict:
    differences: dict[str, list[int]] = {
        k: [] for k in ("first_ns", "best_ns", "dispatch_ns")
    }
    for _, rows in groupby(data, key=lambda v: (v["run"], v["k"] // 16)):
        group = {(v["path"], v["variant"]): v["timing"] for v in rows if "timing" in v}
        if a in group and b in group:
            for k in differences:
                differences[k].append(group[b][k] - group[a][k])
    result: dict = dict(pairs=len(differences["first_ns"]))
    for key, diff in differences.items():
        result[key] = dict(
            wins=sum(x > 0 for x in diff),
            ties=diff.count(0),
            median_reduction=_rank(diff, 50),
        )
    return result


def _group(runs: list[dict]) -> dict:
    data = [v for r in runs for v in r["items"]]
    paths = {}
    for path in PATHS:
        cells = {
            v: metrics([z for z in data if z["path"] == path and z["variant"] == v])
            for v in ARMS
        }
        contrasts = {}
        for name in PAIRS:
            test, control = name.split("_vs_")
            contrasts[name] = _contrast(data, (path, test), (path, control))
        paths[path] = dict(cells=cells, contrasts=contrasts)
    return dict(
        paths=paths,
        minimum_eligible=min(r["metrics"]["eligible"] for r in runs),
        native_vs_python=_contrast(data, ("native", "none"), ("python", "none")),
    )


def _decision(groups: dict) -> dict:
    details = {}
    for label, g in groups.items():
        comparisons = {}
        for name, v in g["paths"].items():
            c = v["cells"]
            valid = (
                g["minimum_eligible"] >= 90
                and min(s["eligible"] for s in c.values()) >= 14
                and all(z["observed"] == 18 for z in c.values())
            )
            a, b, q = (c[k]["first_ns"]["median"] for k in ("none", "one", "qpc"))
            first = (
                bool(a)
                and b is not None
                and 4 * b <= 3 * a
                and v["contrasts"]["one_vs_none"]["first_ns"]["wins"] >= 13
            )
            unique = (
                bool(q)
                and b is not None
                and 10 * b <= 9 * q
                and v["contrasts"]["one_vs_qpc"]["first_ns"]["wins"] >= 12
            )
            x, y = c["none"], c["one"]
            best = valid and x["best_ns"]["median"] >= y["best_ns"]["median"]
            cost = (
                valid
                and y["dispatch_ns"]["median"] <= F(11, 10) * x["dispatch_ns"]["median"]
            )
            predictive = valid and x["error_fs"]["p95"] > y["error_fs"]["p95"]
            comparisons[name] = dict(
                coverage=valid,
                first=first,
                wall_specific=unique,
                best=best,
                cost=cost,
                predictive=predictive,
            )
        details[label] = comparisons
    entries = [v for d in details.values() for v in d.values()]
    ok = all(z["coverage"] for z in entries)
    return dict(
        by_workload=details,
        sufficient=ok,
        first_conditioned=ok and all(z["first"] for z in entries),
        wall_specific=ok and all(z["wall_specific"] for z in entries),
        candidate=ok
        and all(
            z["first"] and z["best"] and z["cost"] and z["predictive"] for z in entries
        ),
    )


def _monitor(folder: Path, trial: bytes) -> tuple[list[dict], dict, int, int]:
    header = _read(folder / "plan.json", 64000)
    plan = json.loads(header)
    seal = _read(folder / "complete.json", 64000)
    done = json.loads(seal)
    status = _read(folder / "status.jsonl", 6000000)
    native = _read(folder / "local" / "complete.json", 64000)
    raw = _read(folder / "local" / "observations.jsonl", 12000000)
    ack = _read(folder / "ack.json", 4096)
    check(
        digest(header) == done["plan_sha256"] == json.loads(trial)["watch_sha256"]
        and plan["seconds"] == 1200
        and plan["witness"] is True
        and digest(native) == done["clock_sha256"]
        and digest(raw) == json.loads(native)["observations_sha256"]
        and digest(status) == done["status_sha256"]
        and digest(trial) == done["link"]["trial_sha256"]
        and done["link"]["watch_sha256"] == digest(header)
        and ack == _canonical(done["link"]),
        "monitor binding",
    )
    samples = [json.loads(s) for s in status.splitlines()]
    clock = [json.loads(s)["observation"] for s in raw.splitlines()]
    result = passive(clock, samples, json.loads(native)["start_ns"], digest(seal))
    return samples, result, done["link"]["end"], plan["qpc_hz"]


def verify(folder: Path, monitor: Path, report: dict) -> dict:
    pkg = Path(__file__).resolve().parents[1]
    protocol = digest((pkg / "docs" / "EXPERIMENT-B8.md").read_bytes())
    header = _read(folder / "trial.json", 64000)
    plan = json.loads(header)
    seal = _read(folder / "complete.json", 64000)
    done = json.loads(seal)
    check(
        plan["schema"] == done["schema"] == "wht/prelude-trial-v1"
        and plan["plan_sha256"] == protocol
        and done["trial_sha256"] == digest(header)
        and done["ack_sha256"] == digest(_read(monitor / "ack.json", 4096))
        and len(plan["runs"]) == len(done["receipts"]) == 6
        and plan["seconds"] == 120
        and plan["warm_s"] == 5
        and plan["reads"] == 8
        and plan["period_ms"] == 250,
        "design",
    )
    src = (pkg / "verification" / "burst.c").read_bytes().replace(b"\r\n", b"\n")
    check(
        digest(src) == plan["build"]["source_sha256"]
        and digest(_read(folder / "native" / "burst.dll", 2_000_000))
        == plan["build"]["binary_sha256"],
        "native binding",
    )
    power, power_data, prior, hz = _monitor(monitor, header)
    runs = []
    gaps: list[F] = []
    for i, label in enumerate(WORK, 1):
        path = folder / f"run-{i:02}"
        raw = _read(path / "receipt.json", 64000)
        r = json.loads(raw)
        design = dict(index=i, mode="adaptive", label=label, targets=order(i))
        check(
            _canonical(design) == _canonical(plan["runs"][i - 1])
            and digest(raw) == done["receipts"][i - 1]
            and r["label"] == label
            and r["index"] == i
            and r["mode"] == "adaptive",
            "schedule or receipt",
        )
        check(
            json.loads((path / "local" / "plan.json").read_bytes())["qpc_hz"] == hz,
            "different frequencies",
        )
        a, b = r["begin_ns"], r["saved"][3]
        w = r["worker"]
        check(
            (w is None) == (label == "idle") and r["start"][0] - a >= 5 * NS,
            "preconditioning",
        )
        if w:
            check(
                w["start_ns"] <= a < b <= w["end_ns"]
                and w["cpu_ns"] > 0
                and w["batches"] > 0
                and w["reason"] == "finished"
                and w["end_ns"] - w["start_ns"] <= 135 * NS,
                "invalid worker",
            )
            a, b = w["start_ns"], w["end_ns"]
        check(prior < a < b <= power[-1]["begin"], "producer lifetime")
        prior = b
        run, sep = audit_run(path, i, r, power)
        check(
            _canonical(report["runs"][i - 1]) == _canonical(run), f"run {i} disagrees"
        )
        runs.append(run)
        gaps.extend(sep)
    groups = {
        k: _group([r for r in runs if r["label"] == k]) for k in ("idle", "loaded")
    }
    decision = _decision(groups)
    names = (
        "prelude_evidence.py",
        "prelude.py",
        "prelude_report.py",
        "power_events.py",
        "timing_budget.py",
        "budget_evidence.py",
        "native.py",
        "cost_evidence.py",
        "placement.py",
        "placement_evidence.py",
        "transition_evidence.py",
        "transitions.py",
    )
    hashes = {k: digest((pkg / "clock_observer" / k).read_bytes()) for k in names}
    caps = dict(windows=50000, station=300000, network=400000, reference=100000)
    system = dict(
        schema="wht/delivery-review-v1",
        kind="unavailable",
        route="station_application",
        allocations_ns=caps,
        objective_ns=1000000,
        minimum_margin_ns=150000,
        missing=list(caps),
        terms={},
        within_allocations=None,
        bound_ns=None,
        headroom_ns=None,
        campaign_pass=False,
        utc_accuracy_ns=None,
    )
    radii = [ceil(x / 2) - 1 for x in gaps]
    values = [round(x * FS) for x in gaps]
    fine = dict(
        count=len(gaps),
        median_separation_fs=_rank(values, 50),
        p95_separation_fs=_rank(values),
        separable={
            str(h): sum(u >= h for u in radii) for h in (0, 1, 5, 10, 25, 50, 100, 250)
        },
        scenario_ns=dict(calibration=2, transfer=6, reserve=2, total=10),
    )
    expected = dict(
        schema="wht/prelude-report-v1",
        analysis_sha256=hashes,
        trial_sha256=digest(seal),
        watch_sha256=power_data["watch_sha256"],
        plan_sha256=protocol,
        power=power_data,
        system_budget=system,
        runs=runs,
        groups=groups,
        decision=decision,
        fine_budget=fine,
        campaign_pass=False,
        default_changed=False,
        utc_accuracy_ns=None,
        external_reference="unavailable",
    )
    check(
        _canonical(power_data) == _canonical(report["power"]),
        "passive timing contrasts",
    )
    check(
        _canonical(expected) == _canonical(report), "pooled results, claims or decision"
    )
    return dict(
        decision=decision,
        trial_sha256=digest(seal),
        assigned=576,
        eligible=len(gaps),
        passive_samples=len(power),
        passive_steps=power_data["all"]["steps"],
        waits=sum(r["waits"] for r in runs),
        rate_calls=sum(r["queries"] for r in runs),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--watch", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    a = parser.parse_args()
    try:
        raw = _read(a.report, 4_000_000)
        report = json.loads(raw)
        if _canonical(report) != raw:
            raise ValueError("noncanonical report")
        checked = verify(a.trial, a.watch, report)
        sys.stdout.write(json.dumps(checked, sort_keys=True) + "\n")
        return 0 if checked["decision"]["sufficient"] else 3
    except AssertionError as exc:
        logging.error("Independent B8 disagreement (%s).", exc)
        return 1
    except (
        OSError,
        TypeError,
        ValueError,
        IndexError,
        KeyError,
        ArithmeticError,
        AttributeError,
        RecursionError,
    ) as exc:
        logging.error("Invalid B8 input (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
