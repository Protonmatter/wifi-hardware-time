"""Bounded B7 status watcher. Replay needs no Windows API or live producer."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import logging
import multiprocessing as mp
from multiprocessing.connection import Connection
import os
from pathlib import Path
import sys
import time

from clock_observer import power
from clock_observer.capture import encode, sha, write_once
from clock_observer.model import NS
from clock_observer.native import _integer, _object, _require
from clock_observer.power import PERIOD, Reading, Reader, summary

VERSION = "wht/passive-status-v1"


def plan(seconds: int, hz: int, link: str | None) -> dict:
    _require(
        type(seconds) is int and 1 <= seconds <= 900 and _integer(hz) and hz > 0,
        "duration or frequency",
    )
    return dict(
        schema=VERSION,
        seconds=seconds,
        qpc_hz=hz,
        trial_sha256=link,
        period_ns=PERIOD,
        sources={
            p.name: sha(p.read_bytes()) for p in map(Path, (__file__, power.__file__))
        },
    )


def record(
    path: Path, seconds: int, link: str | None = None, channel: Connection | None = None
) -> None:
    source = Reader()
    design = encode(plan(seconds, source.hz, link))
    path.mkdir(exist_ok=False)
    write_once(path / "plan.json", design)
    parent = mp.parent_process() if channel else None
    digest = hashlib.sha256()
    count = 0
    current = -1
    reason = "duration"
    with (path / "status.jsonl").open("xb") as f:
        start = source.now()
        while True:
            now = source.now()
            if now < start:
                raise ValueError("status clock reversal")
            if parent is not None and not parent.is_alive():
                reason = "orphaned"
                break
            left = start + (current + 1) * PERIOD - now
            if left > 0:
                time.sleep(left / NS)
                continue
            current = (now - start) // PERIOD
            if current > 4 * seconds:
                break
            # A stop request is witnessed by one final pair of calls.
            closing = channel is not None and channel.poll()
            if closing and channel is not None:
                reason = "stop" if channel.recv() == "stop" else "interrupted"
            row = source.sample(current)
            data = encode(asdict(row))
            f.write(data)
            f.flush()
            digest.update(data)
            count += 1
            if count == 1 and channel is not None:
                channel.send("ready")
            if closing or current >= 4 * seconds:
                break
        os.fsync(f.fileno())
        end = source.now()
    if (
        not count
        or (path / "plan.json").read_bytes() != design
        or sha((path / "status.jsonl").read_bytes()) != digest.hexdigest()
    ):
        raise ValueError("inconsistent power evidence")
    write_once(
        path / "complete.json",
        encode(
            dict(
                schema=VERSION,
                plan_sha256=sha(design),
                status_sha256=digest.hexdigest(),
                start_ns=start,
                end_ns=end,
                count=count,
                reason=reason,
            )
        ),
    )


def child(path: Path, seconds: int, link: str, channel: Connection) -> None:
    try:
        record(path, seconds, link, channel)
    finally:
        channel.close()


def read(path: Path) -> tuple[dict, dict, list[Reading]]:
    for name, limit in (
        ("plan.json", 4096),
        ("complete.json", 4096),
        ("status.jsonl", 4_000_000),
    ):
        _require((path / name).stat().st_size <= limit, "oversized status input")
    meta = (path / "plan.json").read_bytes()
    info = _object(meta)
    done = _object((path / "complete.json").read_bytes())
    raw = (path / "status.jsonl").read_bytes()
    _require(
        meta == encode(plan(info["seconds"], info["qpc_hz"], info["trial_sha256"]))
        and done["schema"] == VERSION
        and done["plan_sha256"] == sha(meta)
        and done["status_sha256"] == sha(raw)
        and set(done)
        == {
            "schema",
            "plan_sha256",
            "status_sha256",
            "start_ns",
            "end_ns",
            "count",
            "reason",
        }
        and all(_integer(done[k]) for k in ("start_ns", "end_ns", "count"))
        and done["reason"] in ("stop", "duration", "interrupted", "orphaned"),
        "status binding",
    )
    lines = raw.splitlines(keepends=True)
    _require(
        0 < len(lines) == done["count"] <= 4 * info["seconds"] + 1, "wrong power count"
    )
    rows = [Reading(**_object(line)) for line in lines]
    power.epochs(rows)
    _require(
        all(
            r.slot <= info["seconds"] * 4
            and done["start_ns"] + r.slot * PERIOD <= r.begin
            and r.battery_end <= done["end_ns"]
            for r in rows
        ),
        "power timeline",
    )
    if info["trial_sha256"] is None:
        _require(
            done["reason"] == "duration"
            and done["end_ns"] >= done["start_ns"] + info["seconds"] * NS,
            "incomplete standalone stream",
        )
    return info, done, rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--execute", action="store_true")
    group.add_argument("--replay", type=Path)
    parser.add_argument("--seconds", type=int)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    try:
        if a.execute:
            if a.seconds is None or not 1 <= a.seconds <= 900:
                parser.error("use --seconds 1 through 900")
            record(a.output, a.seconds)
            return 0
        if a.seconds is not None:
            parser.error("--seconds is for collection only")
        _, done, rows = read(a.replay)
        report = dict(
            schema="wht/passive-report-v1",
            status_sha256=done["status_sha256"],
            reason=done["reason"],
            summary=summary(rows),
        )
        write_once(a.output, encode(report))
        return (
            0
            if report["summary"]["epochs"] and done["reason"] in ("duration", "stop")
            else 3
        )
    except KeyboardInterrupt:
        logging.warning("Status observer interrupted. Retain partial output.")
        return 3
    except (
        ValueError,
        TypeError,
        OSError,
        AttributeError,
        IndexError,
        KeyError,
        ArithmeticError,
        RecursionError,
    ) as exc:
        logging.error(
            "Power operation failed (%s). Check Windows APIs, evidence and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
