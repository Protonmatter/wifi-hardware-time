"""Offline, event-time comparison of Windows movement, model, station TSF and NTP.

The network reader has no local-adjustment or station inputs. Nothing here
writes a production analysis, sets a clock or sends a packet.
"""

from __future__ import annotations

import argparse
from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
from typing import Callable

from .capture import Record, encode, read, sha, write_once
from .model import NS, SCALE
from .station import STALE_S, Station, load_station, settle_at, upstream

VERSION = "wht/qpc-comparison-v1"


@dataclass(frozen=True)
class Network:
    hz: int
    first: int
    end: int
    marker: str
    width: int
    windows: list
    unknown: set[int]
    hashes: dict


def load_ntp(path: Path, width: int) -> Network:
    """Run the production vote once on the NTP evidence alone. This is never a campaign result."""
    from utc_quorum import evidence, report
    from utc_quorum.conditions import check_link_ids
    from utc_quorum.exchange import load_run
    from utc_quorum.windows import evaluate, grid, timescale_of

    if type(width) is not int or not 1 <= width <= 86400 or path.suffix != ".jsonl":
        raise ValueError("expected a JSONL capture and a positive whole-second grid")
    files = dict(
        raw=path,
        manifest=path.with_suffix(".manifest.json"),
        conditions=path.with_suffix(".conditions.jsonl"),
        complete=path.with_suffix(".complete.json"),
    )
    raw = {n: p.read_bytes() for n, p in files.items()}
    h = {k: sha(data) for k, data in raw.items()}
    mf = evidence.json_object(raw["manifest"], "manifest")
    done = evidence.json_object(raw["complete"], "completion")
    rows, warnings = load_run(path, raw["raw"])
    if (
        not rows
        or warnings
        or timescale_of(rows) != "qpc"
        or not mf
        or not done
        or not done.get("manifest_sha256")
    ):
        raise ValueError("need a completed QPC bundle without replay warnings")
    evidence.check_against_manifest(rows, mf, run_id=path.stem)
    status, reasons = evidence.completion(
        rows,
        mf,
        done,
        run_sha256=h["raw"],
        bound=dict(run_id=path.stem, manifest_sha256=h["manifest"], conditions_sha256=h["conditions"]),
    )
    through = evidence.schedule_end(rows, mf, done, reasons)
    if status != "complete" or reasons or through is None:
        raise ValueError("incomplete capture or unobserved NTP schedule")
    report.run_start_ns(rows, mf, strict=True)
    snaps, warnings = report.load_conditions(files["conditions"], raw["conditions"])
    if warnings:
        raise ValueError("unreadable conditions file")
    check_link_ids(snaps)
    period = report.poll_period(rows, mf)
    grid(rows, width, through_ns=through)
    invalid, _ = report.invalidation(rows, snaps, period, width, through_ns=through)
    unknown = report.link_unknown(rows, snaps, period, width, through_ns=through)
    windows, _ = evaluate(rows, width, invalid=invalid, through_ns=through)
    clock = done["round_clock"]
    return Network(
        mf["qpc_hz"], clock["first_ns"], clock["end_ns"], h["manifest"], width, windows, unknown, h
    )


def _pos(r: Record, q_ns: int) -> int:
    return bisect_left(r.rows, 2 * q_ns, key=lambda v: v.q2)


def local_at(r: Record, q_ns: int) -> dict | None:
    """Interpolate observed movement only inside one tracked segment.

    The predicted lane uses the prior rate, even for a retrospective
    comparison. Raw residual brackets belong to the two observations.
    No claim is made about a wall-clock step between them.
    """
    i = _pos(r, q_ns)
    if not 0 < i < len(r.rows):
        return None
    left, right = r.points[i - 1 : i + 1]
    if (
        right.state != "tracking"
        or left.epoch != right.epoch
        or not left.available_ns <= q_ns <= left.expiry_ns
    ):
        return None
    if left.observed_fs is None or right.observed_fs is None or left.predicted_fs is None:
        return None
    dt = 2 * q_ns - left.q2
    actual = left.observed_fs + round(
        Fraction(dt, right.q2 - left.q2) * (right.observed_fs - left.observed_fs)
    )
    predicted = left.predicted_fs + round((r.rows[i - 1].ratio - 1) * (dt * (SCALE // 2)))
    return dict(
        epoch=left.epoch,
        observed_interpolated_fs=actual,
        predicted_fs=predicted,
        residual_fs=actual - predicted,
        prior_available_ns=left.available_ns,
        observed_available_ns=right.available_ns,
        brackets_at_slots=[left.slot, right.slot],
        endpoint_residual_ranges_fs=[[s.low_fs, s.high_fs] for s in (left, right)],
    )


def _continuous(rec: Record, start: int, end: int) -> bool:
    a = _pos(rec, start)
    b = _pos(rec, end)
    if b >= len(rec.rows) or (a == 0 and start * 2 < rec.rows[0].q2):
        return False
    if rec.rows[a].q2 != start * 2:
        a -= 1
    return (
        rec.points[a].state != "invalid"
        and rec.points[b].state == "tracking"
        and rec.points[a].epoch == rec.points[b].epoch
    )


class SessionMismatch(ValueError):
    """A public, identifier-free reason for refusing an association."""


def _check_session(rec: Record, net: Network, station: Station) -> None:
    if not (net.hz == station.hz == rec.plan["qpc_hz"]):
        raise SessionMismatch("counter frequency mismatch")
    done = rec.complete
    for key, marker, first, end in (
        ("tsf", station.marker, station.first * NS // station.hz, station.end * NS // station.hz),
        ("ntp", net.marker, net.first, net.end),
    ):
        obs = done["origins"].get(key)
        if key not in rec.plan["watch"] or not obs or marker != obs["sha256"]:
            raise SessionMismatch(f"missing or mismatched {key} start marker. Use concurrent, watched runs.")
        if (
            not done["start_ns"] <= first < end <= done["end_ns"]
            or not done["start_ns"] <= obs["observed_ns"] <= end
        ):
            raise SessionMismatch(f"{key} ran outside the local observation period")
    if max(net.first, station.first * NS // station.hz) >= min(net.end, station.end * NS // station.hz):
        raise SessionMismatch("recordings do not overlap")
    if any(a.q2 >= b.q2 for a, b in zip(rec.rows, rec.rows[1:])):
        raise SessionMismatch("nonmonotone observer counter")


def _network(w, unknown: bool) -> dict:
    return dict(
        formed=w.formed,
        acquiring=w.acquiring,
        reacquiring=w.reacquiring,
        invalidated=w.invalidated or None,
        link_unknown=unknown,
        operators=len(w.members),
        estimate_ns=w.o_ns,
        bound_lo_ns=w.bound_lo_ns,
        bound_hi_ns=w.bound_hi_ns,
        span_s=w.span_s,
        rate=w.rate,
    )


def _station_continuous(station: Station, first: int, last: int) -> bool:
    """Even a gap strictly between two settled brackets invalidates the change."""
    samples = station.samples
    i = bisect_left(samples, first, key=lambda s: s.sequence)
    n = last - first + 1
    if n <= 0 or i + n > len(samples):
        return False
    for j in range(i, i + n):
        s = samples[j]
        if s.sequence != first + (j - i):
            return False
        if j > i and s.lower_qpc - samples[j - 1].upper_qpc > STALE_S * station.hz:
            return False
    return True


def _complete_bound(network: dict) -> bool:
    return (
        all(type(network[k]) is int for k in ("estimate_ns", "bound_lo_ns", "bound_hi_ns"))
        and network["bound_lo_ns"] <= network["bound_hi_ns"]
    )


def _changes(records: list[dict], width: int, station: Station) -> dict:
    """Difference only adjacent, fully supported windows. No verdict or feedback path."""
    rows: list[dict] = []
    for i, b in enumerate(records):
        reasons: list[str] = []
        item = dict(to_index=b["index"], from_index=None, reasons=reasons)
        rows.append(item)
        if not i:
            reasons.append("first")
            continue
        a = records[i - 1]
        item["from_index"] = a["index"]
        elapsed = b["qpc_ns"] - a["qpc_ns"]
        if b["index"] != a["index"] + 1 or elapsed != width * NS:
            reasons.append("nonadjacent")
        for end, record in (("from", a), ("to", b)):
            network = record["network"]
            reasons.extend(f"{end}_{cause}" for cause in record["unavailable"])
            for flag in ("acquiring", "reacquiring"):
                if network[flag]:
                    reasons.append(f"{end}_{flag}")
            if not _complete_bound(network):
                reasons.append(f"{end}_incomplete_bound")
        if reasons:
            continue
        x, y = a["local"], b["local"]
        u, v = a["station"], b["station"]
        if x["epoch"] != y["epoch"]:
            reasons.append("local_epoch_break")
        if not _station_continuous(station, u["earlier"], v["later"]):
            reasons.append("station_gap")
        if reasons:
            continue
        # Offsets can be at Unix-epoch scale. Subtract as integers. For each
        # interval the smaller change pairs the later low with the earlier high.
        p, q = a["network"], b["network"]
        item.update(
            elapsed_ns=elapsed,
            local=dict(
                observed_fs=y["observed_interpolated_fs"] - x["observed_interpolated_fs"],
                predicted_fs=y["predicted_fs"] - x["predicted_fs"],
                residual_fs=y["residual_fs"] - x["residual_fs"],
                endpoint_slots=[x["brackets_at_slots"], y["brackets_at_slots"]],
            ),
            station=dict(low_ns=v["low_ns"] - u["high_ns"], high_ns=v["high_ns"] - u["low_ns"]),
            network=dict(
                estimate_ns=q["estimate_ns"] - p["estimate_ns"],
                low_ns=q["bound_lo_ns"] - p["bound_hi_ns"],
                high_ns=q["bound_hi_ns"] - p["bound_lo_ns"],
            ),
        )
    return dict(schema="wht/qpc-changes-v1", rows=rows, usable=sum(not r["reasons"] for r in rows))


def combine(rec: Record, net: Network, station: Station, settle: Callable) -> dict:
    """Each row refers to the network window midpoint. Retain declined and partial windows."""
    _check_session(rec, net, station)
    records = []
    for w in net.windows:
        q = w.x_ns
        local = local_at(rec, q)
        radio = settle_at(station, q, settle)
        network = _network(w, w.index in net.unknown)
        half = net.width * NS // 2
        missing = []
        if not w.formed or len(w.members) < 3 or w.invalidated or network["link_unknown"]:
            missing.append("network")
        if local is None or not _continuous(rec, q - half, q + half):
            missing.append("local")
        if (
            radio["state"] != "settled"
            or station.first * NS > (q - half) * station.hz
            or station.end * NS < (q + half) * station.hz
            or not _continuous(rec, q, max(q, radio.get("available_ns", q)))
        ):
            missing.append("station")
        records.append(
            dict(
                index=w.index,
                qpc_ns=q,
                network=network,
                local=local,
                station=radio,
                unavailable=missing,
                joint=not missing,
            )
        )
    return dict(
        schema=VERSION,
        mode="offline diagnostic",
        campaign_pass=False,
        utc_accuracy_ns=None,
        observer=rec.plan["id"],
        qpc_hz=net.hz,
        window_s=net.width,
        local_summary=rec.complete.get("summary"),
        input_sha256=dict(
            local=rec.complete.get("observations_sha256"),
            plan=rec.complete.get("plan_sha256"),
            network=net.hashes,
            station=station.digests,
        ),
        station_screen=station.audit,
        windows=records,
        changes=_changes(records, net.width, station),
        joint_windows=sum(r["joint"] for r in records),
        post_acquisition_joint=sum(r["joint"] and not r["network"]["acquiring"] for r in records),
        interpretation="Local movement relative to its epoch. Station and network are separate offsets "
        "against QPC. Window membership uses offline evidence. No real-time availability "
        "or AP, UTC or egress qualification.",
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("station", "network", "join"):
        tool = sub.add_parser(name)
        if name != "network":
            tool.add_argument(
                "--wht", type=Path, required=True, help="trusted local wifi-hardware-time Git repository"
            )
            tool.add_argument(
                "--tsf", type=Path, required=True, help="completed persistent sampler condition folder"
            )
        if name != "station":
            tool.add_argument("--ntp", type=Path, required=True)
            tool.add_argument("--window", type=int, default=60)
        if name == "join":
            tool.add_argument("--local", type=Path, required=True)
            tool.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    try:
        if args.command == "network":
            net = load_ntp(args.ntp, args.window)
            print(
                encode(
                    dict(
                        campaign_pass=False,
                        windows=[_network(w, w.index in net.unknown) for w in net.windows],
                    )
                )
                .decode()
                .strip()
            )
            return 0 if net.windows else 3
        with upstream(args.wht) as api:
            track = load_station(args.tsf, api)
            if args.command == "station":
                print(encode(track.audit).decode().strip())
                return 0
            payload = combine(read(args.local), load_ntp(args.ntp, args.window), track, api.settle)
            write_once(args.output, encode(payload))
            print(f"joint windows: {payload['joint_windows']}/{len(payload['windows'])}, "
                  f"usable changes: {payload['changes']['usable']}, diagnostic only")
            return 0 if payload["joint_windows"] else 3
    except SessionMismatch as exc:
        print(f"comparison refused: {exc}", file=sys.stderr)
        return 2
    except FileExistsError:
        print("comparison refused: choose a fresh output file", file=sys.stderr)
        return 2
    except (
        KeyError,
        ValueError,
        TypeError,
        OSError,
        AttributeError,
        ArithmeticError,
        subprocess.SubprocessError,
        ImportError,
    ) as exc:
        print(f"comparison refused ({type(exc).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
