"""B14.22A. Offline shared and pooled boards with a separate authority thread."""

from __future__ import annotations

import argparse
import inspect
from pathlib import Path
import logging
import subprocess
import time
from clock_observer import authority22 as audit, station, capture, lease21
from clock_observer.capture import sha, encode, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_replay import Event
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    authority_native22 as native,
    clock_archive as ca,
    study18 as prev,
    study20 as base,
    study21 as parent,
)

ORDERS = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
GENERATED = ("steady", "delay", "recover")
EXTRA = ("fast", "drop", "missing", "replay")
TREATMENTS = ("shared-control", "shared-guard", "pool-control", "pool-guard")


def pins() -> dict[str, str]:
    src = parent.pins()
    src.update(native.pins())
    root = Path(__file__).parents[1]
    for file in (
        Path(__file__),
        *(
            Path(inspect.getfile(m))
            for m in (audit, lease21, lease21.old, parent, base, prev, station, capture)
        ),
    ):
        src[file.relative_to(root).as_posix()] = sha(file.read_bytes())
    return src


def simulate(name: str, policy: int, guard: bool, phase: int) -> audit.Case:
    require(name in GENERATED + EXTRA, "fault script")
    rows = list(base.generated(False).events[:2])
    revoke = 274173000
    stage = delay = 0
    notices = [] if name == "missing" else [(24000000, 2)]
    if name not in ("steady", "missing"):
        rows.insert(1, Event(revoke // 100, None))
        stage = 1 if name == "recover" else 3
        if stage == 1:
            delay = 400000000
        if name != "drop":
            notices.append((revoke + (1000000 if name == "fast" else 25000000), 3))
        if name in ("recover", "replay"):
            notices.extend([(330000000, 2), (338000000, 3)])
        if name == "recover":
            notices.extend(
                [(524000000, 4), (710000000, 3), (720000000, 2), (760000000, 4)]
            )
    s = Stream(0, 9000000, tuple(rows))
    j = lease21.Trial(
        s,
        1,
        5000000,
        policy,
        0,
        5000000,
        phase * (5000000 // 6),
        2 if stage else 0,
        stage,
        delay,
    )
    return audit.Case(j, guard, tuple(notices))


def historical(stream: Stream, policy: int, guard: bool, phase: int) -> audit.Case:
    end = stream.start + 120 * 10000000
    require(end <= stream.end, "truncated clock")
    prefix = Stream(stream.start, end, tuple(e for e in stream.events if e.q < end))
    j = lease21.Trial(
        prefix, 200, 2000000, policy, 0, 10000000, phase * (2000000 // 6), 0, 0, 0
    )
    notices = []
    active = 0
    for event, era in zip(prefix.events, audit.Case(j, guard, ()).eras(), strict=True):
        if era != active:
            token = 2 * era if era else 2 * active + 1
            notices.append((j.due(event.q), token))
            active = era
    return audit.Case(j, guard, tuple(notices))


def jobs(streams: dict[str, Stream]) -> dict[str, audit.Case]:
    result = {}
    if streams:
        require(set(base.HOURS) <= streams.keys(), "missing input")
    cases = GENERATED + (base.HOURS if streams else ()) + EXTRA
    for block, order in enumerate(ORDERS):
        for i in range(len(cases)):
            name = cases[(i + block) % len(cases)]
            if name in EXTRA and block:
                continue
            for phase in (0, 1) if (block + cases.index(name)) % 2 == 0 else (1, 0):
                for treatment in order:
                    policy, enabled = divmod(treatment, 2)
                    obj = (
                        historical(streams[name], policy, bool(enabled), phase)
                        if name in base.HOURS
                        else simulate(name, policy, bool(enabled), phase)
                    )
                    result[f"{name}-b{block}-p{phase}-{TREATMENTS[treatment]}"] = obj
    return result


def controls(exe: Path) -> dict:
    if native.invoke(exe, "SELFTEST\n") != "OK\n":
        raise ArithmeticError("native authority controls")
    return dict(
        native=True,
        orders=ORDERS,
        generated={k: sha(v.request().encode("ascii")) for k, v in jobs({}).items()},
    )


def preference(out: dict) -> dict:
    scores = {}
    for which, other in (base.POLICIES, base.POLICIES[::-1]):
        pairs = won = 0
        for name in GENERATED + base.HOURS:
            for block in range(4):
                for phase in range(2):
                    for kind in ("control", "guard"):
                        k = f"{name}-b{block}-p{phase}-"
                        a, b = out[k + which + "-" + kind], out[k + other + "-" + kind]
                        require(
                            a["scheduled"] == b["scheduled"]
                            and a["offset_ns"] == b["offset_ns"],
                            "different deadlines",
                        )
                        pairs += 1
                        x, y = a["ns"]["finish"], b["ns"]["finish"]
                        if (
                            a["credited"]
                            and a["credited"] >= b["credited"]
                            and a["gap_ns"] <= b["gap_ns"]
                            and x
                            and y
                            and x["p95"] < y["p95"]
                        ):
                            won += 1
        scores[which] = dict(pairs=pairs, won=won, eligible=won == pairs)
    return scores


# Keep the exact original timing block verifiable after tightening the
# Python refusal checks. Never relax the binary or request identities.
FIRST = "2f8e45092fba59d13d364dcd09993cf6a15daeb70c76c4edb1ba363e8e9889a9"
RESERVED = "b9d2cb502f930cb32778949215f45b223bae15c2548eac816c43bed45dedf395"


def recorded(sources: dict, digest: str | None) -> dict:
    original = sources.copy()
    if digest == FIRST:
        original["clock_observer/authority22.py"] = (
            "a708941186cc8563172325839a5bf97d5dfe9af07290cab49a567b82015422da"
        )
        original["verification/study22.py"] = (
            "3aa6a9aea415fa08cbb0a93b0decc8696b54616fffc9ab41c4672fbb3d83ae1d"
        )
    return original


def ledger(
    exe: Path,
    roster: dict[str, audit.Case],
    folder: Path,
    digest: str | None,
    sources: dict,
) -> dict:
    require(
        time.get_clock_info("perf_counter").resolution == 1e-7, "requires 10 MHz QPC"
    )
    identity = dict(
        physical_tick_ns=audit.STEP,
        schema="wht/authority22-ledger-v1",
        sources=recorded(sources, digest),
        image=sha(exe.read_bytes()),
        order=list(roster),
        requests={k: sha(job.request().encode("ascii")) for k, job in roster.items()},
    )
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    if digest is None:
        ca.output_path(folder)
        folder.mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        entries = {}
        for name, job in roster.items():
            raw = native.invoke(exe, job.request())
            write_once(folder / f"{name}.txt", raw.encode("ascii"))
            entries[name] = sha(raw.encode("ascii"))
            audit.decode(job, raw)
        require(
            pins() == sources and sha(exe.read_bytes()) == identity["image"],
            "source or build changed",
        )
        payload = encode(dict(**identity, transcripts=entries))
        write_once(manifest, payload)
        digest = sha(payload)
    doc = prev.loaded(manifest, digest)
    require(
        doc.keys() == identity.keys() | {"transcripts"}
        and all(doc[k] == v for k, v in identity.items()),
        "reservation mismatch",
    )
    bound = ca.digest(reservation, 2000000)
    require(
        bound == sha(encode(identity)) and (digest != FIRST or bound == RESERVED),
        "job identity",
    )
    checks = doc["transcripts"]
    require(
        type(checks) is dict
        and checks.keys() == roster.keys()
        and {p.name for p in folder.iterdir()}
        == {reservation.name, manifest.name} | {k + ".txt" for k in roster},
        "transcript roster",
    )
    results = {}
    for name, job in roster.items():
        path = folder / f"{name}.txt"
        require(ca.digest(path, 40_000_000) == checks[name], "transcript digest")
        body = path.read_bytes()
        require(sha(body) == checks[name], "changed transcript")
        results[name] = audit.evaluate(job, body.decode("ascii"))
    require(ca.digest(manifest, 4_000_000) == digest, "changed manifest")
    return dict(
        manifest=digest,
        reservation=bound,
        recorded_sources=doc["sources"],
        retrospective_refusal_check=digest == FIRST,
        runs=results,
        preference=preference(results),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--simulate", action="store_true")
    action.add_argument("--measure", type=Path)
    action.add_argument("--replay", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            (args.replay is None) == (args.digest is None)
            and all(
                (x is None) == args.simulate
                for x in (args.baseline, args.previous, args.station)
            ),
            "mode",
        )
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
        roster = (
            {}
            if args.simulate
            else jobs(base.streams(args.baseline, args.previous, args.station))
        )
        with native.build() as exe:
            image = sha(exe.read_bytes())
            report = dict(
                schema="wht/authority22-v1",
                sources=src,
                image=image,
                controls=controls(exe),
                series=None
                if args.simulate
                else ledger(exe, roster, folder, args.digest, src),
                qualified=False,
                publication_authorized=False,
                utc_error_ns=None,
            )
            require(
                pins() == src and sha(exe.read_bytes()) == image,
                "changed build or code",
            )
        if not args.simulate:
            folders = sorted(
                sha(encode(station._hashes(ca.local(p)))) for p in args.station
            )
            original = prev.loaded(args.baseline, prev.BASELINE)
            require(
                folders == sorted(x["session"] for x in original["sessions"])
                and ca.digest(args.previous, 4000000) == base.prior.BASELINE,
                "input drift",
            )
        write_once(target, encode(report))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Authority discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Authority rejected (%s). Preserve the original reservation.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
