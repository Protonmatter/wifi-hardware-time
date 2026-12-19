"""B11 opt-in local lookup comparison with a separate publication thread."""

from __future__ import annotations

import argparse
import hashlib
import logging
import multiprocessing as mp
from multiprocessing.process import BaseProcess
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator

from clock_observer import lookup, power, provider, consumer_evidence
from clock_observer.capture import Windows, encode, write_once, writer_hashes, sha
from clock_observer.model import NS, Observation, Point
from verification import (
    provider_trial as b10,
    native_trial as b2,
    power_watch,
    burst,
    compact,
    native_lookup,
)

VERSION = "wht/lookup-trial-v2"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B11.md"
LIMIT = b10.LIMIT
MAX_WATCH = b10.MAX_WATCH
STEP = NS // 4
WARM = 8
BLOCK = 20
BLOCKS = 32
SLOTS = WARM + BLOCK * BLOCKS
MAX_LINE = 4096


def order(period: int) -> list[str]:
    permutation = sorted(
        range(BLOCKS),
        key=lambda i: hashlib.sha256(f"B11.1|{period}|{i}".encode()).digest(),
    )
    return [
        "native" if j in permutation[: BLOCKS // 2] else "python" for j in range(BLOCKS)
    ]


def paths(item: dict, slot: int) -> tuple[str, str]:
    first = (
        lookup.PATHS[slot % 2] if slot < WARM else item["order"][(slot - WARM) // BLOCK]
    )
    return (first, "python" if first == "native" else "native")


def design(trial_id: str, build: dict) -> dict:
    if (
        not isinstance(trial_id, str)
        or len(trial_id) != 32
        or any(ch not in "0123456789abcdef" for ch in trial_id)
    ):
        raise ValueError("invalid series identity")
    modules = (
        __file__,
        lookup.__file__,
        provider.__file__,
        native_lookup.__file__,
        b10.__file__,
        b2.__file__,
        power_watch.__file__,
        power.__file__,
        consumer_evidence.__file__,
        compact.__file__,
        burst.__file__,
    )
    runs = [
        dict(index=i, label=label, identity=f"{trial_id}-{i}", order=order(i))
        for i, label in enumerate(("idle", "loaded", "loaded", "idle"), 1)
    ]
    return dict(
        schema=VERSION,
        provider=lookup.VERSION,
        trial_id=trial_id,
        build=build,
        writer=writer_hashes(),
        sources={p.name: sha(p.read_bytes()) for p in map(Path, modules)},
        plan_sha256=sha(PLAN.read_bytes()),
        amendment_sha256=sha(PLAN.with_name("EXPERIMENT-B11-RETURN.md").read_bytes()),
        step=STEP,
        slots=SLOTS,
        warmup=WARM,
        block=BLOCK,
        worker_limit_s=LIMIT,
        watch_limit_s=MAX_WATCH,
        qpc_hz=compact.HZ,
        schedule_sha256=sha(encode(runs)),
        runs=runs,
    )


class TimedState(provider.State):
    def __init__(self, now: Callable[[], int]):
        super().__init__()
        self.now = now
        self.begin = self.end = 0

    def push(self, row: Observation) -> Point:
        self.begin = self.now()
        result = super().push(row)
        self.end = self.now()
        return result


def schedule(
    start: int, clock: Windows, stop: threading.Event, offset: int
) -> Iterator[int]:
    index = 0
    while index < SLOTS and not stop.is_set():
        now = clock.now()
        elapsed = now - start - offset
        due = index * STEP
        if elapsed < due:
            clock.sleep(min(due - elapsed, STEP))
            continue
        index = elapsed // STEP
        if index >= SLOTS:
            break
        yield index
        index += 1


def health(observer: BaseProcess, worker: BaseProcess | None) -> None:
    if not observer.is_alive() or (worker is not None and not worker.is_alive()):
        raise b2.Hold("owned status or load process ended early")


def _measure(
    path: Path,
    item: dict,
    native: native_lookup.Native,
    observer: BaseProcess,
    worker: BaseProcess | None,
) -> dict:
    source = provider.Live("compact", native)
    clock = Windows()
    now = clock.now
    model = TimedState(now)
    source.state = model
    original = source.clock.power
    status = [0, 0]

    def timed_power() -> str | None:
        status[0] = now()
        result = original()
        status[1] = now()
        return result

    source.clock.power = timed_power
    board = lookup.Board(item["identity"])
    stop = threading.Event()
    updates: list[dict] = []
    calls: list[dict] = []
    faults: list[BaseException] = []
    start = now() + 50_000_000

    def producer() -> None:
        try:
            for i in schedule(start, source.clock, stop, 0):
                entry = now()
                if entry >= start + (i + 1) * STEP:
                    continue
                result = source.read(i, entry)
                ready = now()
                source.state.returned(ready)
                if result.row.power != "ac":
                    raise b2.Hold("AC unavailable")
                published = board.publish(result.row, result.point, now)
                frame = source.audit(result, ready)
                updates.append(
                    dict(
                        frame,
                        status=status.copy(),
                        model=[model.begin, model.end],
                        published=published,
                    )
                )
        except BaseException as exc:
            board.revoke()
            faults.append(exc)
            stop.set()

    thread = threading.Thread(target=producer, name="B11-publisher")
    thread.start()
    try:
        for i in schedule(start, clock, stop, STEP // 2):
            health(observer, worker)
            e = now()
            if e >= start + (i + 1) * STEP:
                continue
            pair = []
            outer = []
            for key in paths(item, i):
                begin = now()
                result = lookup.lookup(board, item["identity"], i, e, key, native, now)
                returned = now()
                # Record the callee result even when the caller must discard it.
                state = "withheld"
                deadline = 0
                if result["state"] == "ok":
                    snap, state = board.acquire(item["identity"], i, e)
                    if snap is not None:
                        deadline = snap.point.expiry_ns
                        state = board.finish(snap, returned)
                validated = now()
                if state == "ok" and validated >= deadline:
                    state = "expired"
                pair.append(result)
                outer.append(
                    dict(
                        begin=begin, returned=returned, validated=validated, state=state
                    )
                )
            witness, _ = compact.transaction(native, "compact", "none", now, clock.wall)
            calls.append(dict(slot=i, event=e, pair=pair, outer=outer, witness=witness))
        left = start + SLOTS * STEP - now()
        if left > 0 and not stop.is_set():
            clock.sleep(left)
        health(observer, worker)
    finally:
        stop.set()
        thread.join()
        board.revoke()
    if faults:
        raise faults[0]
    end = now()
    if not updates or not calls or end - start > LIMIT * NS:
        raise b2.Hold("incomplete provider operation")

    def save(name: str, records: list[dict]) -> dict:
        lines = [encode(r) for r in records]
        if len(lines) > SLOTS or max(map(len, lines)) > MAX_LINE:
            raise ValueError("oversized stream")
        raw = b"".join(lines)
        p = path / name
        write_once(p, raw)
        if p.read_bytes() != raw:
            raise ValueError("stream changed")
        return dict(count=len(lines), sha256=sha(raw))

    return dict(
        **item,
        start=start,
        end=end,
        updates=save("updates.jsonl", updates),
        calls=save("calls.jsonl", calls),
    )


def _run(
    path: Path, item: dict, native: native_lookup.Native, observer: BaseProcess
) -> dict:
    path.mkdir(exist_ok=False)
    if item["label"] == "idle":
        return dict(_measure(path, item, native, observer, None), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=b10._worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("worker not ready")
        receipt = _measure(path, item, native, observer, worker)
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
    native, build = native_lookup.build(folder / "native")
    try:
        native.check()
        _record(folder, native, build)
    finally:
        native.close()


def _record(folder: Path, native: native_lookup.Native, build: dict) -> None:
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
            raw = encode(_run(path, item, native, observer))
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
        or sha(native_lookup.source()) != build["source_sha256"]
        or sha((folder / "native/lookup.dll").read_bytes()) != build["binary_sha256"]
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
        help="start four 162 s periods, passive status and two bounded load periods",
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
