"""Separate, bounded, read-only Windows observer. Never starts either external sampler."""

from __future__ import annotations

import argparse
from collections.abc import Callable
import ctypes as ct
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from typing import Protocol
import uuid

from .model import NS, VERSION, Model, Observation, Point, Policy, summary

MAX_POINTS = 150_001
WATCH_FILES = {"ntp": "*.manifest.json", "tsf": "sampler-session-start.json"}


class Source(Protocol):
    hz: int

    def now(self) -> int: ...
    def sleep(self, delay_ns: int) -> None: ...
    def sample(self, slot: int, count: int) -> Observation: ...


class Windows:
    """Use the same absolute counter conversion as the NTP probe."""

    def __init__(self) -> None:
        from utc_quorum.exchange import qpc_ns, wall_ns, QPC_HZ
        from utc_quorum.conditions import power_source

        self.now = qpc_ns
        self.wall = wall_ns
        self.hz = QPC_HZ
        self.power = power_source
        self._previous: tuple[int, int] | None = None
        # Windows API forwarding differs across builds. Resolve only read APIs.
        dlls = [ct.WinDLL(name, use_last_error=True) for name in ("kernel32.dll", "KernelBase.dll")]
        p64 = ct.POINTER(ct.c_uint64)

        def resolve(name, params, restype):
            for dll in dlls:
                func = getattr(dll, name, None)
                if func is not None:
                    func.argtypes = params
                    func.restype = restype
                    return func
            raise OSError(f"clock API unavailable: {name}")

        self._adjust = resolve("GetSystemTimeAdjustmentPrecise", [p64, p64, ct.POINTER(ct.c_int)], ct.c_int)
        self._awake = resolve("QueryUnbiasedInterruptTimePrecise", [p64], None)
        self._cpu = resolve("GetSystemTimes", [p64, p64, p64], ct.c_int)

    def sleep(self, delay_ns: int) -> None:
        time.sleep(delay_ns / NS)

    def _utilization(self) -> int | None:
        idle, kernel, user = ct.c_uint64(), ct.c_uint64(), ct.c_uint64()
        if not self._cpu(ct.byref(idle), ct.byref(kernel), ct.byref(user)):
            self._previous = None
            return None
        before = self._previous
        total = kernel.value + user.value
        self._previous = (total, idle.value)
        if before is None:
            return None
        delta = total - before[0]
        busy = delta - (idle.value - before[1])
        return (1000 * busy + delta // 2) // delta if 0 <= busy <= delta and delta > 0 else None

    def _triple(self) -> tuple[int, int, int]:
        lo = self.now()
        t = self.wall()
        return lo, self.now(), t

    def sample(self, slot: int, count: int) -> Observation:
        a, b, off, awake = ct.c_uint64(), ct.c_uint64(), ct.c_int(), ct.c_uint64()
        power = self.power() or "unknown"
        reads = tuple(self._triple() for _ in range(count))
        before = self.now()
        ok = self._adjust(ct.byref(a), ct.byref(b), ct.byref(off))
        available = self.now()
        err = 0 if ok else (ct.get_last_error() or 1)
        self._awake(ct.byref(awake))
        return Observation(
            slot,
            reads,
            before,
            available,
            a.value,
            b.value,
            bool(off.value),
            power,
            awake.value * 100,
            err,
            self._utilization(),
        )


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(obj: object) -> bytes:
    return (json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def write_once(path: Path, data: bytes) -> None:
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def writer_hashes() -> dict[str, str]:
    pkg = Path(__file__).resolve().parent
    paths = [
        pkg / "capture.py",
        pkg / "model.py",
        pkg.parent / "utc_quorum" / "exchange.py",
        pkg.parent / "utc_quorum" / "conditions.py",
    ]
    return {p.name: sha(p.read_bytes()) for p in paths}


def _quantities(rows: list[Observation], points: list[Point], count: int) -> dict:
    cpu = sorted(s.cpu_permille for s in rows if s.cpu_permille is not None)
    return dict(
        summary(points),
        scheduled=count,
        missed=count - len(rows),
        cpu_median_pct=cpu[len(cpu) // 2] / 10 if cpu else None,
        max_bracket_ns=max(s.best[1] - s.best[0] for s in rows),
        max_availability_delay_ns=max(s.available - s.best[0] for s in rows),
    )


def _watch(kind: str, folder: Path) -> set[Path]:
    if kind not in WATCH_FILES or not folder.is_dir():
        raise ValueError("a watch directory must already exist")
    # TSF runs use campaign/condition. Point at the root, campaign, or condition.
    names = [WATCH_FILES[kind]]
    if kind == "tsf":
        names.extend(["*/sampler-session-start.json", "*/*/sampler-session-start.json"])
    return {p for name in names for p in folder.glob(name) if p.is_file()}


def _observe(kind: str, folder: Path, old: set[Path], now: Callable[[], int]) -> dict | None:
    paths = _watch(kind, folder) - old
    if not paths:
        return None
    if len(paths) != 1:
        raise ValueError("ambiguous concurrent recording")
    (source,) = paths
    if source.stat().st_size > 1_000_000:
        raise ValueError("unreasonable start marker")
    raw = source.read_bytes()
    try:
        meta = json.loads(raw)
    except ValueError:
        return None  # still being written
    key = "run_id" if kind == "ntp" else "session_id"
    if not isinstance(meta, dict) or not isinstance(meta.get(key), str) or not meta[key]:
        raise ValueError("missing producer identity")
    return dict(sha256=sha(raw), observed_ns=now())


def capture(
    folder: Path,
    source: Source,
    *,
    seconds: int,
    reads: int = 7,
    period_ms: int = 250,
    label: str = "ambient",
    watch: dict[str, Path] | None = None,
    policy: Policy = Policy(),
) -> dict:
    if (
        type(seconds) is not int
        or not 1 <= seconds <= 86400
        or type(period_ms) is not int
        or not 25 <= period_ms <= 1000
    ):
        raise ValueError("invalid duration or period")
    step = period_ms * 1_000_000
    count = seconds * NS // step + 1
    if count > MAX_POINTS or step >= policy.stale_ns or not 1 <= reads <= 32 or label not in LABELS:
        raise ValueError("invalid slots, sampling period, or label")
    paths = watch or {}
    seen = {k: _watch(k, v) for k, v in paths.items()}
    origins: dict[str, dict] = {}
    folder.mkdir(exist_ok=False)
    design = dict(
        schema=VERSION,
        id=uuid.uuid4().hex,
        created=datetime.now(timezone.utc).isoformat(),
        qpc_hz=source.hz,
        policy=asdict(policy),
        label=label,
        seconds=seconds,
        count=count,
        period_ns=step,
        reads=reads,
        watch=sorted(paths),
        hashes=writer_hashes(),
    )
    plan = encode(design)
    write_once(folder / "plan.json", plan)
    model = Model(policy)
    rows: list[Observation] = []
    points: list[Point] = []
    digest = hashlib.sha256()
    missing = 0
    raw = folder / "observations.jsonl"
    start = source.now()
    slot = 0
    with raw.open("xb") as stream:
        while slot < count:
            target = start + slot * step
            remaining = target - source.now()
            if remaining > step:
                raise ValueError("counter reversed during scheduling")
            if remaining > 0:
                source.sleep(remaining)
                continue
            # Never catch up by emitting a burst after a stall.
            due = (source.now() - start) // step
            if due > slot:
                missing += min(due, count) - slot
                slot = due
                if slot >= count:
                    break
            sample = source.sample(slot, reads)
            if sample.slot != slot or len(sample.reads) != reads:
                raise ValueError("wrong observed slot")
            point = model.push(sample)
            markers = {}
            for k, path in paths.items():
                if k not in origins:
                    witness = _observe(k, path, seen[k], source.now)
                    if witness is not None:
                        origins[k] = witness
                        markers[k] = witness
            line = encode(dict(observation=asdict(sample), local=asdict(point), markers=markers))
            stream.write(line)
            stream.flush()
            digest.update(line)
            rows.append(sample)
            points.append(point)
            slot += 1
        os.fsync(stream.fileno())
    end = source.now()
    if not rows or missing + len(rows) != count or sha(raw.read_bytes()) != digest.hexdigest():
        raise ValueError("changed or empty local record")
    if plan != (folder / "plan.json").read_bytes() or writer_hashes() != design["hashes"]:
        raise ValueError("inputs changed during capture")
    for k, marker in origins.items():
        found = _observe(k, paths[k], seen[k], source.now)
        if not found or found["sha256"] != marker["sha256"]:
            raise ValueError("producer marker changed")
    stats = _quantities(rows, points, count)
    complete = dict(
        schema=VERSION,
        id=design["id"],
        start_ns=start,
        end_ns=end,
        plan_sha256=sha(plan),
        observations_sha256=digest.hexdigest(),
        origins=origins,
        summary=stats,
    )
    write_once(folder / "complete.json", encode(complete))
    return stats


@dataclass(frozen=True)
class Record:
    plan: dict
    complete: dict
    rows: list[Observation]
    points: list[Point]


def read(folder: Path) -> Record:
    """Recompute every point before returning it. Never write the input."""
    design = (folder / "plan.json").read_bytes()
    plan = json.loads(design)
    done = json.loads((folder / "complete.json").read_bytes())
    if (
        done["schema"] != VERSION
        or plan["schema"] != VERSION
        or done["id"] != plan["id"]
        or done["plan_sha256"] != sha(design)
        or plan["hashes"] != writer_hashes()
    ):
        raise ValueError("incompatible or changed recording")
    if not all(
        type(plan[k]) is int and plan[k] > 0 for k in ("qpc_hz", "count", "period_ns", "seconds", "reads")
    ):
        raise ValueError("invalid sampling parameters")
    count = plan["count"]
    if count > MAX_POINTS or count != plan["seconds"] * NS // plan["period_ns"] + 1:
        raise ValueError("invalid schedule")
    model = Model(Policy(**plan["policy"]))
    rows = []
    points = []
    origins: dict[str, dict] = {}
    digest = hashlib.sha256()
    with (folder / "observations.jsonl").open("rb") as f:
        for line in f:
            digest.update(line)
            item = json.loads(line)
            for k, mark in item["markers"].items():
                if k not in WATCH_FILES or k not in plan["watch"] or k in origins:
                    raise ValueError("unexpected producer")
                origins[k] = mark
            values = item["observation"]
            values["reads"] = tuple(tuple(r) for r in values["reads"])
            row = Observation(**values)
            if row.slot >= count or len(row.reads) != plan["reads"]:
                raise ValueError("invalid sampling slot")
            if (
                row.reads[0][0] < done["start_ns"] + row.slot * plan["period_ns"]
                or row.available > done["end_ns"]
                or any(m["observed_ns"] < row.available for m in item["markers"].values())
            ):
                raise ValueError("sample outside schedule")
            point = model.push(row)
            if encode(asdict(point)) != encode(item["local"]):
                raise ValueError("model replay disagrees")
            rows.append(row)
            points.append(point)
    if (
        not rows
        or done["origins"] != origins
        or done["end_ns"] < done["start_ns"] + (count - 1) * plan["period_ns"]
        or digest.hexdigest() != done["observations_sha256"]
        or encode(_quantities(rows, points, count)) != encode(done["summary"])
    ):
        raise ValueError("incomplete or inconsistent replay")
    if (
        not 0 <= done["start_ns"] <= rows[0].reads[0][0]
        or done["end_ns"] < rows[-1].available
        or any(not done["start_ns"] <= m["observed_ns"] <= done["end_ns"] for m in done["origins"].values())
    ):
        raise ValueError("bad observation times")
    return Record(plan, done, rows, points)


LABELS = ("ambient", "idle", "loaded", "transition")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("directory", type=Path)
    cap.add_argument("--seconds", type=int, required=True)
    cap.add_argument("--label", choices=LABELS, default="ambient")
    cap.add_argument("--period-ms", type=int, default=250)
    cap.add_argument("--reads", type=int, default=7)
    cap.add_argument("--watch-ntp", type=Path)
    cap.add_argument("--watch-tsf", type=Path)
    replay = sub.add_parser("replay")
    replay.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "capture":
            watched = {k: v for k, v in (("ntp", args.watch_ntp), ("tsf", args.watch_tsf)) if v is not None}
            capture(
                args.directory,
                Windows(),
                seconds=args.seconds,
                label=args.label,
                reads=args.reads,
                period_ms=args.period_ms,
                watch=watched,
            )
        record = read(args.directory)
        print(encode(record.complete["summary"]).decode().strip())
        if set(record.plan["watch"]) != set(record.complete["origins"]):
            print("one or more watched producers were not observed", file=sys.stderr)
            return 3
        return 0 if record.complete["summary"]["tracked"] else 3
    except (ValueError, TypeError, KeyError, AttributeError, OSError, ArithmeticError) as exc:
        print(f"local observation refused ({type(exc).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
