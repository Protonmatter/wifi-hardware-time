"""B13.1 opt-in Windows caller trial using the B12 writer and generated events."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import hashlib
import logging
import multiprocessing as mp
from multiprocessing.process import BaseProcess
from pathlib import Path
import subprocess
import sys
import threading
from types import ModuleType
import uuid

from clock_observer import application as app
from clock_observer.capture import Windows, encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.model import NS
from clock_observer.provider_report import worker
from verification import (
    application_fixture as fixture,
    application_trial as ref,
    native_application as native,
    native_trial as b2,
    power_watch,
    provider_trial as b10,
)

VERSION = "wht/native-application-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B13.1.md"
Reader = app.Board | native.Reader
Timed = tuple[int, int, int, str, app.Reply]


def order(index: int, cycle: int, phase: int) -> tuple[str, str]:
    side = ref.first(index, cycle, phase)

    def rank(j: int) -> bytes:
        return hashlib.sha256(f"B13.1|{index}|{phase}|{j}".encode()).digest()

    group = [j for j in range(ref.CYCLES) if ref.first(index, j, phase) == side]
    early = sorted(group, key=rank)[: len(group) // 2]
    return ("native", "python") if cycle in early else ("python", "native")


def design(identity: str, build: dict) -> dict:
    protocol = ref.design(identity)
    schedule = [
        [order(item["index"], j, p) for j in range(ref.CYCLES) for p in ref.PHASES]
        for item in protocol["runs"]
    ]
    return dict(
        schema=VERSION,
        reference=protocol,
        build=build,
        plan_sha256=sha(PLAN.read_bytes()),
        sources={
            p.name: sha(p.read_bytes()) for p in map(Path, (__file__, native.__file__))
        },
        order_sha256=sha(encode(schedule)),
    )


def timed(reader: Reader, key: app.Domain, event: int, now: Callable[[], int]) -> Timed:
    """Both external stamps enclose the real return, including Python objects."""
    begin = now()
    reply = reader.lookup(key, event)
    returned = now()
    check = reader.validate(reply, returned)
    validated = now()
    if check == "ok":
        if reply.publication is None or reply.value is None:
            raise ValueError("release without a value")
        if validated >= reply.publication.snapshot.expiry:
            check = "expired"
    return begin, returned, validated, check, reply


def record(lane: str, args: Timed) -> dict:
    begin, returned, validated, check, r = args
    pub = r.publication
    v = r.value
    return dict(
        lane=lane,
        begin=begin,
        returned=returned,
        validated=validated,
        check=check,
        state=r.status,
        generation=pub.snapshot.generation if pub else None,
        utc=v.utc if v else None,
        radius=v.radius if v else None,
        guard=v.guard if v else None,
        offset=v.offset if v else None,
        pieces=v.pieces if v else None,
    )


def pair(
    readers: dict[str, Reader],
    key: app.Domain,
    clock: Windows,
    side: str,
    lanes: tuple[str, str],
) -> dict:
    now = clock.now

    def wall() -> list[int]:
        return [now(), clock.wall(), now()]

    event = now()
    windows = wall() if side == "windows" else []
    a, b = lanes
    first = timed(readers[a], key, event, now)
    second = timed(readers[b], key, event, now)
    if not windows:
        windows = wall()
    return dict(
        event=event,
        windows=windows,
        first=side,
        readers=[record(a, first), record(b, second)],
    )


@contextmanager
def child(target: Callable, args: tuple = ()) -> Iterator[tuple[BaseProcess, dict]]:
    """Bound the lifetime of the existing passive observer or B10 load worker."""
    ctx = mp.get_context("spawn")
    parent, endpoint = ctx.Pipe()
    proc = ctx.Process(target=target, args=(*args, endpoint), daemon=True)
    proc.start()
    endpoint.close()
    status: dict = {}
    try:
        if not parent.poll(5) or parent.recv() != "ready":
            raise b2.Hold("owned process unavailable")
        yield proc, status
        parent.send("stop")
        if target is b10._worker:
            if not parent.poll(5):
                raise b2.Hold("no load receipt")
            status.update(parent.recv())
        proc.join(5)
        if proc.exitcode != 0:
            raise b2.Hold("owned process failed")
    finally:
        parent.close()
        proc.join(2)
        if proc.is_alive():
            proc.terminate()
            proc.join(3)
        if proc.is_alive():
            raise b2.Hold("owned process still alive")
        proc.close()


def capture(
    path: Path,
    item: dict,
    lib: ModuleType,
    observer: BaseProcess,
    load: BaseProcess | None,
) -> dict:
    clock = Windows()
    if clock.hz != 10**7:
        raise b2.Hold("10 MHz host required")
    now = clock.now
    start = now() + NS // 2
    engine = ref.warm(item, start)
    board = app.Board(engine.domain)
    readers: dict[str, Reader] = {"python": board, "native": native.Reader(board, lib)}
    updates: list[dict] = []
    calls: list[dict] = []
    stop = threading.Event()
    faults: list[BaseException] = []

    def wait_until(due: int, check: bool) -> None:
        while not stop.is_set():
            if check and (
                not observer.is_alive() or (load is not None and not load.is_alive())
            ):
                raise b2.Hold("lost process coverage")
            remaining = due - now()
            if remaining <= 0:
                return
            stop.wait(min(remaining / NS, 0.125))

    def publish() -> None:
        try:
            for j in range(ref.CYCLES):
                cut = start + j * ref.STEP
                wait_until(cut, False)
                if stop.is_set():
                    return
                before = now()
                if not cut <= before < cut + ref.STEP or clock.power() != "ac":
                    raise b2.Hold("power or publication gap")
                i = j + fixture.WARM
                state = engine.advance(engine.domain, i, cut, fixture.packets(i, cut))
                pub = board.publish(state, now)
                updates.append(
                    dict(
                        index=j,
                        start=before,
                        published=pub.published,
                        visible=board.visible,
                        after=now(),
                        generation=state.generation,
                        status=state.state,
                        expiry=state.expiry,
                    )
                )
        except BaseException as exc:
            board.revoke()
            faults.append(exc)
            stop.set()

    def save(name: str, rows: list[dict]) -> str:
        data = b"".join(encode(row) for row in rows)
        target = path / f"{name}.jsonl"
        write_once(target, data)
        if target.read_bytes() != data:
            raise OSError("changed trial stream")
        return sha(data)

    thread = threading.Thread(target=publish, name="B13-synthetic-publisher")
    thread.start()
    try:
        try:
            for j in range(ref.CYCLES):
                cut = start + j * ref.STEP
                for i, phase in enumerate(ref.PHASES):
                    side = ref.first(item["index"], j, phase)
                    lanes = order(item["index"], j, phase)
                    until = cut + (
                        ref.PHASES[i + 1] * 10**6
                        if i + 1 < len(ref.PHASES)
                        else ref.STEP
                    )
                    wait_until(cut + phase * 10**6, True)
                    if stop.is_set():
                        break
                    obs = (
                        None
                        if now() >= until
                        else pair(readers, engine.domain, clock, side, lanes)
                    )
                    calls.append(dict(cycle=j, phase=phase, observation=obs))
                if stop.is_set():
                    break
            wait_until(start + ref.CYCLES * ref.STEP, True)
        finally:
            stop.set()
            thread.join()
            board.revoke()
        if faults:
            raise faults[0]
        end = now()
        if (
            len(updates) != ref.CYCLES
            or len(calls) != ref.CYCLES * len(ref.PHASES)
            or clock.power() != "ac"
            or end - start > ref.LIMIT * NS
        ):
            raise b2.Hold("incomplete trial period")
    except BaseException:
        save("partial-updates", updates)
        save("partial-calls", calls)
        raise
    return dict(
        **item,
        start=start,
        end=end,
        updates=save("updates", updates),
        calls=save("calls", calls),
    )


def collect(folder: Path) -> None:
    if b2.OnAC().power() != "ac":
        raise b2.Hold("AC required")
    folder.mkdir(exist_ok=False)
    lib, build = native.build(folder / "native")
    identity = uuid.uuid4().hex
    plan = design(identity, build)
    header = encode(plan)
    write_once(folder / "trial.json", header)
    watch = folder / "power"
    receipts = []
    with child(power_watch.child, (watch, ref.MAX_WATCH, sha(header))) as (observer, _):
        for item in plan["reference"]["runs"]:
            path = folder / f"run-{item['index']:02}"
            path.mkdir()
            if item["label"] == "loaded":
                with child(b10._worker) as (load, status):
                    receipt = capture(path, item, lib, observer, load)
                receipt["worker"] = status
            else:
                receipt = dict(capture(path, item, lib, observer, None), worker=None)
            worker(receipt)
            raw = encode(receipt)
            write_once(path / "receipt.json", raw)
            receipts.append(sha(raw))
            sys.stdout.write(f"{path.name} complete\n")
            sys.stdout.flush()
    meta, done, _ = power_watch.read(watch)
    if done["reason"] != "stop" or meta["trial_sha256"] != sha(header):
        raise b2.Hold("incomplete power witness")
    if (
        encode(design(identity, build)) != header
        or (folder / "trial.json").read_bytes() != header
        or native.digest() != build["source_sha256"]
        or sha((folder / "native" / native.IMAGE).read_bytes())
        != build["binary_sha256"]
    ):
        raise ValueError("source or build changed")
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
        required=True,
        action="store_true",
        help="Run four 120 s periods, two with bounded CPU load",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Fresh private directory below an existing parent",
    )
    args = parser.parse_args()
    try:
        collect(args.output)
        return 0
    except (KeyboardInterrupt, b2.Hold) as exc:
        logging.warning(
            "Trial held (%s). Keep partial files separate.", str(exc) or "interrupted"
        )
        return 3
    except (
        *ERRORS,
        RuntimeError,
        ImportError,
        EOFError,
        subprocess.SubprocessError,
    ) as exc:
        logging.error(
            "B13.1 refused (%s). Check AC, output, matching Python headers and MSVC.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
