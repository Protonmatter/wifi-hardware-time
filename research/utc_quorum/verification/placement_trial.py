"""B6 local placement trial. Only explicit execution samples Windows or starts CPU work."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import logging
import multiprocessing as mp
from pathlib import Path
import sys
import time

from clock_observer import budget, polling
from clock_observer.capture import capture, encode, read, sha, write_once, writer_hashes
from clock_observer.model import NS
from verification import (
    native_trial as b2,
    transition_trial as b3,
    cost_trial as b4,
    budget_trial as b5,
)

VERSION = "wht/placement-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B6.md"
SECONDS = 120
WARM = 5
READS = 8
LABELS = ("idle", "loaded", "loaded", "idle", "idle", "loaded")


def design() -> dict:
    modules = (
        __file__,
        polling.__file__,
        budget.__file__,
        b2.__file__,
        b3.__file__,
        b4.__file__,
        b5.__file__,
    )
    return dict(
        schema=VERSION,
        plan_sha256=sha(PLAN.read_bytes()),
        writer=writer_hashes(),
        sources={p.name: sha(p.read_bytes()) for p in map(Path, modules)},
        seconds=SECONDS,
        warm_s=WARM,
        reads=READS,
        period_ms=250,
        worker_limit_s=b2.WORKER_LIMIT,
        runs=[
            dict(index=i, label=label, mode="adaptive")
            for i, label in enumerate(LABELS, 1)
        ],
    )


def _measure(path: Path, item: dict) -> dict:
    # B4 adaptive uses rates and return times only. Neither wall estimate
    # participates in the polling policy. Keep the eighth raw triple intact.
    clock = b5.Clock(item["mode"])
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
        **item,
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
    plan = design()
    header = encode(plan)
    write_once(folder / "trial.json", header)
    receipts = []
    for item in plan["runs"]:
        path = folder / f"run-{item['index']:02}"
        raw = encode(_run(path, item))
        write_once(path / "receipt.json", raw)
        receipts.append(sha(raw))
        sys.stdout.write(f"{path.name} complete\n")
        sys.stdout.flush()
    if encode(design()) != header or (folder / "trial.json").read_bytes() != header:
        raise ValueError("design changed")
    write_once(
        folder / "complete.json",
        encode(dict(schema=VERSION, trial_sha256=sha(header), receipts=receipts)),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute",
        action="store_true",
        required=True,
        help="run six local 120 s captures and three bounded worker periods",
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
            "Series held or interrupted (%s). Keep all partial evidence.",
            type(exc).__name__,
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
