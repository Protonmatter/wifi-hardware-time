"""Validate B12 trial receipts, arithmetic, scheduling, truth and consumer timing."""

from __future__ import annotations

import argparse
from collections import Counter
from fractions import Fraction as F
from itertools import combinations
import logging
import math
from pathlib import Path
import sys

from clock_observer import power, application as app
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_evidence import time_ns
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.native import _integer, _object, _require
from clock_observer.placement_evidence import _bytes
from clock_observer.provider_report import worker
from verification import (
    application_fixture as sim,
    application_trial as trial,
    power_watch,
)


class Disagreement(ValueError):
    """A result is inconsistent with the independent fixture calculation."""


def confirm(value: bool) -> None:
    if not value:
        raise Disagreement("independent arithmetic")


def fixture_oracle(cut: int, age: int) -> tuple[int, int, int, bool]:
    """Enumerate every 3-of-4 intersection, independently of the clock or its fit."""
    bands = []
    for i in range(4):
        q4 = cut - i * 50_200_000
        q1 = q4 - 200000
        mid = q4 - 100000
        stamp = 1_800_000_000 * 10**9 + mid + round(F(mid, 50000))
        bands.append(
            (
                stamp - q4 - 21000 - math.ceil(F(cut - q4, 10000)),
                stamp - q1 + 21000 + math.ceil(F(cut - q1, 10000)),
            )
        )
    pieces = []
    for group in combinations(bands, 3):
        lo = max(r[0] for r in group)
        hi = min(r[1] for r in group)
        if lo <= hi:
            pieces.append((lo, hi))
    left = min(v[0] for v in pieces)
    right = max(v[1] for v in pieces)
    base = 1_800_000_000 * 10**9 + round(F(cut, 50000))
    offset = base + round(F(age, 50000))
    extra = math.ceil(F(age, 10000))
    radius = max(offset - left, right - offset) + extra
    guard = max(base - left, right - base) + extra + math.ceil(F(age, 50000))
    return cut + age + offset, radius, guard, guard <= 400000


def load_stream(p: Path, digest: str, n: int) -> list[dict]:
    data = _bytes(p, n * trial.MAX_LINE)
    lines = data.splitlines(keepends=True)
    _require(
        sha(data) == digest
        and len(lines) == n
        and all(len(line) <= trial.MAX_LINE for line in lines),
        "stream integrity",
    )
    return [_object(line) for line in lines]


def check_call(
    d: dict, u: dict, s: app.Snapshot, expected: str, next_visible: int | None
) -> dict:
    _require(
        set(d)
        == {
            "first",
            "event",
            "windows",
            "begin",
            "returned",
            "validated",
            "state",
            "check",
            "generation",
            "utc",
            "radius",
            "guard",
        }
        and d["first"] == expected,
        "call fields or randomized order",
    )
    event = d["event"]
    begin, returned, finish = d["begin"], d["returned"], d["validated"]
    a, w, b = d["windows"]
    _require(
        all(time_ns(v) for v in (event, begin, returned, finish, a, w, b))
        and w > 0
        and event <= begin <= returned <= finish
        and (event <= a <= b <= begin if expected == "windows" else finish <= a <= b),
        "caller timing",
    )
    valid = u["visible"] <= event
    issued = d["utc"] is not None
    if d["generation"] is not None:
        _require(
            _integer(d["generation"]) and d["generation"] == s.generation and valid,
            "wrong publication",
        )
    expected_value, radius, guard, fits = fixture_oracle(s.anchor, event - s.anchor)
    if issued:
        _require(
            valid
            and d["generation"] == s.generation
            and d["state"] == "tracking"
            and all(_integer(d[k]) for k in ("utc", "radius", "guard")),
            "unavailable generation",
        )
        model = app.project(s, event)
        confirm(
            fits
            and d["utc"] == model.utc == expected_value
            and d["radius"] == model.radius == radius
            and d["guard"] == model.guard == guard
            and abs(model.utc - sim.truth(event)) <= radius
        )
        _require(
            d["check"] in ("ok", "expired", "busy", "replaced"), "release disposition"
        )
        if d["check"] == "ok":
            confirm(
                finish < s.expiry and (next_visible is None or finish < next_visible)
            )
        if d["check"] == "expired":
            _require(finish >= s.expiry, "early expiry")
        if d["check"] == "replaced":
            _require(
                next_visible is not None and finish >= next_visible, "false replacement"
            )
    else:
        _require(
            d["radius"] is None and d["guard"] is None and d["check"] == d["state"],
            "null lookup",
        )
        if d["state"] == "stale":
            confirm(d["generation"] == s.generation and valid and not fits)
        else:
            _require(
                d["generation"] is None
                and (
                    d["state"] == "busy" or (d["state"] == "unpublished" and not valid)
                ),
                "unexplained abstention",
            )
    return dict(
        order=expected,
        state=d["check"],
        event=event,
        stop=max(finish, b),
        begin=begin,
        call=returned - begin,
        total=finish - begin,
        age=finish - event,
        wall_cost=b - a,
        support_age=event - s.latest_support,
        oldest_age=event - s.first_endpoint,
        publication_age=event - u["visible"] if valid else None,
        radius=d["radius"],
        guard=d["guard"],
    )


def validate_period(
    path: Path, item: dict, r: dict, samples: list[power.Reading], labels: list[int]
) -> list[dict]:
    _require(
        set(r) == set(item) | {"start", "end", "updates", "calls", "worker"}
        and encode({k: r[k] for k in item}) == encode(item)
        and time_ns(r["start"])
        and time_ns(r["end"])
        and trial.CYCLES * trial.STEP <= r["end"] - r["start"] <= trial.LIMIT * app.NS,
        "period shape",
    )
    engine = trial.warm(item, r["start"])
    frames = load_stream(path / "updates.jsonl", r["updates"], trial.CYCLES)
    events = load_stream(
        path / "calls.jsonl", r["calls"], trial.CYCLES * len(trial.PHASES)
    )
    results = []
    last: int = r["start"]
    for j, u in enumerate(frames):
        cut = r["start"] + j * trial.STEP
        _require(
            set(u)
            == {
                "index",
                "generation",
                "start",
                "published",
                "visible",
                "after",
                "expiry",
                "status",
            }
            and all(time_ns(u[k]) for k in ("start", "published", "visible", "after"))
            and _integer(u["index"])
            and u["index"] == j
            and cut
            <= u["start"]
            <= u["published"]
            <= u["visible"]
            <= u["after"]
            < cut + trial.STEP,
            "refresh timeline",
        )
        index = sim.WARM + j
        s = engine.advance(engine.domain, index, cut, sim.packets(index, cut))
        _require(
            _integer(u["generation"])
            and u["generation"] == s.generation
            and _integer(u["expiry"])
            and u["expiry"] == s.expiry
            and u["status"] == s.state == "tracking",
            "refresh mismatch",
        )
        confirm(
            s.rate == F(1, 50000)
            and fixture_oracle(cut, s.expiry - cut - 1)[3]
            and not fixture_oracle(cut, s.expiry - cut)[3]
        )
        later = frames[j + 1]["visible"] if j + 1 < len(frames) else None
        for i, phase in enumerate(trial.PHASES):
            record = events[j * len(trial.PHASES) + i]
            _require(
                set(record) == {"cycle", "phase", "observation"}
                and _integer(record["cycle"])
                and _integer(record["phase"])
                and record["cycle"] == j
                and record["phase"] == phase,
                "planned call",
            )
            d = record["observation"]
            first = trial.first(item["index"], j, phase)
            v: dict
            if d is None:
                v = dict(order=first, state="missing", covered=False)
            else:
                _require(
                    time_ns(d["event"])
                    and max(last, cut + phase * 10**6) <= d["event"] < cut + trial.STEP,
                    "caller slot",
                )
                if d["state"] == "busy" or d["check"] == "busy":
                    left, right = (
                        (d["begin"], d["returned"])
                        if d["state"] == "busy"
                        else (d["returned"], d["validated"])
                    )
                    _require(
                        any(
                            frame["start"] <= right and frame["after"] >= left
                            for frame in frames
                        ),
                        "unwitnessed contention",
                    )
                v = check_call(d, u, s, first, later)
                until = cut + (
                    trial.PHASES[i + 1] * 10**6
                    if i + 1 < len(trial.PHASES)
                    else trial.STEP
                )
                v["late"] = v["stop"] >= until
                v["late_entry"] = v["event"] >= until
                last = v["stop"]
                _require(last <= r["end"], "outside period")
                v["covered"] = not v["late_entry"] and power.coverage(
                    samples, labels, min(u["start"], v["event"]), last
                )
            results.append(
                dict(v, period=item["index"], phase=phase, label=item["label"])
            )
    return results


def group(rows: list[dict]) -> dict:
    usable = [r for r in rows if r["covered"]]
    issued = [r for r in usable if r["state"] == "ok"]
    latency = stats([r["total"] for r in issued])
    return dict(
        planned=len(rows),
        crossed_phase=sum(r.get("late", False) for r in rows),
        late_entry=sum(r.get("late_entry", False) for r in rows),
        all_returns=stats([r["total"] for r in rows if r["state"] == "ok"]),
        covered=len(usable),
        accepted=len(issued),
        outcomes=dict(Counter(r["state"] for r in rows)),
        validated_ns=latency,
        p99_ns=sorted(r["total"] for r in issued)[(99 * len(issued) - 1) // 100]
        if issued
        else None,
        call_ns=stats([r["call"] for r in issued]),
        event_age_ns=stats([r["age"] for r in issued]),
        wall_read_ns=stats([r["wall_cost"] for r in usable]),
        over_50us=sum(r["total"] > 50000 for r in issued),
        radius_ns=stats([r["radius"] for r in issued]),
        guard_ns=stats([r["guard"] for r in issued]),
        publication_age_ns=stats([r["publication_age"] for r in issued]),
        latest_support_age_ns=stats([r["support_age"] for r in issued]),
        oldest_endpoint_age_ns=stats([r["oldest_age"] for r in issued]),
        coverage=bool(rows) and len(usable) * 100 >= 95 * len(rows),
        cost=bool(issued) and latency["p95"] <= 50000,
    )


def report(folder: Path) -> dict:
    raw = _bytes(folder / "trial.json")
    spec = _object(raw)
    _require(encode(trial.design(spec["trial_id"])) == raw, "wrong plan or sources")
    watch = folder / "power"
    seal = sha(_bytes(watch / "complete.json"))
    paths = [folder / f"run-{i:02}" for i in range(1, 5)]
    receipts = [_bytes(p / "receipt.json") for p in paths]
    done = encode(
        dict(
            schema=trial.VERSION,
            trial_sha256=sha(raw),
            receipts=[sha(v) for v in receipts],
            power_sha256=seal,
        )
    )
    _require(done == _bytes(folder / "complete.json"), "trial seal")
    meta, info, samples = power_watch.read(watch)
    _require(
        info["reason"] == "stop"
        and meta["trial_sha256"] == sha(raw)
        and type(meta["qpc_hz"]) is int
        and meta["qpc_hz"] == spec["qpc_hz"]
        and meta["seconds"] == trial.MAX_WATCH
        and seal == sha(_bytes(watch / "complete.json")),
        "wrong monitor",
    )
    labels = power.epochs(samples)
    last = samples[0].battery_end
    rows = []
    for path, item, data in zip(paths, spec["runs"], receipts, strict=True):
        r = _object(data)
        rows.extend(validate_period(path, item, r, samples, labels))
        a, b = worker(r)
        _require(last < a < b <= samples[-1].begin, "worker/witness overlap")
        last = b
    cells = [
        dict(
            workload=label,
            first=key,
            **group([r for r in rows if r["label"] == label and r["order"] == key]),
        )
        for label in ("idle", "loaded")
        for key in ("application", "windows")
    ]
    summary = power.summary(samples)
    enough = all(v["coverage"] for v in cells)
    return dict(
        schema="wht/application-cost-v1",
        seal=sha(done),
        overall=group(rows),
        cells=cells,
        phases=[
            dict(phase_ms=p, **group([r for r in rows if r["phase"] == p]))
            for p in trial.PHASES
        ],
        power={
            k: summary[k]
            for k in (
                "samples",
                "reported_ac",
                "changes",
                "line_changes",
                "invalid",
                "stale",
            )
        },
        sufficient=enough,
        cost_candidate=enough and all(v["cost"] for v in cells),
        limits="Windows timing of synthetic anchors only. median2 is twice median. No UTC validation.",
        campaign_pass=False,
        utc_error_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = report(args.trial)
        write_once(args.output, encode(result))
        sys.stdout.write(
            encode(
                dict(
                    sufficient=result["sufficient"],
                    cost_candidate=result["cost_candidate"],
                    accepted=result["overall"]["accepted"],
                )
            ).decode()
        )
        return 0 if result["sufficient"] else 3
    except Disagreement:
        logging.error("B12 independent arithmetic failure")
        return 1
    except ERRORS as exc:
        logging.error(
            "B12 replay refused (%s). Check sources, streams and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
