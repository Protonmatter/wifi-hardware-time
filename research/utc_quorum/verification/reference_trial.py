"""B13.3 opt-in local-only trial. Real Windows events with a generated application clock."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import logging
from multiprocessing.process import BaseProcess
from pathlib import Path
import sys
import uuid

from clock_observer import application as app
from clock_observer.capture import Windows, encode, sha, write_once, writer_hashes
from clock_observer.consumer_report import ERRORS
from clock_observer.model import NS
from clock_observer.provider_report import worker
from utc_quorum import estimate, quorum
from verification import (
    application_fixture as sim,
    native_application_trial as b13,
    provider_trial as load,
)
from verification.native_trial import Hold

VERSION = "wht/reference-events-v1"
PLAN = Path(__file__).resolve().parents[1] / "docs" / "EXPERIMENT-B13.3.md"
LABELS = ("desktop", "loaded", "recovery")
STEP = NS // 4
FIRST = NS // 10
SLOTS = 260
HZ = 10**7
KEYS = ("run", "boot", "epoch", "hz", "layer")


def design(identity: str) -> dict:
    app.require(
        len(identity) == 32 and all(k in "0123456789abcdef" for k in identity),
        "trial identity",
    )
    pins = [
        __file__,
        app.__file__,
        sim.__file__,
        b13.__file__,
        load.__file__,
        quorum.__file__,
        estimate.__file__,
    ]
    return dict(
        schema=VERSION,
        kind="local",
        run=identity,
        hz=HZ,
        period_ns=STEP,
        first_ns=FIRST,
        slots=SLOTS,
        labels=LABELS,
        reads=1,
        missing_update=6,
        policy_sha256=sha(PLAN.read_bytes()),
        writer=writer_hashes(),
        sources={p.name: sha(p.read_bytes()) for p in map(Path, pins)},
    )


def plan(identity: str, epoch: int, start: int) -> dict:
    return dict(
        schema=VERSION,
        kind="local",
        run=identity,
        boot="local-unattested",
        epoch=epoch,
        hz=HZ,
        layer="qpc-wall-bracket",
        path="generated",
        label=LABELS[epoch - 1],
        start=start,
        slots=SLOTS,
        roster=sim.ROSTER,
        roles=dict(
            voters=list(sim.ROSTER),
            rate=list(sim.ROSTER),
            tuning=["fixed-protocol"],
            controller=["observed-windows"],
        ),
        calibration_sha256=None,
    )


def domain(p: dict) -> app.Domain:
    return app.Domain(
        p["run"],
        p["boot"],
        p["epoch"],
        p["hz"],
        "external" if p["kind"] == "external" else "synthetic",
    )


def event(p: dict, slot: int, a: int, b: int) -> dict:
    return {**{k: p[k] for k in KEYS}, "id": f"event-{slot}", "lo": a, "hi": b}


def period(
    clock: Windows, identity: str, epoch: int, child: BaseProcess | None = None
) -> dict:
    if clock.hz != HZ or clock.power() != "ac":
        raise Hold("10 MHz and reported AC required")
    start = clock.now() + NS // 2
    p = plan(identity, epoch, start)
    key = domain(p)
    engine = app.Clock(key, sim.ROSTER)
    board = app.Board(key)
    updates = []
    events: list[dict | None] = []

    def wait(at: int) -> None:
        while (remaining := at - clock.now()) > 0:
            if child is not None and not child.is_alive():
                raise Hold("load stopped")
            clock.sleep(min(remaining, NS // 8))

    def update(j: int) -> None:
        cut = start + j * sim.INTERVAL
        k = j + sim.WARM
        rows = sim.packets(k, cut) if j != 6 else ()
        state = engine.advance(key, k, cut, rows)
        pub = board.publish(state, clock.now) if j >= 0 else None
        updates.append(
            dict(
                index=k,
                cut=cut,
                rows=[asdict(x) for x in rows],
                published=pub.published if pub else None,
                visible=board.visible if pub else None,
            )
        )

    try:
        for j in range(-sim.WARM, 0):
            update(j)
        for slot in range(SLOTS):
            due = start + slot * STEP
            if slot % 20 == 0:
                wait(due)
                if clock.now() >= due + FIRST:
                    raise Hold("late publication")
                update(slot // 20)
            wait(due + FIRST)
            if clock.now() >= due + STEP:
                events.append(None)
                continue
            sample = clock.sample(slot, 1)
            if sample.power != "ac":
                raise Hold("power coverage lost")
            a, b, _ = sample.best
            raw = b13.timed(board, key, a, clock.now)
            events.append(
                dict(
                    event=event(p, slot, a, b),
                    windows=asdict(sample),
                    caller=b13.record("python", raw),
                    station=None,
                )
            )
        wait(start + SLOTS * STEP)
        end = clock.now()
        if clock.power() != "ac" or end - start > 70 * NS:
            raise Hold("period incomplete")
        return dict(plan=p, updates=updates, events=events, end=end)
    finally:
        board.revoke()


def collect(folder: Path) -> None:
    clock = Windows()
    if clock.power() != "ac":
        raise Hold("reported AC required")
    folder.mkdir(exist_ok=False)
    identity = uuid.uuid4().hex
    header = encode(design(identity))
    write_once(folder / "trial.json", header)
    receipts = []
    for epoch, label in enumerate(LABELS, 1):
        if label == "loaded":
            with b13.child(load._worker) as (process, status):
                rec = period(clock, identity, epoch, process)
            job = worker(
                dict(
                    label="loaded",
                    worker=status,
                    start=rec["plan"]["start"],
                    end=rec["end"],
                )
            )
            if job[0] >= job[1]:
                raise Hold("invalid worker coverage")
            task = status
        else:
            rec = period(clock, identity, epoch)
            task = None
        raw = encode(rec)
        target = folder / f"period-{epoch}.json"
        write_once(target, raw)
        if target.read_bytes() != raw:
            raise ValueError("changed period")
        receipts.append(dict(sha256=sha(raw), worker=task))
        sys.stdout.write(f"{label} complete\n")
        sys.stdout.flush()
    if header != (folder / "trial.json").read_bytes() or header != encode(
        design(identity)
    ):
        raise ValueError("plan or sources changed")
    write_once(
        folder / "complete.json",
        encode(dict(schema=VERSION, trial_sha256=sha(header), periods=receipts)),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute",
        required=True,
        action="store_true",
        help="Three 65 s periods with temporary CPU load in the middle",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New private directory in an existing parent",
    )
    args = parser.parse_args()
    try:
        collect(args.output)
        return 0
    except (KeyboardInterrupt, Hold) as exc:
        logging.warning(
            "Local test held (%s). Keep incomplete data separate.",
            str(exc) or "interrupted",
        )
        return 3
    except (*ERRORS, RuntimeError, EOFError) as exc:
        logging.error(
            "Local test refused (%s). Check Windows, storage and fresh destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
