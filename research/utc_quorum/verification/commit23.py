"""B14.23A. Generated conditional commits. No device access or external effect."""

from __future__ import annotations

import argparse
import inspect
import logging
from pathlib import Path
import subprocess
import time

from clock_observer import capture, commit23 as ref, consumer_report, station_handoff
from clock_observer.capture import encode, sha, write_once
from clock_observer.commit23 import Job, Op
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import (
    application18,
    clock_archive as ca,
    commit_native23 as native,
    native19,
    study18,
    udp_offline,
)

MS = 1_000_000
PERIOD = 200_000
REQUESTS = 512
ORDER = ("solo", "pressure", "notice", "blocked")


def pins() -> dict[str, str]:
    root = Path(__file__).parents[1]
    result = native.pins()
    for module in (
        ref,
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
    result["verification/commit23.py"] = sha(Path(__file__).read_bytes())
    return result


def fixtures() -> dict[str, Job]:
    initial = (
        Op(0, 0, "frame", 1, 680 * MS),
        Op(0, 0, "notice", 1, 2),
    )
    pending = tuple(Op(0, 1000, "put", i, i, 450 * MS) for i in range(1, 6))
    limits = (3 * MS, 4500000, 6 * MS, 6 * MS, 6 * MS, 8 * MS, 10 * MS, 12 * MS)
    return {
        "boundary": Job(
            "sim",
            (
                *initial,
                *(Op(0, 1000, "put", i, i, d) for i, d in enumerate(limits, 1)),
                Op(0, 2000, "take", 1),
                Op(0, 3000, "take", 1),
                Op(0, 4000, "put", 9, 1, 500 * MS),
                Op(0, 4 * MS, "take", 2, MS),
                Op(0, 6 * MS - 100, "take", 3),
                Op(0, 6 * MS, "take", 4),
                Op(0, 6 * MS + 100, "take", 5),
                Op(0, 8 * MS - 200, "take", 6, 0, 0, 300),
                Op(0, 8 * MS + 200, "take", 6),
                Op(0, 8 * MS + 300, "put", 10, 6, 300 * MS),
                Op(0, 10 * MS - 200, "take", 7, 0, 500),
                Op(0, 12 * MS - 200, "take", 8),
            ),
        ),
        "loss": Job(
            "sim",
            (
                *initial,
                *pending,
                Op(0, MS, "stop"),
                Op(0, 2 * MS, "take", 1),
                Op(0, 3 * MS, "loss"),
                Op(0, 4 * MS, "take", 2),
                Op(0, 5 * MS, "notice", 1, 4),
                Op(0, 6 * MS, "restart"),
                Op(0, 7 * MS, "frame", 1, 680 * MS),
                Op(0, 8 * MS, "notice", 1, 2),
                Op(0, 9 * MS, "put", 6, 6, 80 * MS),
                Op(0, 10 * MS, "notice", 2, 2),
                Op(0, 11 * MS, "take", 3),
                Op(0, 12 * MS, "put", 7, 1, 80 * MS),
                Op(0, 13 * MS, "take", 7),
                Op(0, 14 * MS, "notice", 1, 3),
                Op(0, 15 * MS, "take", 4),
            ),
            1_500_000,
        ),
        "grants": Job(
            "sim",
            (
                *initial,
                *pending,
                Op(0, MS, "notice", 1, 3),
                Op(0, 2 * MS, "take", 1),
                Op(0, 3 * MS, "notice", 1, 2),
                Op(0, 4 * MS, "notice", 1, 3),
                Op(0, 5 * MS, "take", 2),
                Op(0, 6 * MS, "notice", 1, 4),
                Op(0, 7 * MS, "take", 3),
                Op(0, 8 * MS, "frame", 2, 600 * MS),
                Op(0, 9 * MS, "put", 6, 6, 100 * MS),
                Op(0, 10 * MS, "notice", 1, 3),
                Op(0, 11 * MS, "take", 6),
                Op(0, 12 * MS, "put", 7, 7, 100 * MS),
                Op(0, 13 * MS, "frame", 2, 600 * MS),
                Op(0, 14 * MS, "take", 7),
                Op(0, 15 * MS, "put", 8, 8, 100 * MS),
                Op(0, 16 * MS, "invalidate"),
                Op(0, 17 * MS, "stop"),
                Op(0, 18 * MS, "take", 8),
                Op(0, 19 * MS, "put", 9, 9, 100 * MS),
                Op(0, 20 * MS, "frame", 2, 600 * MS),
            ),
        ),
        "expiry": Job(
            "sim",
            (
                *initial,
                Op(0, MS, "put", 1, 1, 800 * MS),
                Op(0, MS, "put", 2, 2, 800 * MS),
                Op(0, 500 * MS - 200, "take", 1),
                Op(0, 500 * MS, "take", 2),
                Op(0, 501 * MS, "frame", 1, 520 * MS),
                Op(0, 502 * MS, "put", 3, 3, 890 * MS),
                Op(0, 520 * MS, "take", 3),
                Op(0, 530 * MS, "frame", 1, 1100 * MS),
                Op(0, 531 * MS, "put", 4, 4, 1200 * MS),
                Op(0, 900 * MS, "take", 4),
            ),
        ),
        "unsafe": Job(
            "sim",
            (
                *initial,
                Op(0, MS, "put", 1, 1, 80 * MS),
                Op(0, 2 * MS, "probe", 1),
                Op(0, 3 * MS, "notice", 1, 3),
                Op(0, 4 * MS, "unsafe", 1),
            ),
            2500000,
        ),
    }


def timed(kind: str, count: int = REQUESTS) -> Job:
    require(kind in ORDER and 2 <= count <= REQUESTS, "timed case")
    # Lanes 1 and 2 start only after joining the producer. The hidden
    # transition is an audit annotation, never input to the online checks.
    ops = [Op(0, 0, "frame", 1, 680 * MS), Op(0, 0, "notice", 1, 2), Op(0, 0, "stop")]
    start = 5 * MS
    middle = start + count // 2 * PERIOD
    hidden = None
    for i in range(count):
        due = start + i * PERIOD
        fenced = kind == "blocked" and i == count // 2
        pause = 100_000 if kind == "pressure" and i % 32 == 7 else 0
        ops.append(Op(1, due, "put", i + 1, i + 1, due + 110_000))
        ops.append(
            Op(1, due + 60_000, "fence" if fenced else "take", i + 1, 0, 0, pause)
        )
    if kind == "pressure":
        ops.extend(
            Op(2, start + i * PERIOD + 30_000, "hold", 0, 0, 0, 300_000)
            for i in range(0, count, 16)
        )
    if kind == "notice":
        hidden = middle - min(MS * 5, PERIOD * (count // 2))
        ops.append(Op(2, middle, "notice", 1, 3))
    if kind == "blocked":
        ops.append(Op(2, middle, "seal", 1, 3))
    return Job("blocked" if kind == "blocked" else "timed", tuple(ops), hidden)


def jobs() -> dict[str, Job]:
    return {
        f"{i+1:02d}-{kind}": timed(kind) for i, kind in enumerate(ORDER + ORDER[::-1])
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
    if results["unsafe"]["unsafe"] != 1:
        raise ArithmeticError("unsafe control did not reproduce")
    return results


def ledger(exe: Path, folder: Path, digest: str | None, sources: dict) -> dict:
    require(
        time.get_clock_info("perf_counter").resolution == 1e-7, "requires 10 MHz QPC"
    )
    roster = jobs()
    identity = dict(
        schema="wht/commit23-ledger-v1",
        sources=sources,
        image=sha(exe.read_bytes()),
        physical_tick_ns=ref.TICK,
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
                schema="wht/commit23-v1",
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
