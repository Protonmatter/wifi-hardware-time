"""B5.1 local field trial. Only --execute starts Windows collection and bounded CPU work."""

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
from clock_observer.model import NS, Observation
from verification import native_trial as b2, transition_trial as b3, cost_trial as b4

VERSION = "wht/budget-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B5.md"
POLICIES = ("adaptive", "budget", "ms5")
SECONDS = 60
WARM = 5


def design() -> dict:
    runs: list[dict] = []
    for i in range(3):
        order = POLICIES[i:] + POLICIES[:i]
        for label, seq in (("idle", order), ("loaded", order[::-1])):
            for pos, mode in enumerate(seq, 1):
                runs.append(
                    dict(
                        index=len(runs) + 1,
                        block=i * 2 + 1 + int(label == "loaded"),
                        position=pos,
                        label=label,
                        mode=mode,
                    )
                )
    return dict(
        schema=VERSION,
        plan_sha256=sha(PLAN.read_bytes()),
        writer=writer_hashes(),
        seconds=SECONDS,
        warm_s=WARM,
        reads=7,
        period_ms=250,
        limit_ns=budget.BUDGET_NS,
        rate_ppm=budget.RATE_PPM,
        allowance_ns=budget.ALLOW_NS,
        reserve_ns=budget.RESERVE_NS,
        sources={
            p.name: sha(p.read_bytes())
            for p in map(
                Path, (__file__, budget.__file__, polling.__file__, b2.__file__, b3.__file__, b4.__file__)
            )
        },
        runs=runs,
    )


class Clock(b3.Observed):
    """Share the B3 query and native readers. Choose the next wait using past returns only."""

    def __init__(self, mode: str) -> None:
        super().__init__()
        if mode not in POLICIES:
            raise ValueError("invalid mode")
        self.state = budget.Budget() if mode == "budget" else polling.Schedule(mode)
        self.waits: list[tuple[int, int, int, int]] = []

    def _update(self, q: b3.Query, row: Observation | None = None) -> None:
        if isinstance(self.state, budget.Budget):
            self.state.observe(q, row)
        else:
            self.state.observe(q.available, q.nominal, q.adjusted, not (q.disabled or q.error))
        if self.state.due is None:
            raise ValueError("no rate deadline")
        self.due = self.state.due

    def _query(self, guard: int | None = None) -> None:
        super()._query(guard)
        self._update(self.extra[-1])

    def sample(self, slot: int, count: int) -> Observation:
        r = super().sample(slot, count)
        self._update(b3.Query(r.begin, r.available, r.adjusted, r.nominal, r.disabled, r.error), r)
        return r

    def sleep(self, delay_ns: int) -> None:
        start = self.now()
        wall = start + delay_ns
        while True:
            due = self.due if self.due < wall - polling.MARGIN else wall
            before = self.now()
            if before < start or len(self.waits) >= 14_000:
                raise ValueError("wait clock or limit")
            end = before
            if before < due:
                time.sleep((due - before) / NS)
                end = self.now()
                if end < before:
                    raise ValueError("counter reversed")
                self.waits.append((before, due, end, wall))
            if due == wall or end >= wall - polling.MARGIN:
                return
            if end >= due:
                self._query()


def _measure(path: Path, spec: dict) -> dict:
    clock = Clock(spec["mode"])
    cycles = b4.Cycles()
    begin = clock.now()
    while (remaining := begin + WARM * NS - clock.now()) > 0:
        if clock.power() != "ac":
            raise b2.Hold("lost AC")
        time.sleep(min(0.25, remaining / NS))

    def stamp() -> list[int]:
        return [clock.now(), time.process_time_ns(), cycles(), clock.now()]

    start = stamp()
    stats = capture(path / "local", clock, seconds=SECONDS, period_ms=250, reads=7, label=spec["label"])
    stop = stamp()
    timing = encode(dict(queries=[asdict(q) for q in clock.extra], waits=clock.waits))
    write_once(path / "timing.json", timing)
    saved = stamp()
    if any(x[j] > y[j] for x, y in ((start, stop), (stop, saved)) for j in range(4)):
        raise ValueError("accounting reversal")
    if (path / "timing.json").read_bytes() != timing or read(path / "local").complete["summary"] != stats:
        raise ValueError("capture replay differs")
    return dict(
        index=spec["index"],
        mode=spec["mode"],
        begin_ns=begin,
        start=start,
        stop=stop,
        saved=saved,
        timing_sha256=sha(timing),
        native_sha256=sha((path / "local" / "complete.json").read_bytes()),
    )


def _run(folder: Path, spec: dict) -> dict:
    folder.mkdir(exist_ok=False)
    if spec["label"] == "idle":
        return dict(_measure(folder, spec), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=b2._worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("worker not ready")
        receipt = _measure(folder, spec)
        parent.send("stop")
        if not parent.poll(5):
            raise b2.Hold("worker did not respond")
        status = parent.recv()
        worker.join(5)
        if (
            worker.exitcode != 0
            or status["reason"] != "finished"
            or status["cpu_ns"] <= 0
            or status["batches"] <= 0
            or not status["start_ns"] <= receipt["begin_ns"] < receipt["saved"][3] <= status["end_ns"]
            or status["end_ns"] - status["start_ns"] > b2.WORKER_LIMIT * NS
        ):
            raise b2.Hold("invalid worker coverage")
        return dict(receipt, worker=status)
    finally:
        parent.close()
        worker.join(2)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
        if worker.is_alive():
            raise b2.Hold("owned worker did not stop")
        worker.close()


def collect(folder: Path) -> None:
    if b2.OnAC().power() != "ac":
        raise b2.Hold("AC required")
    b4.Cycles()()
    spec = design()
    folder.mkdir(exist_ok=False)
    plan = encode(spec)
    write_once(folder / "trial.json", plan)
    receipts = []
    for item in spec["runs"]:
        path = folder / f"run-{item['index']:02}"
        raw = encode(_run(path, item))
        write_once(path / "receipt.json", raw)
        receipts.append(sha(raw))
        sys.stdout.write(f"{path.name} complete\n")
        sys.stdout.flush()
    if plan != encode(design()) or plan != (folder / "trial.json").read_bytes():
        raise ValueError("trial design or sources changed")
    write_once(
        folder / "complete.json", encode(dict(schema=VERSION, trial_sha256=sha(plan), receipts=receipts))
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute", action="store_true", required=True, help="run 18 local minutes plus preconditioning"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="fresh private directory under an existing parent"
    )
    args = parser.parse_args()
    try:
        collect(args.output)
    except (b2.Hold, KeyboardInterrupt) as exc:
        logging.warning("Trial held or interrupted (%s). Retain incomplete evidence.", type(exc).__name__)
        return 3
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        ArithmeticError,
        OSError,
        EOFError,
        RuntimeError,
    ) as exc:
        logging.error(
            "Trial failed (%s). Verify output path, supported APIs and worker status.", type(exc).__name__
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
