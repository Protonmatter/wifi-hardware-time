"""Admit a sealed B11.1 trial and compare equally timed local predictions."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from fractions import Fraction
import logging
from pathlib import Path
import re
import sys

from verification import compact, lookup_trial as trial, native_lookup, power_watch
from . import lookup, power, provider
from .capture import encode, sha, write_once
from .consumer_evidence import check_call, time_ns
from .consumer_report import ERRORS, stats
from .model import NS, Observation, Point, SCALE
from .native import _integer, _object, _require
from .placement_evidence import _bytes
from .provider_report import FIELDS, worker


@dataclass(frozen=True)
class Run:
    item: dict
    updates: dict[int, dict]
    calls: dict[int, dict]
    reasons: dict[int, str]


@dataclass(frozen=True)
class Series:
    runs: list[Run]
    samples: list[power.Reading]
    build: dict
    seal: str
    external: bool


def stream(folder: Path, r: dict, key: str) -> dict[int, dict]:
    spec = r[key]
    _require(
        set(spec) == {"count", "sha256"}
        and _integer(spec["count"])
        and 0 < spec["count"] <= trial.SLOTS,
        "invalid stream count",
    )
    data = _bytes(folder / (key + ".jsonl"), trial.MAX_LINE * spec["count"])
    records = data.splitlines(keepends=True)
    _require(
        sha(data) == spec["sha256"] and len(records) == spec["count"],
        "stream digest or count",
    )
    result = {}
    last = -1
    for line in records:
        _require(len(line) <= trial.MAX_LINE, "oversize frame")
        f = _object(line)
        j = f["slot"]
        _require(_integer(j) and last < j < trial.SLOTS, "invalid slot")
        last = j
        result[j] = f
    return result


def update(
    f: dict, slot: int, due: int, last: int, end: int, state: provider.State
) -> Observation:
    _require(
        set(f) == FIELDS | {"model", "status", "published"}
        and f["path"] == "compact"
        and _integer(f["slot"])
        and f["slot"] == slot
        and f["power"] == "ac"
        and all(
            time_ns(f[k])
            for k in (
                "entry",
                "forecast_ready",
                "begin",
                "available",
                "ready",
                "published",
                "audit",
                "unbiased",
            )
        ),
        "wrong update fields",
    )
    a, b = f["status"]
    x, y = f["model"]
    row = provider.restore(f)
    _require(
        all(time_ns(t) for t in (a, b, x, y))
        and due <= f["entry"] < due + trial.STEP
        and last <= f["entry"] <= f["forecast_ready"] <= a <= b <= row.reads[0][0]
        and row.available <= x <= y <= f["ready"] <= f["published"] <= f["audit"] <= end
        and encode(compact.choose(list(row.reads))) == encode(f["choice"]),
        "publication timeline or selection",
    )
    _require(
        encode(state.predict(slot, f["entry"])) == encode(f["forecast_fs"]),
        "refresh forecast",
    )
    point = state.push(row)
    state.returned(f["ready"])
    _require(encode(asdict(point)) == encode(f["point"]), "full seven-read replay")
    return row


def check_result(
    result: dict,
    path: str,
    start: int,
    event: int,
    slot: int,
    f: dict | None,
    next_pub: int | None,
) -> None:
    _require(
        set(result)
        == {"path", "generation", "state", "wall_fs", "start", "checked", "ready"}
        and result["path"] == path
        and time_ns(result["start"])
        and time_ns(result["ready"])
        and start <= result["start"] <= result["ready"],
        "lookup envelope",
    )
    gen = result["generation"]
    check = result["checked"]
    reason = result["state"]
    ready = result["ready"]
    if gen is None:
        _require(
            check is None
            and result["wall_fs"] is None
            and reason
            in (
                "busy",
                "unavailable",
                "generation",
                "invalid",
                "expired",
                "unpublished",
            ),
            "unissued lookup",
        )
        if (
            f
            and f["published"] < event
            and (next_pub is None or ready < next_pub)
            and reason != "busy"
        ):
            expected = (
                "invalid"
                if f["point"]["state"] != "tracking"
                or f["available"] - f["begin"] > provider.MAX_ADJUST_NS
                else "expired"
                if event >= f["point"]["expiry_ns"]
                else "ok"
            )
            _require(reason == expected, "unsubstantiated abstention")
        return
    if f is None:
        raise ValueError("missing generation")
    _require(
        _integer(gen)
        and gen == slot + 1
        and time_ns(check)
        and result["start"] <= check <= ready
        and f["published"] <= event < f["point"]["expiry_ns"]
        and f["point"]["state"] == "tracking"
        and f["available"] - f["begin"] <= provider.MAX_ADJUST_NS,
        "invalid snapshot",
    )
    if path == "native":
        issued = provider.restore(f)
        dt = 2 * event - issued.q2
        correction = round(issued.ratio * dt * (SCALE // 2))
        _require(
            0 < issued.adjusted <= 10**9
            and 0 < issued.nominal <= 10**9
            and 0 <= correction < 2**64,
            "impossible native projection",
        )
    if reason != "ok":
        _require(
            result["wall_fs"] is None
            and (
                reason == "busy"
                or (reason == "expired" and ready >= f["point"]["expiry_ns"])
                or (reason == "replaced" and next_pub is not None and next_pub <= ready)
            ),
            "lost generation",
        )
        return
    row = provider.restore(f)
    snap = lookup.Snapshot(
        "replay", gen, row, Point(**f["point"]), f["published"]
    )
    _require(
        _integer(result["wall_fs"])
        and result["wall_fs"] == lookup.python_value(snap, event)
        and ready < f["point"]["expiry_ns"]
        and (next_pub is None or check <= next_pub),
        "issued value or expiry",
    )


def caller(t: dict, f: dict | None, next_pub: int | None) -> tuple[int, bool]:
    """Verify an outer stamp for v2 or bound the physical return in v1."""
    if "outer" not in t:
        return t["witness"]["begin"], True
    last = t["event"]
    accepted = True
    for step, read in zip(t["outer"], t["pair"], strict=True):
        _require(
            set(step) == {"begin", "returned", "validated", "state"}
            and all(time_ns(step[k]) for k in ("begin", "returned", "validated"))
            and last
            <= step["begin"]
            <= read["start"]
            <= read["ready"]
            <= step["returned"]
            <= step["validated"],
            "external clock order",
        )
        last = step["validated"]
        decision = step["state"]
        if read["state"] != "ok":
            _require(decision == "withheld", "serving a failed lookup")
        elif f is not None:
            if decision == "ok":
                _require(last < f["point"]["expiry_ns"], "caller expiry")
            elif decision == "expired":
                _require(last >= f["point"]["expiry_ns"], "false expiry")
            elif decision != "busy":
                _require(
                    decision in ("unavailable", "generation", "replaced")
                    and next_pub is not None
                    and next_pub <= last,
                    "unproved supersession",
                )
        accepted &= decision == "ok"
    _require(last <= t["witness"]["begin"], "publication after witness")
    return last, accepted


def validate(
    r: dict,
    updates: dict[int, dict],
    calls: dict[int, dict],
    samples: list[power.Reading],
    labels: list[int],
    external: bool = False,
) -> Run:
    previous = r["start"]
    state = provider.State()
    for i, raw in updates.items():
        update(raw, i, r["start"] + i * trial.STEP, previous, r["end"], state)
        previous = raw["audit"]
    last = r["start"]
    reasons = {}
    ordered = list(updates)
    next_for = {i: updates[j]["published"] for i, j in zip(ordered, ordered[1:])}
    for i in range(trial.SLOTS):
        f = updates.get(i)
        t = calls.get(i)
        if t is None:
            reasons[i] = "missing_call"
            continue
        due = r["start"] + i * trial.STEP
        e = t["event"]
        _require(
            set(t)
            == (
                {"slot", "event", "pair", "witness"}
                | ({"outer"} if external else set())
            )
            and t["slot"] == i
            and time_ns(e)
            and due + trial.STEP // 2 <= e < due + trial.STEP
            and last <= e,
            "event schedule",
        )
        next_pub = next_for.get(i)
        last = e
        for d, key in zip(t["pair"], trial.paths(r, i), strict=True):
            check_result(d, key, last, e, i, f, next_pub)
            last = d["ready"]
        witness = t["witness"]
        check_call(witness, ["compact", "none"], last, r["end"])
        _require(
            all(time_ns(witness[k]) for k in ("begin", "dispatched", "ready", "audit")),
            "off-grid witness",
        )
        last = witness["audit"]
        stop, accepted = caller(t, f, next_pub)
        if f is None:
            reason = "missing_update"
        elif any(d["state"] != "ok" for d in t["pair"]):
            reason = "not_served"
        elif not accepted:
            reason = "caller_rejected"
        elif stop >= f["point"]["expiry_ns"]:
            reason = "return_expired"
        elif next_pub is not None and stop >= next_pub:
            reason = "overlap"
        elif not power.coverage(samples, labels, f["entry"], last):
            reason = "power"
        else:
            reason = "eligible"
        reasons[i] = reason
    return Run(r, updates, calls, reasons)


def load(folder: Path) -> Series:
    raw = _bytes(folder / "trial.json")
    spec = _object(raw)
    build = spec["build"]
    expected = trial.design(spec["trial_id"], build)
    external = spec["schema"] != "wht/lookup-trial-v1"
    if not external:
        # Only the frozen pre-amendment recorder is accepted for the legacy schema.
        expected["schema"] = "wht/lookup-trial-v1"
        expected.pop("amendment_sha256", None)
        expected["sources"]["lookup_trial.py"] = (
            "ebfc2bac9de56407829d4ffd4786084108fe35b4308ebb89bf096943c7543eca"
        )
    _require(
        set(build)
        == {
            "architecture",
            "compiler_version",
            "source_sha256",
            "binary_sha256",
            "compiler_sha256",
        }
        and build["architecture"] in ("win-arm64", "win-amd64", "win32")
        and _integer(build["compiler_version"])
        and build["compiler_version"] > 0
        and bool(re.fullmatch("[a-f0-9]{64}", build["compiler_sha256"]))
        and build["source_sha256"] == sha(native_lookup.source())
        and build["binary_sha256"]
        == sha(_bytes(folder / "native/lookup.dll", 2_000_000))
        and raw == encode(expected),
        "protocol or build mismatch",
    )
    folders = [folder / f"run-{i:02}" for i in range(1, 5)]
    receipts = [_bytes(p / "receipt.json") for p in folders]
    watch = folder / "power"
    pseal = sha(_bytes(watch / "complete.json"))
    done = encode(
        dict(
            schema=spec["schema"],
            trial_sha256=sha(raw),
            receipts=[sha(v) for v in receipts],
            power_sha256=pseal,
        )
    )
    _require(_bytes(folder / "complete.json") == done, "incomplete series")
    meta, info, samples = power_watch.read(watch)
    _require(
        meta["trial_sha256"] == sha(raw)
        and info["reason"] == "stop"
        and meta["seconds"] == trial.MAX_WATCH
        and encode(meta["qpc_hz"]) == encode(compact.HZ)
        and pseal == sha(_bytes(watch / "complete.json")),
        "power link",
    )
    labels = power.epochs(samples)
    last = samples[0].battery_end
    runs = []
    for path, item, data in zip(folders, spec["runs"], receipts, strict=True):
        r = _object(data)
        _require(
            set(r) == set(item) | {"start", "end", "worker", "updates", "calls"}
            and encode({k: r[k] for k in item}) == encode(item)
            and time_ns(r["start"])
            and time_ns(r["end"])
            and trial.SLOTS * trial.STEP <= r["end"] - r["start"] <= trial.LIMIT * NS,
            "bad period receipt",
        )
        begin, end = worker(r)
        _require(last < begin < end <= samples[-1].begin, "worker or power coverage")
        last = end
        runs.append(
            validate(
                r,
                stream(path, r, "updates"),
                stream(path, r, "calls"),
                samples,
                labels,
                external,
            )
        )
    return Series(runs, samples, build, sha(done), external)


def cell(entries: list[tuple[Run, int]]) -> dict:
    counts = Counter(run.reasons[i] for run, i in entries)
    values: dict[str, list[int]] = {"python": [], "native": []}
    internal: dict[str, list[int]] = {"python": [], "native": []}
    bounds: dict[str, list[int]] = {"python": [], "native": []}
    post: dict[str, list[int]] = {"python": [], "native": []}
    movement = []
    age = []
    delta = []
    witness = []
    for run, i in entries:
        if run.reasons[i] != "eligible":
            continue
        f, t = run.updates[i], run.calls[i]
        for j, d in enumerate(t["pair"]):
            path = d["path"]
            inside = d["ready"] - d["start"]
            internal[path].append(inside)
            if "outer" in t:
                outer = t["outer"][j]
                duration = outer["returned"] - outer["begin"]
                post[path].append(outer["validated"] - outer["returned"])
            else:
                duration = inside
                first, second = t["pair"]
                bounds[path].append(
                    second["start"] - t["event"]
                    if j == 0
                    else t["witness"]["begin"] - first["ready"]
                )
            values[path].append(duration)
        _, _, a, b, y = f["choice"]
        _, _, q, z, w = t["witness"]["result"][:5]
        elapsed = Fraction((q + z - a - b) * f["nominal"], 2 * f["adjusted"])
        movement.append(abs(round((w - y - elapsed) * SCALE)))
        age.append(t["event"] - f["published"])
        delta.append(values["native"][-1] - values["python"][-1])
        witness.append(t["witness"]["ready"] - t["witness"]["begin"])
    ref = stats(values["python"])
    native = stats(values["native"])
    wins = sum(v < 0 for v in delta)
    n = len(delta)
    tests = dict(
        coverage=bool(entries) and n * 100 >= 95 * len(entries),
        median=bool(n and ref["median2"])
        and native["median2"] * 10 <= ref["median2"] * 9,
        tail=bool(n) and native["p95"] <= ref["p95"] and native["p95"] <= 50_000,
        wins=bool(n) and wins * 5 >= 3 * n,
    )
    return dict(
        planned=len(entries),
        outcomes=dict(counts),
        matched=n,
        wins=wins,
        ties=delta.count(0),
        internal_ns={p: stats(v) for p, v in internal.items()},
        upper_ns={p: stats(v) for p, v in bounds.items()},
        validation_ns={p: stats(v) for p, v in post.items()},
        witness_abs_fs=stats(movement),
        python_ns=ref,
        native_ns=native,
        paired_delta_ns=stats(delta),
        publication_age_ns=stats(age),
        direct_consumer_ns=stats(witness),
        checks=tests,
        passed=all(tests.values()),
    )


def report(data: Series) -> dict:
    groups: dict[str, dict] = {}
    blocks = []
    for label in ("idle", "loaded"):
        selected = [r for r in data.runs if r.item["label"] == label]
        groups[label] = {}
        for path in lookup.PATHS:
            entries = [
                (r, i)
                for r in selected
                for i in range(trial.WARM, trial.SLOTS)
                if trial.paths(r.item, i)[0] == path
            ]
            groups[label][path] = cell(entries)
    for r in data.runs:
        for j, first in enumerate(r.item["order"]):
            start = trial.WARM + j * trial.BLOCK
            part = cell([(r, i) for i in range(start, start + trial.BLOCK)])
            blocks.append(
                dict(
                    period=r.item["index"],
                    block=j,
                    first=first,
                    matched=part["matched"],
                    wins=part["wins"],
                    delta_median2=part["paired_delta_ns"]["median2"],
                )
            )
    rows = [u for r in data.runs for i, u in r.updates.items() if i >= trial.WARM]
    results = Counter(
        call["state"]
        for r in data.runs
        for i, t in r.calls.items()
        if i >= trial.WARM
        for call in t["pair"]
    )
    status = power.summary(data.samples)
    periods = list(groups["idle"].values()) + list(groups["loaded"].values())
    later: Counter[str] = Counter()
    for run in data.runs:
        for k, t in run.calls.items():
            if k < trial.WARM or not any(d["state"] == "ok" for d in t["pair"]):
                continue
            after = run.updates.get(k + 1)
            later[
                "unknown"
                if not after
                else "continuous"
                if after["point"]["state"] == "tracking"
                else "boundary"
            ] += 1
    return dict(
        schema="wht/lookup-report-v1",
        seal=data.seal,
        external=data.external,
        build=data.build,
        workloads=groups,
        blocks=blocks,
        requests=dict(results),
        next_update=dict(later),
        updates=len(rows),
        warmup_updates=sum(i < trial.WARM for r in data.runs for i in r.updates),
        events=sum(i >= trial.WARM for r in data.runs for i in r.calls),
        power={
            k: status[k]
            for k in (
                "samples",
                "stale",
                "invalid",
                "reported_ac",
                "line_changes",
                "changes",
                "discharging",
            )
        },
        background_ns=dict(
            status=stats([u["status"][1] - u["status"][0] for u in rows]),
            model=stats([u["model"][1] - u["model"][0] for u in rows]),
            adjustment=stats([u["available"] - u["begin"] for u in rows]),
            publish=stats([u["published"] - u["entry"] for u in rows]),
            audit=stats([u["audit"] - u["published"] for u in rows]),
        ),
        sufficient=all(x["checks"]["coverage"] for x in periods),
        candidate=data.external and all(x["passed"] for x in periods),
        scope="Local forecast service. median2 denotes twice the median. No UTC qualification.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = report(load(args.trial))
        write_once(args.output, encode(result))
        sys.stdout.write(
            encode(
                {k: result[k] for k in ("events", "candidate", "sufficient")}
            ).decode()
        )
        return 0 if result["sufficient"] else 3
    except ERRORS as exc:
        logging.error(
            "Lookup replay refused (%s). Check sources, completion and new output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
