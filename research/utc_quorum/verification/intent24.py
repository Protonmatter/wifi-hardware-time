"""B14.24A. Generated conditional commits. No device access or external effect."""

from __future__ import annotations

import argparse
import inspect
import logging
from pathlib import Path
import subprocess
import time

from clock_observer import (
    capture,
    commit23,
    intent24 as ref,
    consumer_report,
    station_handoff,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.commit23 import Job, Op
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import (
    commit23 as previous,
    application18,
    clock_archive as ca,
    intent_native24 as native,
    native19,
    study18,
    udp_offline,
)

MS = 1_000_000
PERIOD = 200_000
REQUESTS = 512
ORDER = ("solo", "exit", "delayed", "blocked", "consumer", "notifier")


def pins() -> dict[str, str]:
    root = Path(__file__).parents[1]
    result = native.pins()
    for module in (
        ref,
        commit23,
        previous,
        capture,
        consumer_report,
        station_handoff,
        application18,
        native19,
        ca,
        study18,
        udp_offline,
    ):
        p = Path(inspect.getfile(module))
        result[p.relative_to(root).as_posix()] = sha(p.read_bytes())
    result["verification/intent24.py"] = sha(Path(__file__).read_bytes())
    return result


def fixtures() -> dict[str, Job]:
    cases = {
        key: Job(
            "sim-on",
            tuple(o._replace(x=1) if o.kind == "loss" else o for o in j.operations),
            j.hidden,
        )
        for key, j in previous.fixtures().items()
        if key != "unsafe"
    }
    seed = (
        Op(0, 0, "frame", 1, 680 * MS),
        Op(0, 0, "notice", 1, 2),
        Op(0, 100, "put", 1, 1, 2000),
    )
    for phase in range(1, 6):
        for guard in ("off", "on"):
            cases[f"phase-{phase}-{guard}"] = Job(
                "sim-" + guard,
                (
                    *seed,
                    Op(0, 400, "fence", 1, phase, 100, 200),
                    Op(0, 800, "take", 1),
                    Op(0, 900, "notice", 1, 3),
                    Op(0, 1000, "take", 1),
                ),
            )
    for gap in (-200, -100, 0, 100):
        cases[f"combined-{gap}"] = Job(
            "sim-on", (*seed, Op(0, 1000, "fence", 1, 3, 0, 1000 + gap))
        )
    cases["closing"] = Job("sim-on", (*seed, Op(0, 1000, "fence", 1, 4, 900, 100)))
    cases["missing"] = Job(
        "sim-on", (*seed, Op(0, 200, "stop"), Op(0, 1000, "take", 1)), 400
    )
    cases["out-of-order"] = Job(
        "sim-on",
        (
            *seed,
            Op(0, 200, "notice", 1, 7),
            Op(0, 300, "notice", 1, 3),
            Op(0, 400, "notice", 1, 6),
            Op(0, 500, "notice", 1, 7),
            Op(0, 600, "take", 1),
            Op(0, 700, "restart"),
            Op(0, 800, "loss", 1),
            Op(0, 900, "notice", 1, 9),
            Op(0, 1000, "frame", 1, 680 * MS),
            Op(0, 1100, "notice", 2, 2),
            Op(0, 1200, "put", 2, 1, 5000),
            Op(0, 1300, "take", 2),
        ),
    )
    return cases


def timed(kind: str, guard: bool, count: int = REQUESTS) -> Job:
    require(kind in ORDER and 2 <= count <= REQUESTS, "timed case")
    ops = [Op(0, 0, "frame", 1, 680 * MS), Op(0, 0, "notice", 1, 2)]
    lane = int(kind != "solo")
    if lane:
        ops.append(Op(0, 0, "stop"))
    start = 5 * MS
    middle = start + count // 2 * PERIOD
    hidden = None
    for i in range(count):
        due = start + i * PERIOD
        pause = 100_000 if kind == "consumer" and i % 16 == 0 else 0
        fenced = kind == "blocked" and i == count // 2
        ops.extend(
            (
                Op(lane, due, "put", i + 1, i + 1, due + 110_000),
                Op(
                    lane,
                    due + 60_000,
                    "fence" if fenced else "take",
                    i + 1,
                    0,
                    0,
                    pause,
                ),
            )
        )
    if kind in ("consumer", "notifier"):
        for i in range(count):
            pause = 300_000 if kind == "notifier" and i % 16 == 0 else 0
            due = start + i * PERIOD + (30_000 if kind == "notifier" else 80_000)
            ops.append(Op(2, due, "notice", 1, 3 if i == count - 1 else 2, 0, pause))
    if kind == "delayed":
        hidden = middle - min(5 * MS, PERIOD * (count // 2))
        ops.append(Op(2, middle, "notice", 1, 3))
    if kind == "blocked":
        ops.append(Op(2, middle, "seal", 1, 3))
    return Job("timed-on" if guard else "timed-off", tuple(ops), hidden)


def jobs() -> dict[str, Job]:
    order = [(k, g) for k in ORDER for g in (False, True)]
    return {
        f"{i:02d}-{k}-{'on' if g else 'off'}": timed(k, g)
        for i, (k, g) in enumerate(order + order[::-1], 1)
    }


def schedule(roster: dict[str, Job]) -> dict:
    return {
        name: dict(sha256=sha(job.request().encode("ascii")), hidden_ns=job.hidden)
        for name, job in roster.items()
    }


def controls(exe: Path) -> dict:
    results = {}
    for key, job in fixtures().items():
        data = native.invoke(exe, job.request())
        results[key] = dict(
            request=sha(job.request().encode("ascii")),
            transcript=sha(data.encode("ascii")),
            **ref.audit(job, data),
        )
    for phase in range(1, 6):
        off = results[f"phase-{phase}-off"]
        on = results[f"phase-{phase}-on"]
        if (
            off["pending_retained"] != int(phase <= 3)
            or off["final"]["count"] != 1
            or on["final"]["count"] != int(phase > 3)
        ):
            raise ArithmeticError("forced signal control")
    return results


def ledger(exe: Path, folder: Path, digest: str | None, sources: dict) -> dict:
    require(
        time.get_clock_info("perf_counter").resolution == 1e-7, "requires 10 MHz QPC"
    )
    roster = jobs()
    identity = dict(
        schema="wht/intent24-ledger-v1",
        sources=sources,
        image=sha(exe.read_bytes()),
        physical_tick_ns=commit23.TICK,
        order=list(roster),
        requests=schedule(roster),
    )
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    if digest is None:
        ca.output_path(folder)
        folder.mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        transcripts = {}
        for name, job in roster.items():
            raw = native.invoke(exe, job.request())
            data = raw.encode("ascii")
            write_once(folder / (name + ".txt"), data)
            transcripts[name] = sha(data)
            ref.audit(job, raw, True)
        require(
            pins() == sources and sha(exe.read_bytes()) == identity["image"],
            "recording drift",
        )
        payload = encode(dict(**identity, transcripts=transcripts))
        write_once(manifest, payload)
        digest = sha(payload)
    doc = study18.loaded(manifest, digest)
    checks = doc.pop("transcripts", None)
    require(
        type(checks) is dict
        and checks.keys() == roster.keys()
        and encode(doc) == encode(identity),
        "ledger identity",
    )
    bound = sha(encode(identity))
    require(
        ca.digest(reservation, 2_000_000) == bound
        and {p.name for p in folder.iterdir()}
        == {reservation.name, manifest.name} | {k + ".txt" for k in roster},
        "ledger roster",
    )
    results = {}
    for name, job in roster.items():
        path = folder / (name + ".txt")
        require(ca.digest(path, 4_000_000) == checks[name], "transcript digest")
        data = path.read_bytes()
        require(sha(data) == checks[name], "changed transcript")
        results[name] = ref.audit(job, data.decode("ascii"), True)
    require(ca.digest(manifest, 4_000_000) == digest, "changed manifest")
    return dict(manifest=digest, reservation=bound, order=list(roster), results=results)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--simulate", action="store_true")
    action.add_argument("--measure", type=Path)
    action.add_argument("--replay", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        target = ca.output_path(args.output)
        require((args.replay is None) == (args.digest is None), "mode")
        folder = args.measure or args.replay
        if args.measure is not None:
            require(
                ca.output_path(folder).resolve() != target.resolve(), "output collision"
            )
        if args.replay is not None:
            require(
                ca.digest(folder / "manifest.json", 4_000_000) == args.digest
                and target.parent.resolve() != folder.resolve(),
                "replay identity",
            )
        src = pins()
        with native.build() as exe:
            image = sha(exe.read_bytes())
            report = dict(
                schema="wht/intent24-v1",
                sources=src,
                image=image,
                controls=controls(exe),
                schedule=schedule(jobs()),
                series=None if args.simulate else ledger(exe, folder, args.digest, src),
                qualified=False,
                publication_authorized=False,
                utc_error_ns=None,
            )
            require(
                pins() == src and sha(exe.read_bytes()) == image,
                "changed source or image",
            )
        write_once(target, encode(report))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Transaction discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Transaction rejected (%s). Preserve the reservation.", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
