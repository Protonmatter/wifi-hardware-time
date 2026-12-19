"""B9 opt-in consumer trial with a separately sealed passive power process."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import logging
import multiprocessing as mp
from pathlib import Path
import sys
import subprocess
import time
import uuid

from clock_observer import budget, polling, power
from clock_observer.capture import capture, encode, read, sha, write_once, writer_hashes
from clock_observer.model import NS, Observation
from verification import (
    native_trial as b2,
    transition_trial as b3,
    cost_trial as b4,
    budget_trial as b5,
    placement_trial as b6,
    power_watch,
    burst,
    compact,
)

VERSION = "wht/consumer-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B9.md"
SECONDS = b6.SECONDS
WARM = b6.WARM
READS = b6.READS
MAX_WATCH = 840


def targets(run: int) -> list[list[str]]:
    result = []
    for block in range(16):

        def key(pair: list[str]) -> bytes:
            path, variant = pair
            return hashlib.sha256(
                f"B9.1|{run}|{block}|{path}|{variant}".encode()
            ).digest()

        result.extend(
            sorted([[p, v] for p in compact.PATHS for v in compact.VARIANTS], key=key)
        )
    return result


def design(trial_id: str, build: dict) -> dict:
    if (
        not isinstance(trial_id, str)
        or len(trial_id) != 32
        or any(c not in "0123456789abcdef" for c in trial_id)
    ):
        raise ValueError("invalid trial identity")
    modules = (
        __file__,
        burst.__file__,
        compact.__file__,
        polling.__file__,
        budget.__file__,
        power.__file__,
        power_watch.__file__,
        b2.__file__,
        b3.__file__,
        b4.__file__,
        b5.__file__,
        b6.__file__,
    )
    return dict(
        schema=VERSION,
        trial_id=trial_id,
        build=build,
        qpc_hz=compact.HZ,
        loop_count=compact.COUNT,
        plan_sha256=sha(PLAN.read_bytes()),
        writer=writer_hashes(),
        sources={p.name: sha(p.read_bytes()) for p in map(Path, modules)},
        seconds=SECONDS,
        warm_s=WARM,
        reads=READS,
        period_ms=250,
        worker_limit_s=b2.WORKER_LIMIT,
        watch_limit_s=MAX_WATCH,
        runs=[
            dict(
                index=i,
                label=label,
                mode="adaptive",
                targets=targets(i),
                warmups=targets(i)[:12],
                loops=list(compact.VARIANTS + compact.VARIANTS[::-1]),
            )
            for i, label in enumerate(b6.LABELS, 1)
        ],
    )


class ConsumerClock(b5.Clock):
    def __init__(self, assignments: list[list[str]], native: compact.Compact):
        super().__init__("adaptive")
        self.assignments = assignments
        self.native = native
        self.bursts: list[dict] = []
        self._pending: int | None = None
        self._queue: list[burst.Triple] = []

    def sample(self, slot: int, count: int) -> Observation:
        self._pending = slot if slot % 5 == 4 else None
        row = super().sample(slot, count)
        if self._queue or self._pending is not None:
            raise ValueError("incomplete timing burst")
        return row

    def _triple(self) -> burst.Triple:
        # The ordinary sampler already ran the guard and power check.
        # Supply seven consecutive measured reads, then one ordinary
        # unscored archival read. No Python logging between burst reads.
        if self._pending is not None:
            slot = self._pending
            self._pending = None
            path, key = self.assignments[slot // 5]
            data, self._queue = compact.transaction(
                self.native, path, key, self.now, self.wall
            )
            self.bursts.append(dict(data, slot=slot))
        if self._queue:
            return self._queue.pop(0)
        return super()._triple()


def _measure(path: Path, item: dict, native: compact.Compact) -> dict:
    clock = ConsumerClock(item["targets"], native)
    cycles = b4.Cycles()

    def require_ac() -> None:
        if clock.power() != "ac":
            raise b2.Hold("AC required")

    begin = clock.now()
    warmups = []
    for path_id, key in item["warmups"]:
        require_ac()
        warmups.append(
            compact.transaction(native, path_id, key, clock.now, clock.wall)[0]
        )
    while (left := begin + WARM * NS - clock.now()) > 0:
        if clock.power() != "ac":
            raise b2.Hold("AC required")
        time.sleep(min(0.25, left / NS))

    def stamp() -> list[int]:
        return [clock.now(), time.process_time_ns(), cycles(), clock.now()]

    start = stamp()
    stats = capture(
        path / "local",
        clock,
        seconds=SECONDS,
        reads=READS,
        period_ms=250,
        label=item["label"],
    )
    stop = stamp()
    data = encode(dict(queries=[asdict(q) for q in clock.extra], waits=clock.waits))
    write_once(path / "timing.json", data)
    loops = []
    for key in item["loops"]:
        require_ac()
        loops.append(compact.batch(native, key, clock.now))
    require_ac()
    calls = encode(dict(warmups=warmups, targets=clock.bursts, loops=loops))
    write_once(path / "calls.json", calls)
    if (path / "calls.json").read_bytes() != calls:
        raise ValueError("B9 sidecar changed")
    saved = stamp()
    if any(a[j] > b[j] for a, b in ((start, stop), (stop, saved)) for j in range(4)):
        raise ValueError("reversed accounting")
    if (path / "timing.json").read_bytes() != data or read(path / "local").complete[
        "summary"
    ] != stats:
        raise ValueError("changed recording")
    return dict(
        index=item["index"],
        mode=item["mode"],
        label=item["label"],
        begin_ns=begin,
        start=start,
        stop=stop,
        saved=saved,
        timing_sha256=sha(data),
        calls_sha256=sha(calls),
        native_sha256=sha((path / "local" / "complete.json").read_bytes()),
    )


def _run(path: Path, item: dict, native: compact.Compact) -> dict:
    path.mkdir(exist_ok=False)
    if item["label"] == "idle":
        return dict(_measure(path, item, native), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=b2._worker, args=(child,), daemon=True)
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
            <= receipt["begin_ns"]
            < receipt["saved"][3]
            <= status["end_ns"]
            or status["end_ns"] - status["start_ns"] > b2.WORKER_LIMIT * NS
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
        help="start six 120 s periods, passive status and three bounded load periods",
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
