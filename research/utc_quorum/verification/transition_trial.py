"""B3.1 local Windows adjustment observations. Requires explicit execution on AC."""

from __future__ import annotations

import argparse
import ctypes as ct
from dataclasses import asdict, dataclass
from fractions import Fraction
import logging
import multiprocessing as mp
from pathlib import Path
import sys
import time

from clock_observer.capture import capture, encode, read, sha, write_once, writer_hashes
from clock_observer.model import NS, Observation
from verification import native_trial as b2

VERSION = "wht/transition-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B3.md"
POLL_NS = 5_000_000
SECONDS = 60
WARM = (0, 20, 20, 0, 20, 0, 0, 20)


def design() -> dict:
    return dict(
        schema=VERSION,
        plan_sha256=sha(PLAN.read_bytes()),
        runner_sha256=sha(Path(__file__).read_bytes()),
        worker_source_sha256=sha(Path(b2.__file__).read_bytes()),
        writer=writer_hashes(),
        seconds=SECONDS,
        reads=7,
        period_ms=250,
        poll_ns=POLL_NS,
        runs=[dict(index=i, label="idle" if i % 2 else "loaded", warm_s=s) for i, s in enumerate(WARM, 1)],
    )


@dataclass(frozen=True)
class Query:
    begin: int
    available: int
    adjusted: int
    nominal: int
    disabled: bool
    error: int
    guard: int | None = None  # native slot for pre-read guards, otherwise a periodic query

    @property
    def rate(self) -> Fraction | None:
        if self.disabled or self.error or not self.nominal or not self.adjusted:
            return None
        return Fraction(self.nominal, self.adjusted)


class Observed(b2.OnAC):
    """The ordinary Windows observer with a separate query stream inside its waits."""

    def __init__(self) -> None:
        super().__init__()
        self.extra: list[Query] = []
        self.due = self.now() + POLL_NS

    def _query(self, guard: int | None = None) -> None:
        a, n, off = ct.c_uint64(), ct.c_uint64(), ct.c_int()
        before = self.now()
        ok = self._adjust(ct.byref(a), ct.byref(n), ct.byref(off))
        after = self.now()
        error = 0 if ok else (ct.get_last_error() or 1)
        if after < before or (self.extra and before < self.extra[-1].available):
            raise ValueError("counter reversed during query")
        if len(self.extra) >= 14_000:
            raise ValueError("query limit exceeded")
        self.extra.append(Query(before, after, a.value, n.value, bool(off.value), error, guard))
        self.due = after + POLL_NS

    def sample(self, slot: int, count: int) -> Observation:
        self._query(slot)
        sample = super().sample(slot, count)
        self.due = sample.available + POLL_NS
        return sample

    def sleep(self, delay_ns: int) -> None:
        start = self.now()
        stop = start + delay_ns
        while True:
            now = self.now()
            if now < start:
                raise ValueError("counter reversal")
            if now >= stop:
                return
            # Always give the scheduled native observation priority.
            if self.due >= stop - 500_000:
                super().sleep(stop - now)
                return
            if self.due > now:
                super().sleep(self.due - now)
            if self.now() < stop - 500_000:
                self._query()


def _observe(path: Path, spec: dict) -> dict:
    clock = Observed()
    begin = clock.now()
    deadline = begin + spec["warm_s"] * NS
    while (remaining := deadline - clock.now()) > 0:
        if clock.power() != "ac":
            raise b2.Hold("AC required")
        time.sleep(min(remaining / NS, 0.25))
    cpu = time.process_time_ns()
    stats = capture(path / "local", clock, seconds=SECONDS, reads=7, period_ms=250, label=spec["label"])
    cost = time.process_time_ns() - cpu
    if read(path / "local").complete["summary"] != stats:
        raise ValueError("v1 replay differs")
    data = b"".join(encode(asdict(q)) for q in clock.extra)
    write_once(path / "queries.jsonl", data)
    if (path / "queries.jsonl").read_bytes() != data:
        raise ValueError("query recording changed")
    return dict(
        index=spec["index"],
        begin_ns=begin,
        query_sha256=sha(data),
        queries=len(clock.extra),
        native_sha256=sha((path / "local" / "complete.json").read_bytes()),
        cpu_ns=cost,
    )


def _run(folder: Path, spec: dict) -> dict:
    folder.mkdir(exist_ok=False)
    if spec["label"] == "idle":
        return dict(_observe(folder, spec), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=b2._worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("worker not ready")
        receipt = _observe(folder, spec)
        end = Observed().now()
        parent.send("stop")
        if not parent.poll(5):
            raise b2.Hold("worker unresponsive")
        status = parent.recv()
        worker.join(5)
        if (
            worker.exitcode != 0
            or status["reason"] != "finished"
            or not status["start_ns"] <= receipt["begin_ns"] < end <= status["end_ns"]
            or status["end_ns"] - status["start_ns"] > b2.WORKER_LIMIT * NS
            or status["cpu_ns"] <= 0
            or status["batches"] <= 0
        ):
            raise b2.Hold("load did not cover observation")
        return dict(receipt, worker=status)
    finally:
        parent.close()
        worker.join(2)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
        if worker.is_alive():
            raise b2.Hold("owned worker failed to stop")
        worker.close()


def collect(folder: Path) -> None:
    if Observed().power() != "ac":
        raise b2.Hold("AC required")
    plan = design()
    folder.mkdir(exist_ok=False)
    data = encode(plan)
    write_once(folder / "trial.json", data)
    seals = []
    for spec in plan["runs"]:
        name = f"run-{spec['index']:02}"
        path = folder / name
        receipt = encode(_run(path, spec))
        write_once(path / "receipt.json", receipt)
        seals.append(sha(receipt))
        sys.stdout.write(f"{name} complete\n")
        sys.stdout.flush()
    if encode(design()) != data or (folder / "trial.json").read_bytes() != data:
        raise ValueError("trial sources changed")
    write_once(folder / "complete.json", encode(dict(schema=VERSION, trial_sha256=sha(data), receipts=seals)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute", required=True, action="store_true", help="eight local recordings, four bounded workers"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="new private folder under an existing parent"
    )
    args = parser.parse_args()
    try:
        collect(args.output)
    except (b2.Hold, KeyboardInterrupt) as exc:
        logging.warning("Trial held or interrupted (%s). Preserve incomplete evidence.", type(exc).__name__)
        return 3
    except (
        ValueError,
        TypeError,
        KeyError,
        ArithmeticError,
        RuntimeError,
        OSError,
        EOFError,
        AttributeError,
    ) as exc:
        logging.error(
            "Trial failed (%s). Check AC, local API availability and fresh destination.", type(exc).__name__
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
