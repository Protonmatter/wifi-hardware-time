"""B14.23B. A separately reserved interior study using the frozen paced worker."""

from __future__ import annotations
import argparse
import logging
from pathlib import Path
import subprocess

from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.pace23 import GRID, Trial
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import clock_archive as ca, labels22, pace23, pace_native23, study20

PLAN = "a33498ddfac02866e61898c046c432d10036bac12f961202deb228eee5f5f965"


def pins() -> dict:
    doc = Path(__file__).parents[1] / "docs/INTERIOR-B14.23B.md"
    require(sha(doc.read_bytes()) == PLAN, "interior protocol")
    return dict(
        protocol=PLAN, driver=sha(Path(__file__).read_bytes()), worker=pace23.pins()
    )


def schedule(streams: dict[str, Stream]) -> dict[str, Trial]:
    idle, load = reversed(study20.HOURS)
    work = {}
    for key, k, order in (
        ("q1", 1, (idle, load)),
        ("q2", 2, (load, idle)),
        ("q3", 3, (idle, load)),
        ("stall", 2, (idle, load)),
    ):
        for name in order:
            s = streams[name]
            n = len(range(s.start, s.end, GRID))
            pressure = key == "stall"
            work[f"{key}-{name}"] = Trial(
                s,
                200000,
                first=1 + k * n // 4,
                stall_id=41 if pressure else 0,
                stall_ticks=6000000 if pressure else 0,
                real=True,
            )
    return work


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--measure", type=Path)
    mode.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--baseline", type=Path, required=True)
    cli.add_argument("--previous", type=Path, required=True)
    cli.add_argument("--station", type=Path, nargs=5, required=True)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        folder = a.measure or a.replay
        require(
            (a.digest is None) == (a.replay is None)
            and target.parent.resolve() != folder.resolve(),
            "mode",
        )
        if a.measure:
            require(
                ca.output_path(folder).resolve() != target.resolve(), "output collision"
            )
        else:
            require(
                ca.digest(folder / "manifest.json", 4_000_000) == a.digest, "manifest"
            )
        args = (a.baseline, a.previous, a.station)
        evidence = labels22.inputs(*args)
        sources = pins()
        work = schedule(study20.streams(*args))
        with pace_native23.build() as exe:
            image = sha(exe.read_bytes())
            binding = dict(
                image=image,
                sources=sources,
                inputs=evidence,
                controls=sha(encode(pace23.controls(exe))),
            )

            def recheck() -> None:
                require(
                    evidence == labels22.inputs(*args)
                    and sources == pins()
                    and image == sha(exe.read_bytes()),
                    "changed inputs",
                )

            timing = pace23.ledger(exe, folder, a.digest, binding, work, recheck)
            recheck()
        write_once(
            target,
            encode(
                dict(
                    schema="wht/interior23-v1",
                    binding=binding,
                    timing=timing,
                    exploratory=True,
                    qualified=False,
                    publication_authorized=False,
                    utc_error_ns=None,
                )
            ),
        )
        return 3
    except ArithmeticError as exc:
        logging.error("Interior check failed (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Interior evaluation refused (%s). Check mode, manifest and files.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
