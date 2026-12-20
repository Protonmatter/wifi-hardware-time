"""B8 fixed seven-read bursts on an adaptive rate stream. Explicit execution only."""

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
from clock_observer.native import _object
from clock_observer.placement_evidence import _bytes
from verification import (
    native_trial as b2,
    transition_trial as b3,
    cost_trial as b4,
    budget_trial as b5,
    placement_trial as b6,
    burst,
    passive_clock,
)

VERSION = "wht/prelude-trial-v1"
SECONDS = b6.SECONDS
WARM = b6.WARM
READS = b6.READS
LABELS = b6.LABELS


def schedule(run: int) -> list[list[str]]:
    assignments = []
    for block in range(6):

        def sort_key(pair: list[str]) -> tuple[bytes, str, str]:
            path, key = pair
            return (
                hashlib.sha256(f"B8.1|{run}|{block}|{path}|{key}".encode()).digest(),
                path,
                key,
            )

        assignments.extend(
            sorted([[p, v] for p in burst.PATHS for v in burst.VARIANTS], key=sort_key)
        )
    return assignments


def design(identity: str, watch_tag: str, build: dict) -> dict:
    if (
        not isinstance(identity, str)
        or len(identity) != 32
        or any(c not in "0123456789abcdef" for c in identity)
    ):
        raise ValueError("bad trial identity")
    modules = (
        __file__,
        burst.__file__,
        passive_clock.__file__,
        power.__file__,
        budget.__file__,
        polling.__file__,
        b2.__file__,
        b3.__file__,
        b4.__file__,
        b5.__file__,
        b6.__file__,
    )
    return dict(
        schema=VERSION,
        id=identity,
        watch_sha256=watch_tag,
        build=build,
        writer=writer_hashes(),
        sources={p.name: sha(p.read_bytes()) for p in map(Path, modules)},
        plan_sha256=sha(passive_clock.PLAN.read_bytes()),
        seconds=SECONDS,
        warm_s=WARM,
        reads=READS,
        period_ms=250,
        worker_limit_s=b2.WORKER_LIMIT,
        runs=[
            dict(index=i, mode="adaptive", label=label, targets=schedule(i))
            for i, label in enumerate(LABELS, 1)
        ],
    )


class PreludeClock(b5.Clock):
    def __init__(self, assignments: list[list[str]], native: burst.Native):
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
            begin = self.now()
            if path == "native":
                before, values = self.native.batch(key, self.hz)
            else:
                before, values = burst.python_batch(
                    key, self.now, self.wall, self.native.sleep
                )
            end = self.now()
            self.bursts.append(
                dict(
                    slot=slot,
                    path=path,
                    variant=key,
                    begin=begin,
                    end=end,
                    preliminary=before,
                )
            )
            self._queue = values
        if self._queue:
            return self._queue.pop(0)
        return super()._triple()


def _measure(path: Path, item: dict, native: burst.Native) -> dict:
    clock = PreludeClock(item["targets"], native)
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
    data = encode(
        dict(
            queries=[asdict(q) for q in clock.extra],
            waits=clock.waits,
            bursts=clock.bursts,
        )
    )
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


def _run(path: Path, item: dict, native: burst.Native) -> dict:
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


def collect(folder: Path, watch: Path) -> None:
    clock = b2.OnAC()
    if clock.power() != "ac":
        raise b2.Hold("AC required")
    info = passive_clock.read_plan(watch)
    now = clock.now()
    minimum = (SECONDS + WARM) * len(LABELS) + 10
    if (
        not info["witness"]
        or info["seconds"] != passive_clock.DURATION
        or info["qpc_hz"] != clock.hz
        or not info["begin"] <= now <= info["begin"] + (info["seconds"] - minimum) * NS
        or (watch / "complete.json").exists()
        or (watch / "ack.json").exists()
    ):
        raise b2.Hold("need a fresh running monitor with enough time")
    folder.mkdir(exist_ok=False)
    native, details = burst.build(folder / "native")
    try:
        tag = sha(encode(info))
        spec = design(uuid.uuid4().hex, tag, details)
        header = encode(spec)
        write_once(folder / "trial.json", header)
        deadline = time.monotonic() + 5
        ack = watch / "ack.json"
        while not ack.is_file() or not _bytes(ack).endswith(b"\n"):
            if time.monotonic() >= deadline:
                raise b2.Hold("no passive acknowledgement")
            time.sleep(0.05)
        link = _object(_bytes(ack))
        passive_clock.validate_link(link, tag)
        if (
            link["trial_sha256"] != sha(header)
            or not now <= link["begin"] <= link["end"] <= clock.now()
        ):
            raise b2.Hold("passive link mismatch")
        time.sleep(0.125)
        receipts = []
        for item in spec["runs"]:
            if (watch / "complete.json").exists():
                raise b2.Hold("passive observation ended early")
            path = folder / f"run-{item['index']:02}"
            data = encode(_run(path, item, native))
            write_once(path / "receipt.json", data)
            receipts.append(sha(data))
            sys.stdout.write(f"{path.name} complete\n")
            sys.stdout.flush()
        if (
            header != encode(design(spec["id"], tag, details))
            or _bytes(folder / "trial.json") != header
            or _bytes(ack) != encode(link)
            or details["binary_sha256"]
            != sha((folder / "native" / "burst.dll").read_bytes())
        ):
            raise ValueError("recording inputs changed")
    finally:
        native.close()
    write_once(
        folder / "complete.json",
        encode(
            dict(
                schema=VERSION,
                trial_sha256=sha(header),
                ack_sha256=sha(encode(link)),
                receipts=receipts,
            )
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute",
        action="store_true",
        required=True,
        help="build the trusted batch and start the controlled trial",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--watch", type=Path, required=True, help="live B8 passive monitor"
    )
    args = parser.parse_args()
    try:
        collect(args.output, args.watch)
        return 0
    except (KeyboardInterrupt, b2.Hold) as exc:
        logging.warning(
            "Trial held (%s). Retain partial evidence. The independent monitor can finish.",
            str(exc) or "interrupted",
        )
        return 3
    except (
        OSError,
        ValueError,
        TypeError,
        RuntimeError,
        EOFError,
        ArithmeticError,
        KeyError,
        AttributeError,
        IndexError,
        RecursionError,
    ) as exc:
        logging.error(
            "Trial failed (%s). Check MSVC, APIs and the new trial directory.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
