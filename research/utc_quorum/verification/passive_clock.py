"""B8 passive clock and status capture. No worker, AC requirement or device control."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import logging
import os
from pathlib import Path
import re
import sys
from typing import BinaryIO
import uuid

from clock_observer import power
from clock_observer.capture import (
    Windows,
    Record,
    capture,
    encode,
    read,
    sha,
    write_once,
    writer_hashes,
)
from clock_observer.model import NS, Observation, Policy
from clock_observer.native import _integer, _object, _require
from clock_observer.placement_evidence import _bytes

VERSION = "wht/passive-clock-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B8.md"
DURATION = 1200


def plan(seconds: int, hz: int, identity: str, begin: int, witness: bool) -> dict:
    _require(
        _integer(seconds)
        and 1 <= seconds <= 1800
        and _integer(hz)
        and hz > 0
        and _integer(begin)
        and isinstance(identity, str)
        and bool(re.fullmatch("[a-f0-9]{32}", identity))
        and type(witness) is bool,
        "bad watch design",
    )
    return dict(
        schema=VERSION,
        seconds=seconds,
        qpc_hz=hz,
        id=identity,
        begin=begin,
        witness=witness,
        writer=writer_hashes(),
        plan_sha256=sha(PLAN.read_bytes()),
        sources={
            p.name: sha(p.read_bytes()) for p in (Path(__file__), Path(power.__file__))
        },
    )


def validate_link(link: dict, tag: str) -> None:
    _require(
        set(link) == {"trial_sha256", "watch_sha256", "begin", "end"}
        and link["watch_sha256"] == tag
        and isinstance(link["trial_sha256"], str)
        and bool(re.fullmatch("[0-9a-f]{64}", link["trial_sha256"]))
        and _integer(link["begin"])
        and _integer(link["end"])
        and link["begin"] <= link["end"],
        "invalid challenge",
    )


class Monitor(Windows):
    def __init__(self, folder: Path, witness: Path | None, stream: BinaryIO):
        super().__init__()
        self.reader = power.Reader()
        self.folder = folder
        self.witness = witness
        self.stream = stream
        self.digest = hashlib.sha256()
        self.tag = ""
        self.link: dict | None = None

    def sample(self, slot: int, count: int) -> Observation:
        row = super().sample(slot, count)
        status = self.reader.sample(slot)
        raw = encode(asdict(status))
        self.stream.write(raw)
        self.stream.flush()
        self.digest.update(raw)
        if self.witness is not None and self.link is None:
            path = self.witness / "trial.json"
            if path.is_file():
                start = self.now()
                data = _bytes(path)
                end = self.now()
                if not data.endswith(b"\n"):
                    return row
                _require(_object(data)["watch_sha256"] == self.tag, "different monitor")
                self.link = dict(
                    watch_sha256=self.tag, trial_sha256=sha(data), begin=start, end=end
                )
                validate_link(self.link, self.tag)
                write_once(self.folder / "ack.json", encode(self.link))
        return row


def record(folder: Path, seconds: int, witness: Path | None) -> None:
    if witness is not None and (
        witness.exists() or witness.resolve() == folder.resolve()
    ):
        raise ValueError("witness must start later")
    folder.mkdir(exist_ok=False)
    with (folder / "status.jsonl").open("xb") as f:
        monitor = Monitor(folder, witness, f)
        header = encode(
            plan(
                seconds,
                monitor.hz,
                uuid.uuid4().hex,
                monitor.now(),
                witness is not None,
            )
        )
        monitor.tag = sha(header)
        write_once(folder / "plan.json", header)
        capture(
            folder / "local",
            monitor,
            seconds=seconds,
            period_ms=250,
            reads=7,
            label="ambient",
        )
        os.fsync(f.fileno())
    if (
        _bytes(folder / "plan.json") != header
        or sha(_bytes(folder / "status.jsonl", 6_000_000)) != monitor.digest.hexdigest()
    ):
        raise ValueError("passive evidence changed")
    seal = dict(
        schema=VERSION,
        plan_sha256=monitor.tag,
        status_sha256=monitor.digest.hexdigest(),
        clock_sha256=sha(_bytes(folder / "local" / "complete.json")),
        link=monitor.link,
    )
    write_once(folder / "complete.json", encode(seal))


@dataclass(frozen=True)
class Watch:
    clock: Record
    samples: list[power.Reading]
    labels: list[int]
    header: dict
    done: dict
    seal: str


def read_plan(folder: Path) -> dict:
    meta = _object(_bytes(folder / "plan.json"))
    expected = plan(
        meta["seconds"], meta["qpc_hz"], meta["id"], meta["begin"], meta["witness"]
    )
    _require(encode(meta) == encode(expected), "wrong passive source")
    return meta


def load(folder: Path) -> Watch:
    meta = read_plan(folder)
    native = folder / "local"
    complete = _bytes(folder / "complete.json")
    seal = _object(complete)
    data = _bytes(folder / "status.jsonl", 6_000_000)
    link = seal["link"]
    tag = sha(encode(meta))
    if link is not None:
        validate_link(link, tag)
        _require(
            meta["witness"] and _bytes(folder / "ack.json") == encode(link),
            "wrong acknowledgement",
        )
    else:
        _require(not (folder / "ack.json").exists(), "unbound acknowledgement")
    _require(
        encode(
            dict(
                schema=VERSION,
                plan_sha256=tag,
                status_sha256=sha(data),
                clock_sha256=sha(_bytes(native / "complete.json")),
                link=link,
            )
        )
        == complete,
        "bad passive seal",
    )
    _require(
        (native / "observations.jsonl").stat().st_size <= 12_000_000
        and (native / "plan.json").stat().st_size <= 64000,
        "large native file",
    )
    clock = read(native)
    p, c = clock.plan, clock.complete
    _require(
        p["label"] == "ambient"
        and p["seconds"] == meta["seconds"]
        and p["period_ns"] == NS // 4
        and p["reads"] == 7
        and p["qpc_hz"] == meta["qpc_hz"]
        and not p["watch"]
        and not c["origins"]
        and c["start_ns"] >= meta["begin"]
        and encode(p["policy"]) == encode(asdict(Policy()))
        and sha(encode(p)) == c["plan_sha256"]
        and _bytes(native / "complete.json") == encode(c),
        "wrong passive clock",
    )
    rows = [power.Reading(**_object(s)) for s in data.splitlines(keepends=True)]
    labels = power.epochs(rows)
    digest = hashlib.sha256()
    last = c["start_ns"]
    for row, pt, status in zip(clock.rows, clock.points, rows, strict=True):
        _require(
            row.slot == status.slot
            and last <= row.reads[0][0] <= row.available <= status.begin
            and status.battery_end <= c["end_ns"],
            "unpaired passive sample",
        )
        last = status.battery_end
        digest.update(
            encode(dict(observation=asdict(row), local=asdict(pt), markers={}))
        )
    _require(
        digest.hexdigest() == c["observations_sha256"], "noncanonical passive record"
    )
    if link is not None:
        _require(
            c["start_ns"] <= link["begin"] <= link["end"] <= c["end_ns"], "late witness"
        )
    return Watch(clock, rows, labels, meta, seal, sha(complete))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--witness", type=Path, help="future, absent strict trial folder"
    )
    a = parser.parse_args()
    if not 1 <= a.seconds <= 1800:
        parser.error("choose 1 to 1800 seconds")
    try:
        record(a.output, a.seconds, a.witness)
        return 0
    except KeyboardInterrupt:
        logging.warning("Passive observation interrupted. Retain partial output.")
        return 3
    except (
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        AttributeError,
        KeyError,
        IndexError,
        RecursionError,
    ) as exc:
        logging.error(
            "Passive capture failed (%s). Check Windows APIs and fresh paths.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
