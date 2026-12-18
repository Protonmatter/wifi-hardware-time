"""B10 admission and paired diagnostics. No recording or native DLL execution."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import logging
from pathlib import Path
import sys

from verification import compact as c, power_watch, provider_trial as trial
from . import power, provider
from .capture import encode, sha, write_once
from .consumer_evidence import check_build, time_ns
from .consumer_report import ERRORS, stats
from .model import NS, Observation, SCALE
from .native import _integer, _object, _require
from .placement_evidence import _bytes

FIELDS = frozenset(
    "adjusted audit available begin choice cpu_permille disabled entry error forecast_fs forecast_ready nominal path point power raw ready slot unbiased".split()
)


@dataclass(frozen=True)
class Period:
    item: dict
    frames: list[dict]
    reasons: dict[tuple[str, int], str]
    values: dict[tuple[str, int], dict]


@dataclass(frozen=True)
class Trial:
    periods: list[Period]
    samples: list[power.Reading]
    seal: str
    build: dict


def worker(r: dict) -> tuple[int, int]:
    w = r["worker"]
    if r["label"] == "idle":
        _require(w is None, "unexpected desktop worker")
        return r["start"], r["end"]
    keys = {"start_ns", "end_ns", "batches", "cpu_ns"}
    _require(
        isinstance(w, dict)
        and set(w) == keys | {"reason"}
        and w["reason"] == "finished"
        and all(_integer(w[k]) for k in keys)
        and w["batches"] > 0
        and w["cpu_ns"] > 0
        and w["cpu_ns"] <= 2 * (w["end_ns"] - w["start_ns"])
        and time_ns(w["start_ns"])
        and time_ns(w["end_ns"])
        and w["start_ns"] <= r["start"] < r["end"] <= w["end_ns"]
        and w["end_ns"] - w["start_ns"] <= trial.LIMIT * NS,
        "worker lifetime",
    )
    return w["start_ns"], w["end_ns"]


def frames_at(folder: Path, item: dict, receipt: bytes) -> tuple[dict, list[dict]]:
    r = _object(receipt)
    _require(
        set(r) == set(item) | {"start", "end", "count", "frames_sha256", "worker"}
        and encode({k: r[k] for k in item}) == encode(item)
        and _integer(r["count"])
        and 1 <= r["count"] <= 2 * trial.SLOTS
        and time_ns(r["start"])
        and time_ns(r["end"])
        and trial.SECONDS * NS <= r["end"] - r["start"] <= trial.LIMIT * NS,
        "period metadata",
    )
    data = _bytes(folder / "frames.jsonl", trial.MAX_LINE * r["count"])
    lines = data.splitlines(keepends=True)
    _require(
        sha(data) == r["frames_sha256"]
        and len(lines) == r["count"]
        and all(len(line) <= trial.MAX_LINE for line in lines),
        "frame seal or count",
    )
    return r, [_object(line) for line in lines]


def frame(f: dict, receipt: dict, last: int, index: int) -> tuple[Observation, int]:
    _require(
        set(f) == FIELDS
        and _integer(f["slot"])
        and f["slot"] < trial.SLOTS
        and f["path"] in provider.PATHS
        and f["power"] == "ac"
        and all(
            time_ns(f[k])
            for k in (
                "entry",
                "forecast_ready",
                "begin",
                "available",
                "ready",
                "audit",
                "unbiased",
            )
        ),
        "wrong B10 fields",
    )
    expected = 2 * f["slot"] + int(f["path"] != receipt["first"])
    due = receipt["start"] + expected * trial.STEP
    row = provider.restore(f)
    _require(
        index < expected
        and due <= f["entry"] < due + trial.STEP
        and last <= f["entry"] <= f["forecast_ready"] <= row.reads[0][0]
        and row.available <= f["ready"] <= f["audit"] <= receipt["end"]
        and encode(c.choose(list(row.reads))) == encode(f["choice"]),
        "slot, selection or order",
    )
    return row, expected


def validate(
    r: dict, frames: list[dict], samples: list[power.Reading], epochs: list[int]
) -> Period:
    states = {p: provider.State() for p in provider.PATHS}
    prev: dict[str, dict] = {}
    reasons = {(p, i): "missing" for p in provider.PATHS for i in range(trial.SLOTS)}
    values = {}
    last, index = r["start"], -1
    for f in frames:
        row, index = frame(f, r, last, index)
        last = f["audit"]
        path = f["path"]
        key = (path, row.slot)
        state = states[path]
        old = state.prior
        estimate = state.predict(row.slot, f["entry"])
        _require(encode(estimate) == encode(f["forecast_fs"]), "forecast drift")
        # Full raw v1 replay, including all non-winners, checks the actual
        # native selected view's boundary, cumulative point and publication.
        point = state.push(row)
        state.returned(f["ready"])
        _require(encode(asdict(point)) == encode(f["point"]), "model replay differs")
        if point.state != "tracking":
            reason = point.reason or point.state
        elif old is None or estimate is None:
            reason = "no_prior_forecast"
        elif row.available - row.begin > provider.MAX_ADJUST_NS:
            reason = "adjustment_stall"
        elif f["ready"] >= point.expiry_ns or f["ready"] >= old.best[0] + NS:
            reason = "expired"
        elif not power.coverage(samples, epochs, prev[path]["entry"], f["ready"]):
            reason = "uncovered_power"
        else:
            reason = "eligible"
            q = provider.residual(old, row)
            values[key] = dict(
                return_ns=f["ready"] - f["entry"],
                age_ns=f["ready"] - row.best[1],
                forecast_ns=f["forecast_ready"] - f["entry"],
                audit_ns=f["audit"] - f["ready"],
                adjustment_ns=row.available - row.begin,
                model_after_adjust_ns=f["ready"] - row.available,
                abs_fs=abs(q["center_fs"]),
                cumulative_abs_fs=abs(point.residual_fs or 0),
                rate_change=int(old.ratio != row.ratio),
                **q,
            )
        reasons[key] = reason
        prev[path] = f
    return Period(r, frames, reasons, values)


def load(folder: Path) -> Trial:
    header = _bytes(folder / "trial.json")
    spec = _object(header)
    check_build(folder, spec["build"])
    _require(
        header == encode(trial.design(spec["trial_id"], spec["build"])),
        "protocol drift",
    )
    watch = folder / "power"
    pseal = sha(_bytes(watch / "complete.json"))
    paths = [folder / f"run-{r['index']:02}" for r in spec["runs"]]
    receipts = [_bytes(path / "receipt.json") for path in paths]
    done = encode(
        dict(
            schema=trial.VERSION,
            trial_sha256=sha(header),
            receipts=[sha(x) for x in receipts],
            power_sha256=pseal,
        )
    )
    _require(done == _bytes(folder / "complete.json"), "incomplete provider trial")
    meta, info, samples = power_watch.read(watch)
    _require(
        meta["trial_sha256"] == sha(header)
        and info["reason"] == "stop"
        and meta["seconds"] == trial.MAX_WATCH
        and type(meta["qpc_hz"]) is int
        and meta["qpc_hz"] == c.HZ
        and sha(_bytes(watch / "complete.json")) == pseal,
        "mismatched power witness",
    )
    labels = power.epochs(samples)
    last = samples[0].battery_end
    periods = []
    for path, item, receipt in zip(paths, spec["runs"], receipts, strict=True):
        r, frames = frames_at(path, item, receipt)
        start, end = worker(r)
        _require(
            last < start < end <= samples[-1].begin,
            "overlap or missing final power witness",
        )
        periods.append(validate(r, frames, samples, labels))
        last = end
    return Trial(periods, samples, sha(done), spec["build"])


def metrics(rows: list[dict]) -> dict:
    fields = (
        "return_ns",
        "age_ns",
        "forecast_ns",
        "audit_ns",
        "adjustment_ns",
        "model_after_adjust_ns",
        "center_fs",
        "abs_fs",
        "cumulative_abs_fs",
    )
    return dict(
        **{k: stats([r[k] for r in rows]) for k in fields},
        rate_changes=sum(r["rate_change"] for r in rows),
        bracket_misses=sum(not r["low_fs"] <= 0 <= r["high_fs"] for r in rows),
        padded_misses=sum(
            not r["padded_low_fs"] <= 0 <= r["padded_high_fs"] for r in rows
        ),
    )


def compare(periods: list[Period]) -> dict:
    ref, fast = provider.PATHS
    pairs = [
        (p.values[ref, i], p.values[fast, i])
        for p in periods
        for i in range(trial.SLOTS)
        if (ref, i) in p.values and (fast, i) in p.values
    ]
    n = len(pairs)
    ordinary = metrics([x for x, _ in pairs])
    compact = metrics([y for _, y in pairs])
    wins = sum(y["return_ns"] < x["return_ns"] for x, y in pairs)
    target = trial.SLOTS * len(periods)
    checks = dict(
        coverage=bool(target) and 100 * n >= 95 * target,
        median=bool(n)
        and ordinary["return_ns"]["median2"] > 0
        and 10 * compact["return_ns"]["median2"]
        <= 9 * ordinary["return_ns"]["median2"],
        p95=bool(n) and compact["return_ns"]["p95"] <= ordinary["return_ns"]["p95"],
        wins=bool(n) and 5 * wins >= 3 * n,
        residual=bool(n)
        and compact["abs_fs"]["p95"] <= ordinary["abs_fs"]["p95"] + 200 * SCALE,
    )
    return dict(
        planned=target,
        matched=n,
        reference=ordinary,
        compact=compact,
        wins=wins,
        ties=sum(x["return_ns"] == y["return_ns"] for x, y in pairs),
        eligibility={
            k: dict(
                Counter(
                    reason
                    for p in periods
                    for (path, _), reason in p.reasons.items()
                    if path == k
                )
            )
            for k in provider.PATHS
        },
        checks=checks,
        passed=all(checks.values()),
    )


def outcomes(periods: list[Period], path: str) -> dict:
    computed = expired = invalidated = 0
    for run in periods:
        prior = None
        for f in run.frames:
            if f["path"] != path:
                continue
            if f["forecast_fs"] is not None and prior is not None:
                computed += 1
                expired += f["ready"] >= prior["point"]["expiry_ns"]
                invalidated += f["point"]["state"] != "tracking"
            prior = f
    return dict(
        computed=computed, expired_at_return=expired, epoch_invalidated=invalidated
    )


def diagnostic(run: Period, path: str) -> dict:
    """Post-trial localization on the same matched slots. Never used by compare()."""
    frames = [
        f
        for f in run.frames
        if f["path"] == path
        and all((p, f["slot"]) in run.values for p in provider.PATHS)
    ]
    checks = [run.values[path, f["slot"]] for f in frames]
    misses = [v for v in checks if not v["padded_low_fs"] <= 0 <= v["padded_high_fs"]]
    return dict(
        before_first_ns=stats(
            [f["raw"][0][0] * 100 - f["forecast_ready"] for f in frames]
        ),
        seven_reads_ns=stats(
            [(f["raw"][-1][1] - f["raw"][0][0]) * 100 for f in frames]
        ),
        to_adjust_ns=stats([f["begin"] - f["raw"][-1][1] * 100 for f in frames]),
        padded_misses=len(misses),
        misses_with_rate_change=sum(m["rate_change"] for m in misses),
        adjustment_stalls_ns=[
            f["available"] - f["begin"]
            for f in run.frames
            if f["path"] == path
            and f["available"] - f["begin"] > provider.MAX_ADJUST_NS
        ],
    )


def report(data: Trial) -> dict:
    work = {
        label: compare([p for p in data.periods if p.item["label"] == label])
        for label in ("idle", "loaded")
    }
    power_counts = power.summary(data.samples)
    return dict(
        schema="wht/provider-report-v1",
        seal=data.seal,
        build=data.build,
        frames=sum(len(p.frames) for p in data.periods),
        forecasts={path: outcomes(data.periods, path) for path in provider.PATHS},
        computed=sum(
            f["forecast_fs"] is not None for p in data.periods for f in p.frames
        ),
        power={
            k: power_counts[k]
            for k in (
                "samples",
                "invalid",
                "epochs",
                "changes",
                "line_changes",
                "reported_ac",
                "stale",
                "disagreements",
            )
        },
        workloads=work,
        exploratory=dict(
            periods=[
                {p: diagnostic(run, p) for p in provider.PATHS} for run in data.periods
            ],
            power={k: power_counts[k] for k in ("percent", "charging", "discharging")},
            status_gaps_ns=[
                y.battery_end - x.battery_end
                for x, y in zip(data.samples, data.samples[1:])
                if not power.contiguous(x, y)
            ],
            discharging_changes=sum(
                x.discharging != y.discharging
                for x, y in zip(data.samples, data.samples[1:])
                if x.state() and y.state() and power.contiguous(x, y)
            ),
        ),
        periods=[
            dict(
                index=p.item["index"],
                label=p.item["label"],
                first=p.item["first"],
                **compare([p]),
            )
            for p in data.periods
        ],
        sufficient=all(r["checks"]["coverage"] for r in work.values()),
        candidate=all(r["passed"] for r in work.values()),
        limits="Staggered local measurements. forecast_ns is internal computation. Only return_ns includes publication. median2 is twice the median. No UTC qualification.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = report(load(args.trial))
        write_once(args.output, encode(result))
        sys.stdout.write(
            encode(
                {k: result[k] for k in ("frames", "sufficient", "candidate")}
            ).decode()
        )
        return 0 if result["sufficient"] else 3
    except ERRORS as exc:
        logging.error(
            "B10 admission refused (%s). Check sources, receipts and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
