"""Internal leave-fold-out replay for the prospective B14.22B profile."""

from __future__ import annotations
import argparse
import logging
from pathlib import Path
import subprocess
from clock_observer import holdout22 as h, station
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import clock_archive as ca, labels21 as previous, study20 as old

FROZEN = {
    "PROFILE-B14.22.json": "ebf2f510f27d18ff4ed9db0dd3a199259cf3a75010c70777ef94cf27d8b92a60",
    "PROTOCOL-B14.22B.md": "649d81f05a4499628ff95962c6c46db7be97e126c6093114ceacba7de7b22640",
    "EXPERIMENT-B14.22.md": "3f7bf6018b4b7a7ce8585203c4cd659c3136390af1dddca4de9dde7d24f2ab33",
}


def pins() -> dict:
    root = Path(__file__).parents[1]
    result = previous.pins()
    for name, digest in FROZEN.items():
        require(sha((root / "docs" / name).read_bytes()) == digest, "changed protocol")
        result["docs/" + name] = digest
    for p in (
        Path(__file__),
        Path(h.__file__),
        Path(h.fifo.__file__),
        Path(station.__file__),
    ):
        result[p.relative_to(root).as_posix()] = sha(p.read_bytes())
    return result


def history(baseline: Path, prior: Path, folders: list[Path]) -> dict:
    rows = old.streams(baseline, prior, folders)
    result = {k: h.audit(s) for k, s in rows.items()}
    frozen = old.prev.loaded(baseline, old.prev.BASELINE)
    require(
        sorted(sha(encode(station._hashes(ca.local(f)))) for f in folders)
        == sorted(x["session"] for x in frozen["sessions"])
        and ca.digest(prior, 4_000_000) == old.prior.BASELINE,
        "original drift",
    )
    if sum(v["total"] for v in result.values()) != 7902:
        raise ArithmeticError("omission roster")
    return dict(
        baseline=old.prev.BASELINE, previous=old.prior.BASELINE, sessions=result
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--simulate", action="store_true")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            all(
                (v is None) == args.simulate
                for v in (args.baseline, args.previous, args.station)
            ),
            "mode",
        )
        sources = pins()
        control = h.audit(old.generated(False))
        if control["original"]["contained"] <= 0 or control["shifted"]["disjoint"] <= 0:
            raise ArithmeticError("inactive controls")
        result = dict(
            schema="wht/omission22-v1",
            sources=sources,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            independent=False,
            controls=control,
            historical=None
            if args.simulate
            else history(args.baseline, args.previous, args.station),
        )
        require(sources == pins(), "changed source")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Omission controls or accounting failed.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Omission study refused (%s). Verify files, mode and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
