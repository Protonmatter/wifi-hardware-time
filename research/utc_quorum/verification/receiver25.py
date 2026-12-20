"""B14.25A. Generated receiver, deterministic controls and private measurement ledger."""

from __future__ import annotations
import argparse
import logging
from pathlib import Path
import subprocess
from clock_observer import (
    capture,
    clock_closure,
    labels22,
    pace23,
    receiver25 as ref,
    station_handoff,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.labels22 import check
from clock_observer.station_handoff import require
from verification import clock_archive as ca, ledger25, native25, study18

PROGRAM = "receiver25"
REPEATS = 64


def pins() -> dict:
    return dict(
        native=native25.pins(PROGRAM),
        sources={
            p.relative_to(native25.ROOT).as_posix(): sha(p.read_bytes())
            for p in (
                Path(__file__),
                Path(ref.__file__),
                Path(ledger25.__file__),
                Path(capture.__file__),
                Path(clock_closure.__file__),
                Path(labels22.__file__),
                Path(station_handoff.__file__),
                Path(pace23.__file__),
                Path(ca.__file__),
                Path(study18.__file__),
                Path(native25.old.__file__),
            )
        },
    )


def controls(exe: Path) -> dict:
    result = {}
    for guard in (False, True):
        job = ref.Job(False, guard)
        x = ref.audit(job, native25.invoke(exe, job.request()))
        states = dict(
            fresh="committed",
            after="committed",
            early="committed",
            hidden="committed",
            damaged="binding",
            renewed="binding",
            width="wide",
            unavailable="unavailable",
        )
        guarded = dict(
            before="withdrawn",
            stale="withdrawn",
            during="cancel",
            loss="loss",
            receiver="restart",
            source="source",
            era="era",
            frame="replaced",
            timeout="expired",
            margin="rollback",
            equality="rollback",
            over="rollback",
            crossing="rollback",
        )
        states.update(guarded if guard else dict.fromkeys(guarded, "committed"))
        expected = {k: {v: 1} for k, v in states.items()}
        expected["overflow"] = {"overflow": 2, "committed": 4}
        for name in ("duplicate", "restart_replay"):
            expected[name] = {"duplicate": 1, "committed": 1}
        check(x["cases"] == expected, "receiver negative control")
        result["guarded" if guard else "control"] = x
    return result


def schedule() -> dict[str, ref.Job]:
    return {
        f"block-{i+1}": ref.Job(True, val, REPEATS)
        for i, val in enumerate((False, True, True, False))
    }


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = cli.add_mutually_exclusive_group(required=True)
    modes.add_argument("--simulate", action="store_true")
    modes.add_argument("--measure", type=Path)
    modes.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        require((a.digest is None) == (a.replay is None), "mode")
        folder = a.measure or a.replay
        if folder is not None:
            ledger25.locations(target, folder, a.digest)
        source = pins()
        with native25.build(PROGRAM) as exe:
            image = sha(exe.read_bytes())
            examples = controls(exe)
            binding = dict(image=image, sources=source, controls=sha(encode(examples)))

            def verify() -> None:
                require(
                    source == pins() and image == sha(exe.read_bytes()),
                    "changed fixture",
                )

            timing = None
            if folder is not None:
                work = schedule()
                timing = ledger25.collect(
                    exe,
                    folder,
                    a.digest,
                    binding,
                    {k: t.request() for k, t in work.items()},
                    lambda k, w, req: ref.audit(work[k], w),
                    verify,
                )
            verify()
        write_once(
            target,
            encode(
                dict(
                    schema="wht/receiver25-v1",
                    binding=binding,
                    controls=examples,
                    timing=timing,
                    qualified=False,
                    utc_error_ns=None,
                    publication_authorized=False,
                )
            ),
        )
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Receiver audit failed (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Receiver study refused (%s). Verify compiler, mode and outputs.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
