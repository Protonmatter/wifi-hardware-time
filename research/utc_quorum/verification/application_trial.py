"""Opt-in B12 Windows latency trial with artificial clock inputs and no network."""

from __future__ import annotations
import argparse
import hashlib
import logging
import multiprocessing as mp
from multiprocessing.process import BaseProcess
from pathlib import Path
import sys
import threading
import time
import uuid

from clock_observer import application as app, power
from clock_observer.capture import Windows, encode, write_once, writer_hashes, sha
from clock_observer.model import NS
from verification import (
    native_trial as b2,
    provider_trial as b10,
    power_watch,
    application_fixture as fixture,
)
from utc_quorum import estimate, quorum

VERSION = "wht/application-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B12.md"
LIMIT = b10.LIMIT
MAX_WATCH = 600
CYCLES = 24
PHASES = (25, 250, 1000, 2000, 2200, 2500, 4000, 4900)
STEP = fixture.INTERVAL
MAX_LINE = 4096


def first(index: int, cycle: int, phase: int) -> str:
    def order(j: int) -> bytes:
        return hashlib.sha256(f"B12.1|{index}|{phase}|{j}".encode()).digest()

    early = sorted(range(CYCLES), key=order)[: CYCLES // 2]
    return "application" if cycle in early else "windows"


def design(identity: str) -> dict:
    if (
        not isinstance(identity, str)
        or len(identity) != 32
        or any(k not in "0123456789abcdef" for k in identity)
    ):
        raise ValueError("invalid trial ID")
    files = (
        __file__,
        fixture.__file__,
        app.__file__,
        power.__file__,
        power_watch.__file__,
        b2.__file__,
        b10.__file__,
        estimate.__file__,
        quorum.__file__,
    )
    jobs: list[dict] = [
        dict(index=i, label=label, identity=f"{identity}-{i}")
        for i, label in enumerate(("idle", "loaded", "loaded", "idle"), 1)
    ]
    order = [
        [first(job["index"], j, phase) for j in range(CYCLES) for phase in PHASES]
        for job in jobs
    ]
    return dict(
        schema=VERSION,
        trial_id=identity,
        kind="synthetic",
        provider=app.VERSION,
        qpc_hz=10**7,
        plan_sha256=sha(PLAN.read_bytes()),
        runs=jobs,
        phases_ms=PHASES,
        cycles=CYCLES,
        step_ns=STEP,
        warm_cohorts=fixture.WARM,
        watch_seconds=MAX_WATCH,
        worker_limit_s=LIMIT,
        writer=writer_hashes(),
        sources={p.name: sha(p.read_bytes()) for p in map(Path, files)},
        schedule_sha256=sha(encode(order)),
    )


def domain(item: dict) -> app.Domain:
    return app.Domain(item["identity"], "synthetic-boot", 1, 10**7, "synthetic")


def warm(item: dict, start: int) -> app.Clock:
    engine = app.Clock(domain(item), fixture.ROSTER)
    for j in range(fixture.WARM):
        cut = start - (fixture.WARM - j) * STEP
        engine.advance(engine.domain, j, cut, fixture.packets(j, cut))
    return engine


def read(board: app.Board, key: app.Domain, clock: Windows, order: str) -> dict:
    """Stamp entry and actual return in the caller. Keep the wall observation separate."""
    now = clock.now

    def windows() -> list[int]:
        before = now()
        value = clock.wall()
        return [before, value, now()]

    event = now()
    wall = windows() if order == "windows" else []
    begin = now()
    result = board.lookup(key, event)
    returned = now()
    check = board.validate(result, returned)
    validated = now()
    p = result.publication
    if check == "ok" and p is not None and validated >= p.snapshot.expiry:
        check = "expired"
    if not wall:
        wall = windows()
    value = result.value
    return dict(
        event=event,
        first=order,
        windows=wall,
        begin=begin,
        returned=returned,
        validated=validated,
        state=result.status,
        check=check,
        generation=p.snapshot.generation if p else None,
        utc=value.utc if value else None,
        radius=value.radius if value else None,
        guard=value.guard if value else None,
    )


def _measure(
    path: Path, item: dict, observer: BaseProcess, worker: BaseProcess | None
) -> dict:
    updates: list[dict] = []
    calls: list[dict] = []
    try:
        return _capture(path, item, observer, worker, updates, calls)
    except BaseException:
        # The publisher has stopped. Partial evidence never has a receipt.
        for key, rows in (("updates", updates), ("calls", calls)):
            write_once(
                path / f"partial-{key}.jsonl", b"".join(encode(row) for row in rows)
            )
        raise


def _capture(
    path: Path,
    item: dict,
    observer: BaseProcess,
    worker: BaseProcess | None,
    updates: list[dict],
    calls: list[dict],
) -> dict:
    clock = Windows()
    if clock.hz != 10**7:
        raise b2.Hold("10 MHz trial required")
    now = clock.now
    start = now() + NS // 2
    engine = warm(item, start)
    board = app.Board(engine.domain)
    stop = threading.Event()
    faults: list[BaseException] = []

    def wait_until(due: int) -> None:
        while not stop.is_set():
            left = due - now()
            if left <= 0:
                return
            if not observer.is_alive() or (
                worker is not None and not worker.is_alive()
            ):
                raise b2.Hold("owned child stopped")
            stop.wait(min(0.125, left / NS))

    def producer() -> None:
        try:
            for j in range(CYCLES):
                cut = start + j * STEP
                while not stop.is_set():
                    left = cut - now()
                    if left <= 0:
                        break
                    stop.wait(min(left / NS, 0.125))
                if stop.is_set():
                    break
                before = now()
                if before < cut or before >= cut + STEP or clock.power() != "ac":
                    raise b2.Hold("late publisher or AC unavailable")
                k = j + fixture.WARM
                state = engine.advance(engine.domain, k, cut, fixture.packets(k, cut))
                pub = board.publish(state, now)
                after = now()
                updates.append(
                    dict(
                        index=j,
                        start=before,
                        published=pub.published,
                        visible=board.visible,
                        after=after,
                        generation=state.generation,
                        status=state.state,
                        expiry=state.expiry,
                    )
                )
        except BaseException as exc:
            board.revoke()
            faults.append(exc)
            stop.set()

    thread = threading.Thread(target=producer, name="B12-virtual-source")
    thread.start()
    try:
        for j in range(CYCLES):
            for i, phase in enumerate(PHASES):
                due = start + j * STEP + phase * 10**6
                until = (
                    start
                    + j * STEP
                    + (PHASES[i + 1] * 10**6 if i + 1 < len(PHASES) else STEP)
                )
                order = first(item["index"], j, phase)
                wait_until(due)
                if stop.is_set():
                    break
                if now() >= until:
                    calls.append(dict(cycle=j, phase=phase, observation=None))
                    continue
                value = read(board, engine.domain, clock, order)
                calls.append(dict(cycle=j, phase=phase, observation=value))
            if stop.is_set():
                break
        wait_until(start + CYCLES * STEP)
    finally:
        stop.set()
        thread.join()
        board.revoke()
    if faults:
        raise faults[0]
    if (
        not observer.is_alive()
        or (worker is not None and not worker.is_alive())
        or clock.power() != "ac"
    ):
        raise b2.Hold("lost process or power coverage")
    end = now()
    if (
        len(updates) != CYCLES
        or len(calls) != CYCLES * len(PHASES)
        or end - start > LIMIT * NS
    ):
        raise b2.Hold("incomplete series")

    def save(name: str, records: list[dict]) -> str:
        lines = [encode(row) for row in records]
        if max(map(len, lines)) > MAX_LINE:
            raise ValueError("record too large")
        data = b"".join(lines)
        target = path / name
        write_once(target, data)
        if target.read_bytes() != data:
            raise ValueError("changed stream")
        return sha(data)

    return dict(
        **item,
        start=start,
        end=end,
        updates=save("updates.jsonl", updates),
        calls=save("calls.jsonl", calls),
    )


def _run(path: Path, item: dict, observer: BaseProcess) -> dict:
    path.mkdir(exist_ok=False)
    if item["label"] == "idle":
        return dict(_measure(path, item, observer, None), worker=None)
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    worker = ctx.Process(target=b10._worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("worker not ready")
        receipt = _measure(path, item, observer, worker)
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
            raw = encode(_run(path, item, observer))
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
        help="start four 120 s periods, passive status and two bounded load periods",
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
