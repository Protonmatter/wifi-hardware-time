"""B7 opt-in local trial with a separately sealed passive power process."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import logging
import multiprocessing as mp
from pathlib import Path
import sys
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
)

VERSION = "wht/order-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B7.md"
SECONDS = b6.SECONDS
WARM = b6.WARM
READS = b6.READS
MAX_WATCH = 840


def targets(run: int) -> list[list[int]]:
    """Balanced, deterministic permutations. No clock value influences the order."""
    result = []
    for block in range(6):

        def key(pair: list[int]) -> bytes:
            gap, pos = pair
            return hashlib.sha256(f"B7.1|{run}|{block}|{gap}|{pos}".encode()).digest()

        result.extend(sorted([[g, p] for g in (0, 1) for p in range(1, 9)], key=key))
    return result


def design(trial_id: str) -> dict:
    if (
        not isinstance(trial_id, str)
        or len(trial_id) != 32
        or any(c not in "0123456789abcdef" for c in trial_id)
    ):
        raise ValueError("invalid trial identity")
    modules = (
        __file__,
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
            dict(index=i, label=label, mode="adaptive", targets=targets(i))
            for i, label in enumerate(b6.LABELS, 1)
        ],
    )


class OrderClock(b5.Clock):
    """Spacing is outside the precise read bracket. Acquisition ignores the scoring position."""

    def __init__(self, assignments: list[list[int]]):
        super().__init__("adaptive")
        self._gaps = {k * 5 + 4 for k, pair in enumerate(assignments) if pair[0]}
        self._spaced = False
        self._position = 0

    def sample(self, slot: int, count: int) -> Observation:
        self._spaced = slot in self._gaps
        self._position = 0
        return super().sample(slot, count)

    def _triple(self) -> tuple[int, int, int]:
        if self._spaced and self._position:
            time.sleep(0.001)
        self._position += 1
        return super()._triple()


def _measure(path: Path, item: dict) -> dict:
    clock = OrderClock(item["targets"])
    cycles = b4.Cycles()
    begin = clock.now()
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
        native_sha256=sha((path / "local" / "complete.json").read_bytes()),
    )


def _run(path: Path, item: dict) -> dict:
    path.mkdir(exist_ok=False)
    if item["label"] == "idle":
        return dict(_measure(path, item), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=b2._worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("worker not ready")
        receipt = _measure(path, item)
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
    plan = design(uuid.uuid4().hex)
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
            raw = encode(_run(path, item))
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
        encode(design(plan["trial_id"])) != header
        or (folder / "trial.json").read_bytes() != header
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
    ) as exc:
        logging.error(
            "Collection refused (%s). Check Windows APIs and choose a fresh output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
