"""B14.20A. Compare independently scheduled consumers on two research boards."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import subprocess

from clock_observer import stream20 as audit
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event, windows
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    clock_archive as ca,
    native20 as native,
    study18 as prev,
    study19 as prior,
)

POLICIES = ("shared", "pool")
HOURS = ("load-3585", "idle-3589")
PRIMARY = (*HOURS, "steady", "disturbed")


def pins() -> dict[str, str]:
    result = native.pins()
    for path in (Path(audit.__file__), Path(__file__)):
        result[path.name] = sha(path.read_bytes())
    return result


def generated(stress: bool) -> Stream:
    """12 seconds. A 200 us host bracket and 23 ms from center to nominal Q."""
    rows = []
    for i in range(24):
        if stress and 9 <= i < 16:
            continue
        center = 10_000 + 5_000_000 * i
        point = (
            None
            if stress and i == 19
            else Point(
                center - 1000, center + 1000, 10_000 + 500_000 * i, 60_000 + 499_981 * i
            )
        )
        rows.append(Event(center + 230_000, point))
    return Stream(0, 120_000_000, tuple(rows))


def jobs(streams: dict[str, Stream]) -> dict[str, audit.Job]:
    result = {}
    for i, (name, s) in enumerate(streams.items()):
        for mode in (i % 2, 1 - i % 2):
            result[f"{name}-{POLICIES[mode]}"] = audit.Job(s, 200, 2_000_000, mode, 0)
    for stress, name in enumerate(("steady", "disturbed")):
        for mode in (stress, 1 - stress):
            result[f"{name}-{POLICIES[mode]}"] = audit.Job(
                generated(bool(stress)), 1, 5_000_000, mode, 550_000_000 * stress
            )
    return result


def controls(exe: Path) -> dict:
    if native.invoke(exe, "SELFTEST\n") != "OK\n":
        raise ArithmeticError("board interleaving controls")
    return dict(
        native=True,
        generated={k: sha(v.request().encode("ascii")) for k, v in jobs({}).items()},
    )


def preference(out: dict) -> dict:
    """Conjunctive, exploratory. Keep attempts, deadlines and guard separate."""
    decision = {}
    for which, other in (POLICIES, POLICIES[::-1]):
        passes = {}
        for name in PRIMARY:
            a = out[f"{name}-{which}"]
            b = out[f"{name}-{other}"]
            require(a["scheduled"] == b["scheduled"], "comparison denominator")
            x = a["ns"]["scheduled_to_finish"]
            y = b["ns"]["scheduled_to_finish"]
            passes[name] = bool(
                a["credited"]
                and a["credited"] >= b["credited"]
                and a["gap_ns"] <= b["gap_ns"]
                and (name not in HOURS or (x and y and x["p95"] < y["p95"]))
            )
        decision[which] = dict(passes=passes, eligible=all(passes.values()))
    return decision


def ledger(
    exe: Path,
    roster: dict[str, audit.Job],
    folder: Path,
    digest: str | None,
    sources: dict,
) -> dict:
    identity = dict(
        schema="wht/stream20-ledger-v1",
        sources=sources,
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
            audit.evaluate(job, raw)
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
    require(ca.digest(reservation, 2000000) == sha(encode(identity)), "job identity")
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
    return dict(manifest=digest, runs=results, preference=preference(results))


def streams(baseline: Path, previous: Path, station: list[Path]) -> dict[str, Stream]:
    before = prev.loaded(baseline, prev.BASELINE)
    old = prev.loaded(previous, prior.BASELINE)
    require(old["sources"] == prev.pins(), "source drift")
    sessions = prev.read_all(before, station)
    result = {}
    for s, record in zip(sessions, old["historical"]["sessions"], strict=True):
        size = len(s.events)
        require(
            record["attempts"] == size
            and len(windows(s.start, s.end, s.events)) == record["accepted"],
            "unmatched records",
        )
        result[f"{record['condition']}-{size}"] = s
    require(len(result) == 5 and set(HOURS) <= result.keys(), "incomplete hours")
    return result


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
            else jobs(streams(args.baseline, args.previous, args.station))
        )
        with native.build() as exe:
            image = sha(exe.read_bytes())
            report = dict(
                schema="wht/stream20-v1",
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
        write_once(target, encode(report))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Stream discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Stream rejected (%s). Preserve the original reservation.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
