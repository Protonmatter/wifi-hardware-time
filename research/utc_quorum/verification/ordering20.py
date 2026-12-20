"""B14.20A. Re-score the original ledger with a one-tick cross-thread margin."""

from __future__ import annotations
import argparse
from itertools import pairwise
import logging
from pathlib import Path
import subprocess

from clock_observer import stream20 as audit
from clock_observer.capture import sha, encode, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import study20 as primary, clock_archive as ca

PLAN = Path(__file__).parents[1] / "docs/ORDERING-B14.20A.md"
PIN = "84350576eb7916a2b9f5458f8443cd52ed96c4a2fe686dd181bc2fe3869a3795"
TICK_NS = 100


def rescore(job: audit.Job, wire: str, base: dict) -> dict:
    frozen = sha(wire.encode("ascii"))
    require(frozen == base["digest"], "transcript changed")
    publications, groups = audit.parse(job, wire)
    for p in publications:
        require(
            all(
                m % TICK_NS == 0
                for m in (p.wake, p.before, p.after, p.visible, p.released)
            ),
            "producer clock resolution",
        )
    readers = []
    for r, actions in enumerate(groups):
        count = span = proximity = 0
        completed = [0]
        slots = [-1]
        for a in actions:
            require(
                all(
                    m % TICK_NS == 0
                    for m in (
                        a.event,
                        a.returned,
                        a.validated,
                        a.action,
                        a.end,
                        a.final,
                    )
                ),
                "reader clock resolution",
            )
            if a.status != "ok":
                continue
            old, tie, whole = audit.check_action(job, publications, a)
            if old or tie or a.final >= min(a.due + job.period, job.horizon):
                continue
            count += 1
            g = a.generation
            if a.event - publications[g - 1].visible <= TICK_NS or (
                g < len(publications) and publications[g].before - a.end <= TICK_NS
            ):
                proximity += 1
                continue
            span += whole
            slots.append(a.slot)
            completed.append(a.final)
        if count != base["readers"][r]["credited"]:
            raise ArithmeticError("primary count mismatch")
        completed.append(job.horizon)
        slots.append(job.count(r))
        readers.append(
            dict(
                reader=r,
                scheduled=job.count(r),
                credited=count - proximity,
                span=span,
                withheld=proximity,
                gap_ns=max(v - u for u, v in pairwise(completed)),
                longest_lost=max(v - u - 1 for u, v in pairwise(slots)),
            )
        )
    d = {
        k: sum(x[k] for x in readers)
        for k in ("scheduled", "credited", "span", "withheld")
    }
    if d["credited"] + d["withheld"] != base["credited"] or d["span"] > base["span"]:
        raise ArithmeticError("score increased")
    return dict(
        **d,
        readers=readers,
        primary=base["credited"],
        gap_ns=max(x["gap_ns"] for x in readers),
        guard_995=200 * d["credited"] >= 199 * d["scheduled"],
        ns={"scheduled_to_finish": base["ns"]["scheduled_to_finish"]},
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("baseline", "previous", "replay", "output"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--station", type=Path, nargs=5, required=True)
    cli.add_argument("--digest", required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        folder = args.replay
        require(
            ca.digest(folder / "manifest.json", 4000000) == args.digest
            and target.parent.resolve() != folder.resolve(),
            "ledger",
        )
        sources = primary.pins()
        code = sha(Path(__file__).read_bytes())
        require(sha(PLAN.read_bytes()) == PIN, "protocol")
        jobs = primary.jobs(primary.streams(args.baseline, args.previous, args.station))
        with primary.native.build() as exe:
            primary.controls(exe)
            original = primary.ledger(exe, jobs, folder, args.digest, sources)
        scores = {}
        for key, job in jobs.items():
            path = folder / (key + ".txt")
            base = original["runs"][key]
            require(ca.digest(path, 40_000_000) == base["digest"], "transcript drift")
            scores[key] = rescore(job, path.read_bytes().decode("ascii"), base)
        require(
            sha(PLAN.read_bytes()) == PIN
            and primary.pins() == sources
            and sha(Path(__file__).read_bytes()) == code
            and ca.digest(folder / "manifest.json", 4000000) == args.digest,
            "inputs changed",
        )
        result = dict(
            schema="wht/ordering20-v1",
            manifest=args.digest,
            sources=sources,
            plan=PIN,
            checker=code,
            primary_sha256=sha(encode(original)),
            assumed_tick_ns=TICK_NS,
            runs=scores,
            preference=primary.preference(scores),
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
        )
        write_once(target, encode(result))
        return 3
    except ArithmeticError as exc:
        logging.error("Reader order discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Reader order analysis refused (%s). Verify the original ledger.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
