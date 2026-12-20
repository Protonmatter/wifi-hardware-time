"""B14.26B. Read back the original and new stall ledgers without running them."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from clock_observer import hybrid25 as old_ref, pace23, recovery26, scan26 as new_ref
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from verification import (
    clock_archive as ca,
    hybrid25 as old,
    ledger26,
    pace24 as previous,
    scan26 as new,
    study18,
    study20,
)

ROOT = Path(__file__).resolve().parents[1]


def _checked(
    folder: Path,
    digest: str,
    report: dict,
    work: dict,
    *,
    historical: bool,
) -> dict:
    manifest = folder / "manifest.json"
    doc = study18.loaded(manifest, digest)
    binding = report["timing"]["recording"] if historical else report["binding"]
    require(
        report["timing"]["manifest"] == digest
        and doc["binding"] == binding
        and doc["order"] == report["timing"]["order"] == list(work)
        and doc["requests"]
        == {k: sha(t.request().encode("ascii")) for k, t in work.items()}
        and doc.keys()
        == {"schema", "binding", "order", "requests", "transcripts"},
        "stall roster or recording identity",
    )
    if historical:
        require(doc["schema"] == "wht/offline25-v1", "old ledger schema")
    else:
        require(doc["schema"] == ledger26.VERSION, "new ledger schema")
    require(
        ca.digest(folder / "reservation.json", 4_000_000)
        == sha(encode({k: v for k, v in doc.items() if k != "transcripts"}))
        and {p.name for p in folder.iterdir()}
        == {"reservation.json", "manifest.json"} | {k + ".txt" for k in work},
        "stall ledger inventory",
    )
    result = {}
    hashes = doc["transcripts"]
    require(hashes.keys() == work.keys(), "transcript roster")
    for name, t in work.items():
        path = folder / (name + ".txt")
        require(ca.digest(path, 4_000_000) == hashes[name], "stall trace identity")
        data = path.read_bytes()
        require(sha(data) == hashes[name], "stall trace drift")
        wire = data.decode("ascii")
        audited = (
            old_ref.audit(t, wire, request=t.request())
            if historical
            else new_ref.audit(t, wire, request=t.request())
        )
        old_ref.check(audited == report["timing"]["runs"][name], "audit readback")
        if t.stall_id:
            rows = [
                pace23._row(" ".join(line.split(" ")[:18]))
                for line in wire.splitlines()
                if line.startswith("E ")
            ]
            result[name] = recovery26.inspect(
                rows, set(audited["credited_ids"]), t.stall_ticks
            )
    require(ca.digest(manifest, 4_000_000) == digest, "manifest changed")
    for name in work:
        require(
            ca.digest(folder / (name + ".txt"), 4_000_000) == hashes[name],
            "final stall trace drift",
        )
    return result


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--baseline", type=Path, required=True)
    cli.add_argument("--previous", type=Path, required=True)
    cli.add_argument("--station", type=Path, nargs=5, required=True)
    cli.add_argument("--old-report", type=Path, required=True)
    cli.add_argument("--old-ledger", type=Path, required=True)
    cli.add_argument("--old-digest", required=True)
    cli.add_argument("--new-report", type=Path, required=True)
    cli.add_argument("--new-ledger", type=Path, required=True)
    cli.add_argument("--new-digest", required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        for folder in (args.old_ledger, args.new_ledger):
            source = ca.local(folder).resolve()
            require(not target.resolve().is_relative_to(source), "recovery output collision")
        paths = (args.baseline, args.previous, args.station)
        inputs = previous.prior.inputs(*paths)
        sources = {
            p.relative_to(ROOT).as_posix(): sha(p.read_bytes())
            for p in (Path(__file__), Path(recovery26.__file__), Path(new_ref.__file__))
        }
        source_plan = ROOT / "docs/EXPERIMENT-B14.26.md"
        sources["plan"] = sha(source_plan.read_bytes())
        old_hash = ca.digest(args.old_report, 4_000_000)
        new_hash = ca.digest(args.new_report, 4_000_000)
        streams = study20.streams(*paths)
        old_work = old.schedule(streams)
        new_work = new.schedule(streams)
        old_report = study18.loaded(args.old_report, old_hash)
        new_report = study18.loaded(args.new_report, new_hash)
        require(
            old_report["schema"] == "wht/hybrid25-v1"
            and new_report["schema"] == "wht/scan26-v1"
            and old_report["binding"]["inputs"] == new_report["binding"]["inputs"] == inputs
            and old_report["binding"]["sources"] == old.pins()
            and new_report["binding"]["sources"] == new.pins()
            and old_report["binding"]["controls"] == sha(encode(old_report["controls"]))
            and new_report["binding"]["controls"] == sha(encode(new_report["controls"])),
            "study binding",
        )
        old_result = _checked(
            args.old_ledger, args.old_digest, old_report, old_work, historical=True
        )
        new_result = _checked(
            args.new_ledger, args.new_digest, new_report, new_work, historical=False
        )
        require(len(old_result) == 6 and len(new_result) == 8, "stall population")
        controls = recovery26.ideal_controls()
        final_sources = {
            p.relative_to(ROOT).as_posix(): sha(p.read_bytes())
            for p in (Path(__file__), Path(recovery26.__file__), Path(new_ref.__file__))
        }
        final_sources["plan"] = sha(source_plan.read_bytes())
        require(
            previous.prior.inputs(*paths) == inputs
            and old.pins() == old_report["binding"]["sources"]
            and new.pins() == new_report["binding"]["sources"]
            and sources == final_sources
            and sources["plan"] == new.native26.PLAN
            and ca.digest(args.old_report, 4_000_000) == old_hash
            and ca.digest(args.new_report, 4_000_000) == new_hash,
            "changed inputs or code",
        )
        write_once(target, encode(dict(
            schema="wht/recovery26-v1",
            sources=sources,
            old_report=old_hash,
            new_report=new_hash,
            old_manifest=args.old_digest,
            new_manifest=args.new_digest,
            original=old_result,
            single_scan=new_result,
            controls=controls,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
        )))
        return 3
    except ArithmeticError as exc:
        logging.error("Recovery disagreement (%s).", exc)
        return 1
    except (*ERRORS, ImportError) as exc:
        logging.error("Recovery study refused (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
