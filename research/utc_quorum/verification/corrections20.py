"""B14.20B. Replay generated chronology or audit hash-pinned local archives."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import inspect
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile

from clock_observer.capture import encode, sha, write_once
from clock_observer.clock_closure import number
from clock_observer.consumer_report import ERRORS
from clock_observer.correction20 import (
    Change,
    Frontier,
    Guarantee,
    Origin,
    contradicted,
    read,
)
from clock_observer.station_handoff import require
from verification import clock_archive as ca
from verification.producer_audit import BASE

PLAN = Path(__file__).parents[1] / "docs" / "EXPERIMENT-B14.20.md"
PLAN_SHA = "960b54808b0747752fed9de7ee9dfeb90fbc46ccf662aefdf3ed0cebedb64644"
SCANNER_SHA = "be540cd38cfffd6b9ee51a090f58ceab2a1bd331824039a50ea700e909f3e38e"
REPORTS = {
    "dispatch": (
        "4c17fbe51e26b6373f328de077638ee0471ec5ff069b99cb762c2798227dda1f",
        "7e5a8e460937593d18faa14d74d1ca45e4fa600de9d5513c60cc95e29d136d78",
        (
            "wmi_tbttoffset_update_eventid",
            "wmi_tbttoffset_ext_update_eventid",
            "wmi_vdev_tsf_report_eventid",
            "wmi_tsf_measurement_report_eventid",
        ),
    ),
    "handler": (
        "8900547888e7d4e7b53e9d137db1ef793abd6cb2a9a9b3365cfd65bfba11e865",
        "cb65fe597c9a010b373328e5894b375f8f80092883ba8bc3ebf9208781229489",
        (
            "adjusted_tsf_le",
            "ol_ath_tsf_offset_event_handler",
            "beacon buffer",
            "is null",
            "ignoring tsf offset event",
        ),
    ),
}
ADDED = {
    16851: ("beacon bank 2", ""),
    16852: ("beacon bank 2", ""),
    16853: ("beacon bank 1", ""),
    16854: ("beacon bank 1", ""),
    16994: ("beacon period and offset", "IIII"),
    22792: ("software beacon drift cumulative", "i"),
    22793: ("software beacon drift delta", "iii"),
    22874: ("group owner correction", "ii"),
    25042: ("automatic report context", ""),
    25043: ("automatic report delta", "III"),
    25044: ("automatic report delta", "III"),
}
# Keep the original scanner's first self-test anchor, plus prior positive controls.
LABELS = (
    "curr_qtime",
    "soc_timer:",
    "tsf_delay=",
    "tsf_1_offset",
    "tsf_2_offset",
    "update_tsf_offsets",
    "tsf_offset",
    "wlan_pdev_tsf_auto_report",
    *REPORTS["dispatch"][2],
    "adjusted_tsf_le",
    "ol_ath_tsf_offset_event_handler",
    "ignoring tsf offset event",
    "wmi_tbttoffset_update_event_handler",
    "cum_tsf_offset",
    "delta_offset",
    "delta_tsf",
    "cal_bcn_drift",
    "correct_tsf_for_go",
    "tsf_adjust",
    "adjust_tsf",
    "tsf_correction",
    "tsf_generation",
    "tsf_reset",
    "tsf_alloc",
    "tsf_realloc",
    "tsf_free",
    "tsf offset",
    "tsf adjusted",
    "tsf drift",
)


def pinned(path: Path, key: str, limit: int = 8 << 20) -> bytes:
    require(ca.digest(path, limit) == key, "archive pin")
    data = path.read_bytes()
    require(sha(data) == key, "changed input")
    return data


def contexts(data: bytes) -> dict[str, list[int]]:
    """Count literal spellings separately, including unaligned wide strings."""
    raw = data.lower()
    return {s: [raw.count(s.encode()), raw.count(s.encode("utf-16le"))] for s in LABELS}


def catalog(data: bytes) -> list[dict]:
    found: dict[int, dict] = {}
    for row in data.splitlines():
        head, _, rest = row.partition(b",")
        if not head.isdigit() or (n := int(head)) not in ADDED:
            continue
        role, sig = ADDED[n]
        require(
            n not in found and rest.startswith(sig.encode() + b",[ "), "catalog row"
        )
        found[n] = dict(id=n, role=role, arguments=len(sig), row_sha256=sha(row))
    require(found.keys() == ADDED.keys(), "catalog coverage")
    return [found[n] for n in sorted(found)]


def context_check(receipt: bytes, report: bytes, entry: str, kind: str) -> None:
    rows = receipt.splitlines()
    require(
        bool(rows)
        and rows[0] == b"sha256\t" + ca.DRIVER.encode()
        and sum(
            r.split(b"\t")[:1] == [entry.encode()]
            and r.split(b"\t")[2:] == [b"completed", b"complete"]
            for r in rows
        )
        == 1,
        "static receipt",
    )
    low = report.lower()
    require(all(s.encode() in low for s in REPORTS[kind][2]), "missing context")
    if kind == "handler":
        require(
            any(
                all(s.encode() in line for s in REPORTS[kind][2][2:])
                for line in low.splitlines()
            ),
            "beacon branch",
        )


def static(fixtures: Path, dispatch: Path, handler: Path, baseline: dict) -> dict:
    driver = pinned(fixtures / "qcwlanhmt8380.sys", ca.DRIVER)
    table = pinned(fixtures / "Data20.msc", ca.CATALOG)
    require(ca.definitions(table) == baseline["build"]["definitions"], "prior rows")
    for kind, path in (("dispatch", dispatch), ("handler", handler)):
        receipt, report, _ = REPORTS[kind]
        context_check(
            pinned(path.with_name("receipt.tsv"), receipt),
            pinned(path, report),
            path.name.partition(".")[0],
            kind,
        )
    return dict(
        driver=ca.DRIVER,
        catalog=ca.CATALOG,
        prior_rows=len(ca.ROLES),
        extra=catalog(table),
        driver_counts=contexts(driver),
        catalog_counts=contexts(table),
        receipts_checked=len(REPORTS),
        beacon_ignore_context=True,
        runtime_match_established=False,
    )


def scanner() -> bytes:
    """Specialize only the fixed marker list in the hash-checked B14.8A file reader."""
    code = ca.SOURCE.read_bytes()
    require(
        sha(code) == SCANNER_SHA
        and len(set(LABELS)) == len(LABELS) == 32
        and all(re.fullmatch("[a-z0-9_ :=]+", s) for s in LABELS),
        "scanner inputs",
    )
    start = code.index(b"constexpr View labels[] = {") + len(
        b"constexpr View labels[] = {"
    )
    return (
        code[:start]
        + json.dumps(LABELS)[1:-1].encode()
        + code[code.index(b"};", start) :]
    )


def pins() -> dict[str, str]:
    sources = {
        path.name: sha(path.read_bytes())
        for path in (
            PLAN,
            Path(__file__),
            Path(inspect.getfile(read)),
            ca.SOURCE,
            Path(ca.__file__),
            Path(__file__).with_name("producer_audit.py"),
            *(
                Path(inspect.getfile(fn))
                for fn in (number, require, encode, ca.compiler)
            ),
        )
    }
    require(sources[PLAN.name] == PLAN_SHA, "plan")
    sources["reader.cpp"] = sha(scanner())
    return sources


def compile_reader(work: Path, code: bytes) -> Path:
    cc = ca.compiler()
    if not cc or os.name != "nt" or Path(cc).name.lower() != "cl.exe":
        raise OSError("MSVC required")
    (work / "reader.cpp").write_bytes(code)
    exe = work / "reader.exe"
    subprocess.run(
        [
            cc,
            "/nologo",
            "/std:c++17",
            "/W4",
            "/WX",
            "/EHsc",
            "/O2",
            "reader.cpp",
            "/Fereader.exe",
            "advapi32.lib",
            "/link",
            "/Brepro",
        ],
        env={
            k: v
            for k, v in os.environ.items()
            if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
        },
        cwd=work,
        check=True,
        capture_output=True,
        timeout=90,
    )
    run = subprocess.run(
        [exe, "--self-test"], cwd=work, capture_output=True, timeout=15
    )
    if run.returncode or run.stdout or run.stderr:
        raise ArithmeticError("scanner controls")
    return exe


def reconcile(data: dict, old: dict) -> Counter[str]:
    hits = data["markers"]
    require(
        all(number(x) for x in (*data["status"], *data["header"], data["events"]))
        and data["status"] == [0, 0]
        and data["header"]
        == [
            old["header"][k]
            for k in ("clock_type", "perf_frequency_hz", "events_lost", "buffers_lost")
        ]
        and data["events"]
        == old["summary"]["events"]
        == sum(b[3] for b in data["buckets"])
        and set(hits) == set(LABELS)
        and all(number(n) and n <= data["events"] for n in hits.values())
        and all(hits[k] == old["markers"][k] for k in ca.MARKERS.intersection(LABELS))
        and len(data["selected"]) == old["selected"] <= 50000,
        "new scan vs archive",
    )
    counts: Counter[str] = Counter()
    for k, at, extended, encoded in data["selected"]:
        parsed = ca.decode(k, at, bytes.fromhex(encoded))
        require(
            parsed is not None and number(extended) and not extended,
            "unsupported selected record",
        )
        if parsed is not None:
            counts[parsed["kind"]] += 1
    require(counts == old["decoded"] and set(counts) <= set(ca.KINDS), "family counts")
    return counts


def traces(roots: list[Path], prior: dict) -> dict:
    roster = ca.inventory(roots)
    files = prior["files"]
    require(
        len(files) == 53 and {x.key for x in roster} == {f["sha256"] for f in files},
        "roster",
    )
    hits: Counter[str] = Counter()
    decoded: Counter[str] = Counter()
    delivered = lost = buffers = 0
    code = scanner()
    with tempfile.TemporaryDirectory() as temp:
        exe = compile_reader(Path(temp), code)
        image = sha(exe.read_bytes())
        for old in files:
            same = [x for x in roster if x.key == old["sha256"]]
            path = ca.local(same[0].path)
            require(
                [x.role for x in same] == old["copies"]
                and all(
                    x.side == old["side_sha256"] and x.size == old["size"] for x in same
                )
                and all(ca.same_bytes(path, x.path) for x in same[1:])
                and sha(exe.read_bytes()) == image
                and ca.digest(path, 2**31) == old["sha256"],
                "archive changed",
            )
            run = subprocess.run(
                [exe, path], cwd=temp, check=True, capture_output=True, timeout=240
            )
            require(not run.stderr and 0 < len(run.stdout) <= 24 << 20, "reader output")
            data = json.loads(run.stdout)
            decoded.update(reconcile(data, old))
            hits.update(data["markers"])
            delivered += data["events"]
            lost += data["header"][2]
            buffers += data["header"][3]
    require(roster == ca.inventory(roots) and scanner() == code, "roster drift")
    return dict(
        paths=len(roster),
        files=len(files),
        events=delivered,
        lost=lost,
        buffers_lost=buffers,
        hits=dict(hits),
        decoded=dict(decoded),
        outside_numeric_families=delivered - decoded.total(),
        scanner_sha256=sha(code),
        correction_schema_established=False,
    )


def controls() -> dict:
    """One common visible prefix. Both terminal histories are independently finalized."""
    origin = Origin(1, 0, 7, 41, 100)
    first = Change(origin, 42, 110, 120, 3000)
    prior = Frontier(origin, 42, 125, 130, True)
    grant = Guarantee(prior, 160, 135, 5000, True)
    decision, action = 140, 160
    held = read(
        origin, (first,), prior, decision, action, replace(grant, cumulative_ns=0)
    )
    live = read(origin, (first,), prior, decision, action, grant)
    later = Change(origin, 43, 150, 170, 5001)
    reverse = Change(origin, 44, 161, 171, -5001)
    final = Frontier(origin, 44, 180, 182, True)
    quiet = read(
        origin, (first,), replace(final, sequence=42), 190, action, retrospective=True
    )
    pulse = read(
        origin, (first, later, reverse), final, 190, action, retrospective=True
    )
    after = read(origin, (first, later, reverse), final, 190, 161, retrospective=True)
    rejected = []
    for name, changes, evidence, proof in (
        ("unseen_suffix", (first,), prior, None),
        ("omission", (), prior, grant),
        ("replay", (first, first), replace(prior, sequence=43), grant),
        ("loss", (first,), replace(prior, lost=1), grant),
        (
            "reset",
            (replace(first, origin=replace(origin, generation=8)),),
            prior,
            grant,
        ),
        ("wrong_bank", (replace(first, origin=replace(origin, bank=1)),), prior, grant),
        (
            "reordered",
            (first, replace(first, sequence=43, effect=111, ready=119)),
            replace(prior, sequence=43),
            grant,
        ),
        ("late_notification", (replace(first, ready=141),), prior, grant),
        ("decision_tie", (first,), prior, replace(grant, ready=140)),
        ("expired_before_use", (first,), prior, replace(grant, end=159)),
        ("untrusted", (first,), prior, replace(grant, trusted=False)),
    ):
        try:
            read(origin, changes, evidence, decision, action, proof)
        except ValueError:
            rejected.append(name)
        else:
            raise ArithmeticError("negative control accepted")
    if not (
        held.known_ns == quiet.known_ns == after.known_ns == 3000
        and held.residual_ns == 0
        and live.residual_ns == 5000
        and pulse.known_ns == 8001
        and not contradicted(live, quiet)
        and contradicted(live, pulse)
    ):
        raise ArithmeticError("chronology controls")
    return dict(
        decision=decision,
        action=action,
        last_confirmed=prior.through,
        first_hidden_effect=later.effect,
        first_hidden_ready=later.ready,
        known_ns=live.known_ns,
        guard_ns=live.residual_ns,
        quiet_ns=quiet.known_ns,
        pulse_ns=pulse.known_ns,
        reversed_ns=after.known_ns,
        pulse_invalidates_grant=True,
        rejected=rejected,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--simulate", action="store_true")
    for name in ("fixtures", "dispatch", "handler", "audit"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--roots", type=Path, nargs=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        ca.output_path(args.output)
        inputs = (args.fixtures, args.dispatch, args.handler, args.audit, args.roots)
        require(not any(inputs) if args.simulate else all(inputs), "mode")
        sources = pins()
        result: dict = dict(
            schema="wht/corrections20-v1",
            plan_sha256=PLAN_SHA,
            sources=sources,
            mode="generated" if args.simulate else "archive",
            controls=controls(),
            qualified=False,
            acquisition_authorized=False,
            publication_authorized=False,
        )
        if not args.simulate:
            baseline = json.loads(pinned(args.audit, BASE))
            require(
                all(
                    sources[k] == v
                    for k, v in baseline["sources"].items()
                    if k in sources
                ),
                "prior source drift",
            )
            result["baseline"] = BASE
            result["static"] = static(*inputs[:3], baseline)
            result["traces"] = traces(args.roots, baseline)
            require(
                result["static"] == static(*inputs[:3], baseline)
                and ca.digest(args.audit, 8 << 20) == BASE,
                "drift",
            )
        require(pins() == sources, "sources changed")
        write_once(ca.output_path(args.output), encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Correction control discrepancy.")
        return 1
    except (*ERRORS, subprocess.SubprocessError, RuntimeError) as exc:
        logging.error(
            "Correction study refused (%s). Check evidence pins, mode, MSVC and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
