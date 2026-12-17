"""B2.1 native 4/10 Hz field runner. Only --execute starts a bounded local workload."""

from __future__ import annotations

import argparse
import hashlib
import logging
import multiprocessing as mp
from multiprocessing.connection import Connection
from pathlib import Path
import sys
import time

from clock_observer.capture import Windows, capture, encode, read, sha, write_once, writer_hashes
from clock_observer.model import NS, Observation

VERSION = "wht/native-trial-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B2.md"
FIRST_HZ = (4, 10, 10, 4, 10, 4, 4, 10)
SECONDS = 60
WORKER_LIMIT = 135


def design() -> dict:
    return dict(
        schema=VERSION,
        plan_sha256=sha(PLAN.read_bytes()),
        runner_sha256=sha(Path(__file__).read_bytes()),
        writer=writer_hashes(),
        seconds=SECONDS,
        reads=7,
        worker_limit_s=WORKER_LIMIT,
        pairs=[
            dict(index=i, label="loaded" if i % 2 == 0 else "idle", rates=[hz, 14 - hz])
            for i, hz in enumerate(FIRST_HZ, 1)
        ],
    )


class Hold(RuntimeError):
    """AC or workload requirements are unestablished."""


class OnAC(Windows):
    def sample(self, slot: int, count: int) -> Observation:
        sample = super().sample(slot, count)
        if sample.power != "ac":
            raise Hold("AC power lost or unavailable")
        return sample


def _worker(channel: Connection) -> None:
    """Exit on request, lost parent, power change or independent monotonic deadline."""
    from utc_quorum.conditions import power_source
    from utc_quorum.exchange import qpc_ns

    block = bytes(64 * 1024)
    parent = mp.parent_process()
    deadline = time.monotonic() + WORKER_LIMIT
    start = qpc_ns()
    cpu = time.process_time_ns()
    batches = 0
    reason = "deadline"
    try:
        if power_source() != "ac":
            return
        channel.send("ready")
        while time.monotonic() < deadline:
            if parent is None or not parent.is_alive():
                return
            if power_source() != "ac":
                reason = "power"
                break
            if channel.poll():
                reason = "finished" if channel.recv() == "stop" else "aborted"
                break
            for _ in range(512):
                hashlib.sha256(block).digest()
            batches += 1
        channel.send(
            dict(
                start_ns=start,
                end_ns=qpc_ns(),
                cpu_ns=time.process_time_ns() - cpu,
                batches=batches,
                reason=reason,
            )
        )
    finally:
        channel.close()


def _arm(folder: Path, hz: int, label: str) -> dict:
    source = OnAC()
    if source.power() != "ac":
        raise Hold("AC power required")
    begin = source.now()
    cpu = time.process_time_ns()
    stats = capture(folder, source, seconds=SECONDS, reads=7, period_ms=1000 // hz, label=label)
    cost = time.process_time_ns() - cpu
    end = source.now()
    record = read(folder)
    if record.complete["summary"] != stats:
        raise ValueError("capture replay differs")
    return dict(
        hz=hz,
        begin_ns=begin,
        end_ns=end,
        cpu_ns=cost,
        completion_sha256=sha((folder / "complete.json").read_bytes()),
    )


def _pair(folder: Path, spec: dict) -> dict:
    folder.mkdir(exist_ok=False)

    def observe() -> list[dict]:
        return [_arm(folder / f"{hz}hz", hz, spec["label"]) for hz in spec["rates"]]

    if spec["label"] == "idle":
        return dict(index=spec["index"], arms=observe(), worker=None)

    ctx = mp.get_context("spawn")
    pipe, child = ctx.Pipe()
    worker = ctx.Process(target=_worker, args=(child,), daemon=True)
    worker.start()
    child.close()
    try:
        if not pipe.poll(5) or pipe.recv() != "ready":
            raise Hold("worker failed to start")
        arms = observe()
        pipe.send("stop")
        if not pipe.poll(5):
            raise Hold("missing worker completion")
        receipt = pipe.recv()
        worker.join(5)
        if (
            worker.exitcode != 0
            or receipt["reason"] != "finished"
            or not receipt["start_ns"] <= arms[0]["begin_ns"] < arms[-1]["end_ns"] <= receipt["end_ns"]
            or receipt["cpu_ns"] <= 0
            or receipt["batches"] <= 0
            or receipt["end_ns"] - receipt["start_ns"] > WORKER_LIMIT * NS
        ):
            raise Hold("invalid worker overlap")
        return dict(index=spec["index"], arms=arms, worker=receipt)
    finally:
        pipe.close()
        worker.join(2)
        if worker.is_alive():
            worker.terminate()
            worker.join(3)
        if worker.is_alive():
            raise Hold("owned worker failed to exit")
        worker.close()


def collect(folder: Path) -> None:
    """Never append to, resume, or overwrite a recording."""
    if OnAC().power() != "ac":
        raise Hold("AC power required")
    spec = design()
    folder.mkdir(exist_ok=False)
    plan = encode(spec)
    write_once(folder / "trial.json", plan)
    receipts = []
    for pair in spec["pairs"]:
        name = f"pair-{pair['index']:02}"
        receipt = encode(_pair(folder / name, pair))
        write_once(folder / name / "receipt.json", receipt)
        receipts.append(sha(receipt))
        sys.stdout.write(f"{name} complete\n")
        sys.stdout.flush()
    if spec != design() or (folder / "trial.json").read_bytes() != plan:
        raise ValueError("design or writer changed during collection")
    write_once(
        folder / "complete.json",
        encode(dict(schema=VERSION, trial_sha256=sha(plan), receipt_sha256=receipts)),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True, help="run 16 minutes on AC")
    parser.add_argument("--output", type=Path, required=True, help="new private folder, parent must exist")
    args = parser.parse_args()
    try:
        collect(args.output)
    except (Hold, KeyboardInterrupt) as exc:
        logging.warning("Trial held or interrupted (%s). Retain incomplete evidence.", type(exc).__name__)
        return 3
    except FileExistsError:
        logging.error("Choose a new private output directory.")
        return 2
    except (
        OSError,
        EOFError,
        TypeError,
        ValueError,
        KeyError,
        ArithmeticError,
        AttributeError,
        RuntimeError,
    ) as exc:
        logging.error("Native trial failed (%s). Retain incomplete evidence.", type(exc).__name__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
