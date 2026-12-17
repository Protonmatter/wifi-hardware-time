"""B4.1 Windows collection. Only explicit execution starts the bounded local workers."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import ctypes as ct
import logging
import multiprocessing as mp
from pathlib import Path
import sys
import time

from clock_observer import polling
from clock_observer.capture import capture, encode, read, sha, write_once, writer_hashes
from clock_observer.model import NS, Observation
from clock_observer.polling import MARGIN, POLICIES, Schedule
from verification import native_trial as b2
from verification import transition_trial as b3

VERSION = "wht/cost-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs/EXPERIMENT-B4.md"
SECONDS = 15
WARM = 5
MAX_EVENTS = 4000


def design() -> dict:
    blocks: list[dict] = []
    for shift in (0, 3, 1, 4, 2, 5):
        for label, delta in (("idle", 0), ("loaded", 3)):
            names = [POLICIES[(i + shift + delta) % 6] for i in (0, 1, 5, 2, 4, 3)]
            blocks.append(dict(index=len(blocks) + 1, label=label, order=names))
    return dict(
        schema=VERSION,
        plan_sha256=sha(PLAN.read_bytes()),
        seconds=SECONDS,
        warm_s=WARM,
        groups_hz=4,
        reads=7,
        writer=writer_hashes(),
        blocks=blocks,
        sources={
            p.name: sha(p.read_bytes())
            for p in map(Path, (__file__, polling.__file__, b2.__file__, b3.__file__))
        },
    )


class Cycles:
    """Read only this collector's aggregate user and kernel cycle count."""

    def __init__(self) -> None:
        kernel = ct.WinDLL("kernel32.dll", use_last_error=True)
        current = kernel.GetCurrentProcess
        current.argtypes = []
        current.restype = ct.c_void_p
        self.handle = current()
        self.query = kernel.QueryProcessCycleTime
        self.query.argtypes = [ct.c_void_p, ct.POINTER(ct.c_uint64)]
        self.query.restype = ct.c_int

    def __call__(self) -> int:
        value = ct.c_uint64()
        if not self.query(self.handle, ct.byref(value)):
            raise OSError("cycle counter unavailable")
        return value.value


class Timed(b2.OnAC):
    """Return to the native schedule first. Keep auxiliary evidence in memory until closure."""

    def __init__(self, policy: str) -> None:
        super().__init__()
        self.schedule = Schedule(policy)
        self.active = policy != "base"
        self.queries: list[b3.Query] = []
        self.waits: list[tuple[int, int, int, int]] = []

    def _query(self, guard: int | None = None) -> None:
        a, n, off = ct.c_uint64(), ct.c_uint64(), ct.c_int()
        before = self.now()
        ok = self._adjust(ct.byref(a), ct.byref(n), ct.byref(off))
        after = self.now()
        err = 0 if ok else (ct.get_last_error() or 1)
        if before > after or len(self.queries) >= MAX_EVENTS:
            raise ValueError("query chronology or limit")
        self.queries.append(b3.Query(before, after, a.value, n.value, bool(off.value), err, guard))
        self.schedule.observe(after, n.value, a.value, not (err or off.value))

    def sample(self, slot: int, count: int) -> Observation:
        if self.active:
            self._query(slot)
        row = super().sample(slot, count)
        if self.active:
            self.schedule.observe(row.available, row.nominal, row.adjusted, not (row.disabled or row.error))
        return row

    def sleep(self, delay_ns: int) -> None:
        initial = self.now()
        wall = initial + delay_ns
        while True:
            target = self.schedule.target(wall)
            before = self.now()
            if before < initial or len(self.waits) >= MAX_EVENTS:
                raise ValueError("wait chronology or limit")
            if before < target:
                super().sleep(target - before)
                end = self.now()
                if end < before:
                    raise ValueError("reversed wait")
                self.waits.append((before, target, end, wall))
            else:
                end = before
            if target == wall or end >= wall - MARGIN:
                return
            if end >= target:
                self._query()


def _snapshot(clock: Timed, cycles: Cycles) -> list[int]:
    start = clock.now()
    cpu = time.process_time_ns()
    counter = cycles()
    return [start, cpu, counter, clock.now()]


def _arm(path: Path, label: str, policy: str) -> dict:
    path.mkdir(exist_ok=False)
    clock = Timed(policy)
    cycles = Cycles()
    if clock.power() != "ac":
        raise b2.Hold("AC required")
    start = _snapshot(clock, cycles)
    stats = capture(path / "local", clock, seconds=SECONDS, reads=7, period_ms=250, label=label)
    stop = _snapshot(clock, cycles)
    data = encode(dict(queries=[asdict(q) for q in clock.queries], waits=clock.waits))
    write_once(path / "timing.json", data)
    saved = _snapshot(clock, cycles)
    if any(not a[j] <= b[j] for a, b in ((start, stop), (stop, saved)) for j in range(4)):
        raise ValueError("accounting counter reversal")
    if (path / "timing.json").read_bytes() != data or read(path / "local").complete["summary"] != stats:
        raise ValueError("recording changed")
    return dict(
        policy=policy,
        start=start,
        stop=stop,
        saved=saved,
        timing_sha256=sha(data),
        native_sha256=sha((path / "local" / "complete.json").read_bytes()),
    )


def _block(folder: Path, spec: dict) -> dict:
    folder.mkdir(exist_ok=False)
    clock = b2.OnAC()

    def observe() -> dict:
        begin = clock.now()
        while (left := begin + WARM * NS - clock.now()) > 0:
            if clock.power() != "ac":
                raise b2.Hold("AC required")
            time.sleep(min(0.25, left / NS))
        arms = [_arm(folder / name, spec["label"], name) for name in spec["order"]]
        return dict(index=spec["index"], begin_ns=begin, end_ns=clock.now(), arms=arms)

    if spec["label"] == "idle":
        return dict(observe(), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=b2._worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("worker failed to start")
        receipt = observe()
        parent.send("stop")
        if not parent.poll(5):
            raise b2.Hold("missing worker receipt")
        status = parent.recv()
        worker.join(5)
        if (
            worker.exitcode != 0
            or status["reason"] != "finished"
            or not status["start_ns"] <= receipt["begin_ns"] < receipt["end_ns"] <= status["end_ns"]
            or status["end_ns"] - status["start_ns"] > b2.WORKER_LIMIT * NS
            or status["cpu_ns"] <= 0
            or status["batches"] <= 0
        ):
            raise b2.Hold("incomplete worker coverage")
        return dict(receipt, worker=status)
    finally:
        parent.close()
        worker.join(2)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
        if worker.is_alive():
            raise b2.Hold("owned worker did not exit")
        worker.close()


def collect(folder: Path) -> None:
    if b2.OnAC().power() != "ac":
        raise b2.Hold("AC required")
    Cycles()()
    spec = design()
    folder.mkdir(exist_ok=False)
    plan = encode(spec)
    write_once(folder / "trial.json", plan)
    seals = []
    for block in spec["blocks"]:
        name = f"block-{block['index']:02}"
        path = folder / name
        raw = encode(_block(path, block))
        write_once(path / "receipt.json", raw)
        seals.append(sha(raw))
        sys.stdout.write(f"{name} complete\n")
        sys.stdout.flush()
    if encode(design()) != plan or (folder / "trial.json").read_bytes() != plan:
        raise ValueError("protocol or sources changed")
    write_once(folder / "complete.json", encode(dict(schema=VERSION, trial_sha256=sha(plan), receipts=seals)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute", action="store_true", required=True, help="run 12 blocks with six controlled CPU workers"
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="new private folder under an existing directory"
    )
    args = parser.parse_args()
    try:
        collect(args.output)
    except (b2.Hold, KeyboardInterrupt) as exc:
        logging.warning("Hold or interruption (%s). Preserve partial evidence.", type(exc).__name__)
        return 3
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OSError,
        ArithmeticError,
        RuntimeError,
        EOFError,
    ) as exc:
        logging.error(
            "Trial failed (%s). Check API support, a fresh path and worker evidence.", type(exc).__name__
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
