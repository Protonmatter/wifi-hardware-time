"""B10 opt-in local comparison. No radio, time-server or setting operations."""

from __future__ import annotations

import argparse
import hashlib
import logging
import multiprocessing as mp
from multiprocessing.connection import Connection
from pathlib import Path
import subprocess
import sys
import time
import uuid

from clock_observer import provider, power, consumer_evidence
from clock_observer.capture import encode, write_once, writer_hashes, sha
from clock_observer.model import NS
from verification import native_trial as b2, power_watch, compact, burst

VERSION = "wht/provider-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B10.md"
LIMIT = 225
MAX_WATCH = 900
SECONDS = 200
STEP = NS // 8
SLOTS = SECONDS * 4
MAX_LINE = 4096


def design(trial_id: str, build: dict) -> dict:
    if (
        not isinstance(trial_id, str)
        or len(trial_id) != 32
        or any(x not in "0123456789abcdef" for x in trial_id)
    ):
        raise ValueError("invalid trial identity")
    modules = (
        __file__,
        provider.__file__,
        power.__file__,
        power_watch.__file__,
        consumer_evidence.__file__,
        b2.__file__,
        compact.__file__,
        burst.__file__,
    )
    return dict(
        schema=VERSION,
        provider=provider.VERSION,
        trial_id=trial_id,
        build=build,
        writer=writer_hashes(),
        sources={p.name: sha(p.read_bytes()) for p in map(Path, modules)},
        plan_sha256=sha(PLAN.read_bytes()),
        period_ns=STEP * 2,
        slots=SLOTS,
        seconds=SECONDS,
        worker_limit_s=LIMIT,
        watch_limit_s=MAX_WATCH,
        qpc_hz=compact.HZ,
        runs=[
            dict(index=i + 1, label=label, first="reference" if i % 2 else "compact")
            for i, label in enumerate(("idle", "loaded", "loaded", "idle"))
        ],
    )


def _worker(channel: Connection) -> None:
    """Exit on request, lost parent, power change or independent monotonic deadline."""
    from utc_quorum.conditions import power_source
    from utc_quorum.exchange import qpc_ns

    block = bytes(64 * 1024)
    parent = mp.parent_process()
    deadline = time.monotonic() + LIMIT
    start = qpc_ns()
    cpu = time.process_time_ns()
    batches = 0
    reason = "deadline"
    try:
        if power_source() != "ac":
            return
        channel.send("ready")
        while time.monotonic() < deadline:
            if parent is None or not parent.is_alive():
                return
            if power_source() != "ac":
                reason = "power"
                break
            if channel.poll():
                reason = "finished" if channel.recv() == "stop" else "aborted"
                break
            for _ in range(512):
                hashlib.sha256(block).digest()
            batches += 1
        channel.send(
            dict(
                start_ns=start,
                end_ns=qpc_ns(),
                cpu_ns=time.process_time_ns() - cpu,
                batches=batches,
                reason=reason,
            )
        )
    finally:
        channel.close()


def path_at(first: str, index: int) -> str:
    return (
        first if index % 2 == 0 else ("reference" if first == "compact" else "compact")
    )


def series(lanes: dict[str, provider.Live], first: str) -> tuple[int, int, list[dict]]:
    clock = lanes[first].clock
    start = clock.now()
    index = 0
    frames = []
    while True:
        now = clock.now()
        if now < start:
            raise ValueError("reversed scheduler")
        if now >= start + SECONDS * NS:
            break
        due = start + index * STEP
        if now < due:
            clock.sleep(due - now)
            continue
        index = (now - start) // STEP
        lane = lanes[path_at(first, index)]
        entry = clock.now()
        if entry >= start + (index + 1) * STEP:
            continue
        result = lane.read(index // 2, entry)
        ready = clock.now()
        lane.state.returned(ready)
        if result.row.power != "ac":
            raise b2.Hold("AC unavailable")
        frames.append(lane.audit(result, ready))
        index += 1
    if not frames:
        raise b2.Hold("no scheduled samples")
    return start, now, frames


def _measure(path: Path, item: dict, native: compact.Compact) -> dict:
    lanes = {key: provider.Live(key, native) for key in provider.PATHS}
    start, end, frames = series(lanes, item["first"])
    lines = [encode(frame) for frame in frames]
    if max(map(len, lines)) > MAX_LINE or len(lines) > 2 * SLOTS:
        raise ValueError("provider recording exceeds protocol")
    data = b"".join(lines)
    target = path / "frames.jsonl"
    write_once(target, data)
    if target.read_bytes() != data:
        raise ValueError("changed provider evidence")
    return dict(**item, start=start, end=end, count=len(lines), frames_sha256=sha(data))


def _run(path: Path, item: dict, native: compact.Compact) -> dict:
    path.mkdir(exist_ok=False)
    if item["label"] == "idle":
        return dict(_measure(path, item, native), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=_worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("worker not ready")
        receipt = _measure(path, item, native)
        parent.send("stop")
        if not parent.poll(5):
            raise b2.Hold("worker did not finish")
        status = parent.recv()
        worker.join(5)
        if (
            worker.exitcode != 0
            or status["reason"] != "finished"
            or status["cpu_ns"] <= 0
            or status["batches"] <= 0
            or not status["start_ns"]
            <= receipt["start"]
            < receipt["end"]
            <= status["end_ns"]
            or status["end_ns"] - status["start_ns"] > LIMIT * NS
        ):
            raise b2.Hold("worker coverage")
        return dict(receipt, worker=status)
    finally:
        parent.close()
        worker.join(2)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
        if worker.is_alive():
            raise b2.Hold("owned worker still alive")
        worker.close()


def collect(folder: Path) -> None:
    if b2.OnAC().power() != "ac":
        raise b2.Hold("AC required")
    folder.mkdir(exist_ok=False)
    native, build = compact.build(folder / "native")
    try:
        native.check()
        _record(folder, native, build)
    finally:
        native.close()


def _record(folder: Path, native: compact.Compact, build: dict) -> None:
    plan = design(uuid.uuid4().hex, build)
    header = encode(plan)
    write_once(folder / "trial.json", header)
    watch = folder / "power"
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    observer = ctx.Process(
        target=power_watch.child,
        args=(watch, MAX_WATCH, sha(header), child),
        daemon=True,
    )
    observer.start()
    child.close()
    receipts = []
    stopped = False
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("passive observer unavailable")
        time.sleep(0.125)
        for item in plan["runs"]:
            if not observer.is_alive():
                raise b2.Hold("passive observer stopped")
            path = folder / f"run-{item['index']:02}"
            raw = encode(_run(path, item, native))
            write_once(path / "receipt.json", raw)
            receipts.append(sha(raw))
            sys.stdout.write(f"{path.name} complete\n")
            sys.stdout.flush()
        parent.send("stop")
        stopped = True
    finally:
        try:
            if not stopped and observer.is_alive():
                parent.send("abort")
        finally:
            parent.close()
            observer.join(5)
            if observer.is_alive():
                observer.terminate()
                observer.join(3)
            code = observer.exitcode
            if code is None:
                raise b2.Hold("owned observer still alive")
            observer.close()
    if code != 0:
        raise b2.Hold("passive process exit")
    meta, done, _ = power_watch.read(watch)
    if done["reason"] != "stop" or meta["trial_sha256"] != sha(header):
        raise b2.Hold("missing passive coverage")
    if (
        encode(design(plan["trial_id"], build)) != header
        or (folder / "trial.json").read_bytes() != header
        or sha(compact.source()) != build["source_sha256"]
        or sha((folder / "native/compact.dll").read_bytes()) != build["binary_sha256"]
    ):
        raise ValueError("protocol changed")
    write_once(
        folder / "complete.json",
        encode(
            dict(
                schema=VERSION,
                trial_sha256=sha(header),
                receipts=receipts,
                power_sha256=sha((watch / "complete.json").read_bytes()),
            )
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute",
        action="store_true",
        required=True,
        help="start four 200 s periods, passive status and two bounded load periods",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="new private folder below an existing parent",
    )
    args = parser.parse_args()
    try:
        collect(args.output)
        return 0
    except (KeyboardInterrupt, b2.Hold) as exc:
        logging.warning(
            "Series held (%s). Retain partial evidence and check reported AC and worker status.",
            str(exc) or "interrupted",
        )
        return 3
    except (
        OSError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        ArithmeticError,
        ValueError,
        EOFError,
        RuntimeError,
        subprocess.TimeoutExpired,
    ) as exc:
        logging.error(
            "Collection refused (%s). Check MSVC, Windows APIs and choose a fresh output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
