"""B14.27A. Generated finality controls and a source-contract audit."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import logging
from pathlib import Path

from clock_observer import capture, dependency26 as prior, finality27 as model
from clock_observer import joint_replay, station_handoff
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.labels22 import check
from verification import clock_archive as ca, dependency26 as old, study18

PLAN = "41634d58245ce8ea3f74dd35cf711191eb93e55d4430771954d173044f9d225d"
ROOT = Path(__file__).resolve().parents[1]


def pins() -> dict:
    doc = ROOT / "docs/EXPERIMENT-B14.27.md"
    station_handoff.require(sha(doc.read_bytes()) == PLAN, "B14.27 plan drift")
    paths = (
        Path(__file__), Path(model.__file__), Path(prior.__file__),
        Path(capture.__file__), Path(joint_replay.__file__),
        Path(study18.__file__), Path(old.__file__),
        Path(station_handoff.__file__),
        ROOT / "verification/receiver25.cpp",
        ROOT / "utc_quorum/windows.py",
    )
    return dict(
        plan=PLAN,
        files={p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in paths},
        previous=old.pins(),
    )


def capabilities() -> list[dict]:
    """Repository contract inventory. Absence here is not a device-wide proof."""
    return [
        dict(
            name="Windows adjustment observer",
            paths=["clock_observer/capture.py:Windows.sample"],
            supplied="QPC brackets, precise wall reads, clock adjustment and availability time",
            missing="station anchor identity, radio continuity witness and final notice watermark",
        ),
        dict(
            name="Archived station input",
            paths=["verification/study18.py:read_all",
                   "clock_observer/joint_replay.py:windows"],
            supplied="hashed session roster, accepted points, missing records and derived epochs",
            missing="authenticated later retractions and a complete effective-time watermark",
        ),
        dict(
            name="Local receiver fixture",
            paths=["verification/receiver25.cpp:Batch::observe"],
            supplied="process-local withdrawal and known-loss ordering",
            missing="durable external notice delivery and station-source finality",
        ),
        dict(
            name="Independent UTC quorum",
            paths=["utc_quorum/windows.py:_vote_qpc"],
            supplied="conditional independent time votes and conservative bounds",
            missing="radio clock epoch certification or Qualcomm capture identity",
        ),
    ]


def _truth(record: prior.Record, notice: prior.Notice | None) -> bool:
    """Separate simple truth rule for one fully delivered generated notice."""
    if notice is None:
        return True
    scope = (
        (notice.session, record.session),
        (notice.incarnation, record.incarnation),
        (notice.epoch, record.epoch),
    )
    if any(a is not None and a != b for a, b in scope):
        return True
    if any(a is None for a, _ in scope):
        return False
    if notice.kind in ("loss", "unknown"):
        return False
    if notice.kind == "break":
        if notice.first is None or notice.last is None:
            return False
        return not (notice.first <= record.span[1] and record.span[0] <= notice.last)
    if notice.identity is None:
        return False
    names = (
        {x.identity for x in record.observations}
        if notice.kind == "anchor"
        else {x.identity for x in record.continuity}
    )
    return notice.identity not in names


def controls() -> dict:
    record = old.example()
    issuer = frozenset(("generated-source",))
    issue = prior.IssueProof(record.digest, 0, "generated-source", True, True)
    outcomes: Counter[str] = Counter()
    checked = approved = unsafe = safe_refusal = 0
    kinds = ("none", "anchor", "witness", "break", "loss", "unknown", "unrelated")
    positions = (
        record.span[0] - 1, record.span[0], record.x + 500_000,
        record.span[1], record.span[1] + 1,
    )
    for kind in kinds:
        for position in positions:
            for watermark in (record.span[1] - 1, record.span[1], record.span[1] + 1):
                ledger = prior.Ledger(4)
                notice = None
                if kind != "none":
                    name = (
                        "future" if kind == "anchor" else
                        "continuity" if kind == "witness" else
                        "other" if kind == "unrelated" else None
                    )
                    actual_kind = "anchor" if kind == "unrelated" else kind
                    notice = prior.Notice(
                        1, record.cutoff + 10, actual_kind,
                        record.session, record.incarnation, record.epoch,
                        name,
                        position if kind == "break" else None,
                        position if kind == "break" else None,
                    )
                    ledger = ledger.append(notice)
                claim = replace(
                    model.assertion(record, ledger, "generated-source", record.cutoff + 20),
                    final_effective_through=watermark,
                )
                cover = prior.Coverage(1, ledger.head, "generated-source", True)
                result = model.decide(
                    record, ledger, issue, cover, claim, issuer,
                    "app", "write", record.cutoff + 100, ledger.head,
                )
                truth = _truth(record, notice) and watermark >= record.span[1]
                checked += 1
                approved += int(result.allowed)
                unsafe += int(result.allowed and not truth)
                safe_refusal += int(truth and not result.allowed)
                outcomes[result.reason] += 1
    check(checked == 105 and approved > 0 and safe_refusal == 0 and unsafe == 0,
          "generated finality disagreement")
    hidden = prior.Notice(
        1, record.cutoff + 101, "break", record.session,
        record.incarnation, record.epoch,
        first=record.x + 500_000, last=record.x + 500_000,
    )
    worlds = model.indistinguishable(record, prior.Ledger(4), hidden)
    check(
        worlds["delivered_world"] == worlds["withholding_world"]
        and worlds["different_truth"],
        "indistinguishable histories",
    )
    return dict(
        cases=checked,
        conditional_approvals=approved,
        unsafe_approvals=unsafe,
        safe_refusals=safe_refusal,
        reasons=dict(sorted(outcomes.items())),
        omission_worlds=worlds,
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = cli.add_mutually_exclusive_group(required=True)
    modes.add_argument("--simulate", action="store_true")
    modes.add_argument("--archive", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        station_handoff.require((a.digest is None) == a.simulate, "mode")
        source = pins()
        older = None
        if a.archive is not None:
            path = ca.local(a.archive)
            station_handoff.require(target.resolve() != path.resolve(), "output collision")
            older = study18.loaded(path, a.digest)
            station_handoff.require(
                older["schema"] == prior.VERSION
                and older["sources"] == old.pins()
                and older["archived"] is not None,
                "original archive identity",
            )
        examples = controls()
        station_handoff.require(source == pins(), "source drift")
        if a.archive is not None:
            station_handoff.require(ca.digest(a.archive, 4_000_000) == a.digest,
                                    "archive changed")
        write_once(target, encode(dict(
            schema="wht/finality27-result-v1",
            sources=source,
            controls=examples,
            capability_audit=capabilities(),
            prior_archive=a.digest if a.archive is not None else None,
            geometry=None if older is None else older["archived"],
            real_finality_assertions=0,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
        )))
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Finality model disagreement (%s).", exc)
        return 1
    except (*ERRORS, ImportError) as exc:
        logging.error("Finality study refused (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
