"""Compile and measure or replay the B14.19A publication and reader harness."""

from __future__ import annotations

import argparse
import inspect
import logging
from pathlib import Path
import subprocess

from clock_observer import board19 as audit, physical19 as physical
from clock_observer.capture import sha, encode, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event, windows
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import native19 as native, study18 as prev, clock_archive as ca

PLAN = "c7b91db711c7702847b1d87b51f6bb9153a9d6345bb746593f1801ba00afd267"
BASELINE = "be5413ef99556919e1812ab71178149b512c8f3f550da1b8e67fa2e97c866978"
SOURCE = "56c4b2dedaee323fa718b9abad7f5665531fbe2198aa12e57a1615a4c6d5156a"
PASSES = ("active1", "active2", "active3", "competing")


def pins() -> dict:
    items = prev.pins()
    files = [Path(inspect.getfile(m)) for m in (audit, physical, native, prev)]
    plan = Path(__file__).parents[1] / "docs" / "EXPERIMENT-B14.19.md"
    files.extend([Path(__file__), plan, native.SOURCE])
    items.update({p.name: sha(p.read_bytes()) for p in files})
    require(
        items[plan.name] == PLAN and items[native.SOURCE.name] == SOURCE,
        "protocol or kernel drift",
    )
    return items


def generated(n: int) -> Stream:
    require(2 <= n <= 100, "paced size")
    # 200.0076 ms between synthetic receipts at the center of the SoC law.
    seq = tuple(
        Event(
            50000 + i * 2000076,
            Point(
                10000 + i * 2000076,
                12000 + i * 2000076,
                10000 + i * 200008,
                50000 + i * 200000,
            ),
        )
        for i in range(n)
    )
    return Stream(0, seq[-1].q + 2000076, seq)


def controls(exe: Path) -> dict:
    if native.invoke(exe, audit.SELFTEST) != "OK\n":
        raise ArithmeticError("native self-test")
    # Keep the compiler self-test deterministic. Hot results go into the private ledger only.
    small = generated(12)
    checked = audit.evaluate(small, [native.invoke(exe, audit.request(small, 0))])
    require(
        checked["rows"] == 12 and checked["runs"][0]["status"].get("ok", 0) > 0,
        "no successful reader",
    )
    return dict(selftest=True, generated_rows=12, events=physical.controls())


def layout(streams: list[Stream]) -> list[tuple[str, Stream, int]]:
    result = [
        (f"{phase}-{len(s.events)}", s, int(phase == "competing"))
        for phase in PASSES
        for s in streams
    ]
    result.append(("paced", generated(100), 2))
    return result


def ledger(
    exe: Path, streams: list[Stream], folder: Path, src: dict, digest: str | None
) -> tuple[dict[str, str], str]:
    jobs = layout(streams)
    identity = dict(
        schema="wht/board-original-v1",
        baseline=BASELINE,
        image=sha(exe.read_bytes()),
        sources=src,
        requests={k: sha(audit.request(s, mode).encode()) for k, s, mode in jobs},
    )
    manifest = folder / "manifest.json"
    if digest is None:
        ca.output_path(folder)
        folder.mkdir(exist_ok=False)
        ca.local(folder)
        write_once(folder / "reservation.json", encode(identity))
        hashes = {}
        for name, stream, kind in jobs:
            raw = native.invoke(exe, audit.request(stream, kind))
            dest = folder / (name + ".txt")
            write_once(dest, raw.encode("ascii"))
            hashes[name] = sha(dest.read_bytes())
            # Verify all timings and reader decisions before continuing.
            audit.evaluate(stream, [raw])
        require(
            pins() == src and sha(exe.read_bytes()) == identity["image"],
            "changed during measurement",
        )
        payload = encode(dict(**identity, transcripts=hashes))
        write_once(manifest, payload)
        digest = sha(payload)
    else:
        ca.local(folder)
    doc = prev.loaded(manifest, digest)
    require(
        doc.keys() == identity.keys() | {"transcripts"}
        and all(doc[k] == v for k, v in identity.items()),
        "job or image mismatch",
    )
    require(
        ca.digest(folder / "reservation.json", 2000000) == sha(encode(identity)),
        "reservation",
    )
    roster = doc["transcripts"]
    require(
        type(roster) is dict and set(roster) == set(identity["requests"]),
        "transcript roster",
    )
    saved = {}
    for key, _, _ in jobs:
        f = folder / (key + ".txt")
        require(ca.digest(f, 80000000) == roster[key], "altered transcript")
        body = f.read_bytes()
        require(sha(body) == roster[key], "changed on read")
        saved[key] = body.decode("ascii")
    return saved, digest


def report(
    exe: Path,
    baseline: Path,
    previous: Path,
    folders: list[Path],
    data: Path,
    digest: str | None,
    src: dict,
) -> dict:
    original = prev.loaded(baseline, prev.BASELINE)
    history = prev.loaded(previous, BASELINE)
    require(history["sources"] == prev.pins(), "previous study sources")
    streams = prev.read_all(original, folders)
    wires, pin = ledger(exe, streams, data, src, digest)
    sessions = []
    for s, earlier in zip(streams, history["historical"]["sessions"], strict=True):
        rows = windows(s.start, s.end, s.events)
        require(
            len(s.events) == earlier["attempts"] and len(rows) == earlier["accepted"],
            "joined events",
        )
        cases = [wires[f"{k}-{len(s.events)}"] for k in PASSES]
        active = audit.evaluate(s, cases[:3])
        stress = audit.evaluate(s, cases[3:])
        sessions.append(
            dict(
                attempts=len(s.events),
                condition=earlier["condition"],
                accepted=len(rows),
                active=active,
                competing=stress,
                physical=physical.session(rows, s.start, s.end),
            )
        )
    return dict(
        previous=BASELINE,
        manifest=pin,
        image=sha(exe.read_bytes()),
        sessions=sessions,
        paced=audit.evaluate(generated(100), [wires["paced"]]),
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--simulate", action="store_true")
    group.add_argument("--measure", type=Path)
    group.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--station", nargs=5, type=Path)
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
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
        if args.measure is not None:
            require(
                ca.output_path(args.measure).resolve() != target.resolve(),
                "output collision",
            )
        if args.replay is not None:
            require(
                ca.digest(args.replay / "manifest.json", 4000000) == args.digest,
                "manifest digest",
            )
        sources = pins()
        with native.build() as exe:
            result = dict(
                schema="wht/board19-v1",
                sources=sources,
                controls=controls(exe),
                historical=None,
                qualified=False,
                publication_authorized=False,
                utc_error_ns=None,
            )
            if not args.simulate:
                result["historical"] = report(
                    exe,
                    args.baseline,
                    args.previous,
                    args.station,
                    args.measure or args.replay,
                    args.digest,
                    sources,
                )
        require(sources == pins(), "code changed")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Native/reference mismatch (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Study refused (%s). Preserve original evidence. Verify toolchain, mode, inputs and digest.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
