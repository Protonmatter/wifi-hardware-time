"""B14.23B. Audit generated controls or record and replay private paced excerpts."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from itertools import product
import logging
from pathlib import Path
import subprocess

from clock_observer import pace23 as ref
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.pace23 import DELAY, GRID, HZ, LAG, MARGINS, Trial, check
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    clock_archive as ca,
    labels22 as prior,
    pace_native23 as native,
    study18,
    study20,
)


def pins() -> dict:
    paths = (
        Path(__file__),
        Path(ref.__file__),
        Path(prior.__file__),
        Path(study20.__file__),
    )
    return dict(
        native=native.pins(),
        prior=prior.pins(),
        files={
            p.relative_to(native.SOURCE.parents[1]).as_posix(): sha(p.read_bytes())
            for p in paths
        },
    )


def examples() -> dict[str, Trial]:
    base = study20.generated(False)
    margin = MARGINS[-1]
    cases = {
        "frozen": Trial(base, 0),
        "pressure": Trial(base, margin, stall_id=41, stall_ticks=6_000_000),
        "tail": Trial(base, margin, first=229, count=12),
        "warm": Trial(study20.generated(True), MARGINS[1], first=121),
    }
    # Examine x = 50 ms, well after the first bracket. A second, deliberately
    # incompatible word tests the exact tick where an eligible word can act.
    c = GRID + LAG - margin
    first = Event(2, Point(1, 1, 0, 1))

    def pair(e: Event) -> Trial:
        return Trial(Stream(0, 20 * GRID, (first, e)), margin, first=2, count=1)

    for name, q in (
        ("before", c - 1),
        ("at", c),
        ("after", c + 1),
        ("deadline", c + margin),
    ):
        cases[name] = pair(Event(q, None))
    for name, q, word in (
        ("eligible", c - DELAY - 1, 2**64 - 1),
        ("pending", c - DELAY, 2**64 - 1),
        ("original", c - DELAY, 505_000),
        ("future", c + 1, 2**64 - 1),
    ):
        cases[name] = pair(Event(q, Point(q - 1, q - 1, word, 2)))
    return cases


def controls(exe: Path) -> dict:
    cases = {
        name: ref.audit(t, native.invoke(exe, t.request()))
        for name, t in examples().items()
    }
    check(
        cases["pressure"]["dropped"] == list(range(46, 53))
        and cases["pressure"]["recovery_id"] == 53
        and cases["frozen"]["credited"] == 0
        and cases["frozen"]["completed_equal"] == 120
        and cases["tail"]["labels"]["tail"] == 10
        and cases["warm"]["warm"] > 0,
        "pressure or session control",
    )
    check(
        all(cases[k]["labels"] == {"unsupported": 1} for k in ("before", "at"))
        and all(
            cases[k]["credited"] == 1
            for k in ("after", "deadline", "original", "pending", "future")
        )
        and cases["eligible"]["labels"] == {"contradiction": 1}
        and cases["deadline"]["frozen_ok"] == 0,
        "cutoff causality",
    )
    return cases


def schedule(streams: dict[str, Stream]) -> dict[str, Trial]:
    hours = tuple(reversed(study20.HOURS))  # Idle then loaded
    order = list(product(hours, MARGINS))
    work = {
        f"pass{block}-{name}-m{m//10_000}": Trial(streams[name], m, real=True)
        for block, pairs in enumerate((order, order[::-1]), 1)
        for name, m in pairs
    }
    for name in hours:
        work[f"stall-{name}"] = Trial(
            streams[name], MARGINS[-1], stall_id=41, stall_ticks=6_000_000, real=True
        )
    # First withdrawal in baseline session and original record order, independent
    # of outcome. Target local ID 61 for the first C >= Q, clipped to session edges.
    for name, s in streams.items():
        for e in s.events:
            if e.p is None:
                offset = e.q - s.start - LAG + MARGINS[-1]
                crossing = 1 + (offset + GRID - 1) // GRID
                n = len(range(s.start, s.end, GRID))
                first = max(1, min(crossing - 60, n - 119))
                work[f"withdrawal-{name}"] = Trial(
                    s, MARGINS[-1], first=first, real=True
                )
                return work
    raise ValueError("missing withdrawal")


def ledger(
    exe: Path,
    folder: Path,
    digest: str | None,
    binding: dict,
    work: dict[str, Trial],
    recheck: Callable[[], None],
) -> dict:
    requests = {key: t.request() for key, t in work.items()}
    identity = dict(
        schema="wht/pace23-ledger-v1",
        binding=binding,
        order=list(work),
        requests={key: sha(body.encode("ascii")) for key, body in requests.items()},
    )
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    if digest is None:
        recheck()
        ca.output_path(folder).mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        transcripts = {}
        for key, trial in work.items():
            body = native.invoke(exe, requests[key])
            raw = body.encode("ascii")
            write_once(folder / f"{key}.txt", raw)
            transcripts[key] = sha(raw)
            ref.audit(trial, body)
        recheck()
        raw = encode(dict(**identity, transcripts=transcripts))
        write_once(manifest, raw)
        digest = sha(raw)
    doc = study18.loaded(manifest, digest)
    saved = doc["transcripts"]
    require(
        type(saved) is dict
        and saved.keys() == work.keys()
        and encode(doc) == encode(dict(**identity, transcripts=saved))
        and ca.digest(reservation, 2_000_000) == sha(encode(identity))
        and {p.name for p in folder.iterdir()}
        == {reservation.name, manifest.name} | {f"{k}.txt" for k in work},
        "ledger binding or roster",
    )
    runs = {}
    for key, trial in work.items():
        path = folder / f"{key}.txt"
        require(ca.digest(path, 2_000_000) == saved[key], "transcript identity")
        raw = path.read_bytes()
        require(sha(raw) == saved[key], "transcript drift")
        runs[key] = ref.audit(trial, raw.decode("ascii"))
    require(ca.digest(manifest, 4_000_000) == digest, "manifest drift")
    return dict(manifest=digest, order=list(work), runs=runs)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--measure", type=Path)
    mode.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        out = ca.output_path(a.output)
        archive = (a.baseline, a.previous, a.station)
        require(
            (a.replay is None) == (a.digest is None)
            and all((v is None) == a.simulate for v in archive),
            "mode",
        )
        folder = a.measure or a.replay
        if a.measure is not None:
            require(
                ca.output_path(folder).resolve() != out.resolve(), "output collision"
            )
        if a.replay is not None:
            require(
                ca.digest(folder / "manifest.json", 4_000_000) == a.digest
                and out.parent.resolve() != folder.resolve(),
                "replay identity",
            )
        src = pins()
        evidence = None if a.simulate else prior.inputs(*archive)
        work = {} if a.simulate else schedule(study20.streams(*archive))
        with native.build() as exe:
            image = sha(exe.read_bytes())
            generated = controls(exe)
            binding = dict(
                image=image,
                sources=src,
                inputs=evidence,
                controls=sha(encode(generated)),
            )

            def recheck() -> None:
                require(
                    pins() == src
                    and sha(exe.read_bytes()) == image
                    and (a.simulate or prior.inputs(*archive) == evidence),
                    "inputs changed",
                )

            timing = (
                None
                if folder is None
                else ledger(exe, folder, a.digest, binding, work, recheck)
            )
            recheck()
        report = dict(
            schema="wht/pace23-v1",
            binding=binding,
            controls=generated,
            timing=timing,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            hz=HZ,
        )
        write_once(out, encode(report))
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Paced verification failed (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Paced study refused (%s). Check mode, evidence, compiler and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
