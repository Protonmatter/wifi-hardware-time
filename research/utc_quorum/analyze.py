"""Window-by-window quorum analysis of a recorded probe run. Sends nothing.

A single summary of an hour hides whether agreement is repeatable. This cuts
the run into fixed windows, lets each window stand alone (its own minimum-
delay exchange per server, its own vote), and judges how often and how
tightly a quorum forms against a versioned acceptance profile. Every window
stays in the denominator. The result is written under results/ and an
existing result is never overwritten.

Usage:  python analyze.py runs/<file>.jsonl [--window 60] [--profile wht/utc-quorum-acceptance-v1] [--campaign]
Exit code: 0 a pass with nothing held against it: every criterion PASS, the declared window, a
profile declared before the run, and every run precondition met. What it is a pass of is the
result's `qualification`: `campaign` for a run with its manifest, link record and completion
record (`qualifying` is true for this and for nothing else), `legacy replay` for a schema v1 run,
which has none of them and is scored on its rows alone. Only --campaign can set campaign_pass.
It requires a named QPC profile, at least three agreeing operators, a bound manifest and the
capture's roster and timing evidence. 1 any FAIL. 2 the run cannot be judged (a --window that
is not a usable width, an empty
or unparseable run, a `defect:` warning, a profile that does not fit the run's timescale, a
manifest or completion record that cannot be read, is of an unknown schema or capture contract,
or is for another run; rows that contradict the manifest; a completion record whose run bytes,
conditions bytes, manifest bytes, row count or round count disagree with what is on disk;
conditions snapshots out of order or far outside the run; or any error while loading, evaluating,
measuring or storing; no result is written). 3 no FAIL, and not a pass: the result is
exploratory, a criterion has no data or no declared limit, or a run precondition is unmet (fewer
than 30 judged windows; a schema v2 run without a manifest, a completion record, a capture
contract that establishes the access point's identity, or link evidence covering every window; a
run short of its declared rounds; a legacy replay under --campaign).
The line `qualification: ...` and the result's `qualification` field say the same thing in words.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from utc_quorum import evidence, report
from utc_quorum.conditions import check_link_ids
from utc_quorum.acceptance import (MIN_WINDOWS, PROFILES, below_minimum, judge, judged_windows, measure, min_agreeing,
                                   outcome, store_result)
from utc_quorum.exchange import RunError, defects, load_run, truncated
from utc_quorum.sources import exclusions
from utc_quorum.windows import evaluate, grid, timescale_of

HERE = Path(__file__).resolve().parent
ENTRY_POINTS = ("analyze.py", "compare.py", "probe.py")


def main(argv: list[str] | None = None, results_dir: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--window", type=float, default=60.0, help="seconds per window")
    ap.add_argument("--profile", default="wht/utc-quorum-acceptance-v1", choices=sorted(PROFILES))
    ap.add_argument("--campaign", action="store_true",
                    help="require a named QPC profile, at least three agreeing operators and bound campaign evidence")
    args = ap.parse_args(argv)
    if not math.isfinite(args.window) or args.window <= 0:
        print(f"error: --window {args.window!r} must be a finite number above zero", file=sys.stderr)
        return 2
    try:
        return _analyze(args, HERE / "results" if results_dir is None else Path(results_dir))
    except RunError as exc:    # a reason written to be printed: it names what is wrong, never a value
        print(f"error: cannot judge this run: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:   # a crash must never look like a FAIL (exit 1)
        print(f"cannot judge this run: {type(exc).__name__}", file=sys.stderr)
        return 2


def _analyze(args: argparse.Namespace, results_dir: Path) -> int:
    profile = PROFILES[args.profile]
    # Each file is read once: what is parsed below is byte for byte what the result's digests name.
    stem = args.run.name.removesuffix(".jsonl")
    paths = dict(manifest=args.run.with_name(f"{stem}.manifest.json"),
                 conditions=args.run.with_name(f"{stem}.conditions.jsonl"),
                 completion=args.run.with_name(f"{stem}.complete.json"))
    raw = args.run.read_bytes()
    beside = {name: evidence.read_bytes(path) for name, path in paths.items()}
    digests = {name: evidence.sha256(data) for name, data in beside.items()}
    samples, warnings = load_run(args.run, raw)
    bad = defects(warnings)
    if bad:
        print(f"error: {args.run.name} has defects and cannot be judged:", file=sys.stderr)
        for w in bad:
            print(f"  {w}", file=sys.stderr)
        return 2
    if not samples:
        print(f"error: {args.run} holds no readable exchanges", file=sys.stderr)
        return 2
    timescale = timescale_of(samples)
    if timescale != profile["timescale"]:
        print(f"error: profile {args.profile} is for the {profile['timescale']} timescale; "
              f"this run is on the {timescale} timescale", file=sys.stderr)
        return 2

    grid(samples, args.window)     # the window grid is validated before any span or window is walked
    manifest = evidence.json_object(beside["manifest"], "the manifest")
    evidence.check_against_manifest(samples, manifest, run_id=stem)
    declared = evidence.declared_profile(manifest)
    run_sha = evidence.sha256(raw) or ""
    record = evidence.json_object(beside["completion"], "the completion record")
    completion, completion_reasons = evidence.completion(
        samples, manifest, record, run_sha256=run_sha,
        truncated=truncated(warnings),
        bound=dict(run_id=stem, conditions_sha256=digests["conditions"], manifest_sha256=digests["manifest"]))
    through = evidence.schedule_end(samples, manifest, record, completion_reasons)
    if completion_reasons and completion == "complete":
        completion = "incomplete"
    snaps, cond_warnings = report.load_conditions(paths["conditions"], beside["conditions"]) \
        if beside["conditions"] is not None else ([], [])
    warnings += cond_warnings
    contract_three = bool(manifest and manifest.get("capture_contract") == 3)
    if contract_three:
        check_link_ids(snaps)
    start_ns = report.run_start_ns(samples, manifest, strict=contract_three and timescale == "qpc")
    period = report.poll_period(samples, manifest)
    invalid, unreadable = report.invalidation(samples, snaps, period, args.window, through_ns=through)
    excluded = exclusions(samples)

    results, tail = evaluate(samples, args.window, invalid=invalid, through_ns=through)
    invalid = report.clip_invalidation(invalid, len(results))   # the incomplete tail is not a judged window
    qpc = timescale == "qpc"
    unknown = report.link_unknown(samples, snaps, period, args.window, through_ns=through) - set(invalid) if qpc else set()
    skip = profile["skip_acquiring"]
    minimum = min_agreeing(profile)
    measured = measure(results, skip_acquiring=skip, min_agreeing=minimum)
    below = below_minimum(results, skip_acquiring=skip, min_agreeing=minimum)
    verdicts = judge(measured, profile["criteria"])
    formed = sum(r.formed for r in results)
    judged = judged_windows(results, skip_acquiring=skip)
    declared_late = report.exploratory(profile["declared_utc"], start_ns)
    reasons = report.run_reasons(declared_late=declared_late, window_s=args.window, judged=judged,
                                 min_windows=MIN_WINDOWS, qpc=qpc, readable_snapshots=len(snaps) - unreadable,
                                 link_unknown=len(unknown), windows=len(results), completion=completion_reasons,
                                 other_profile=evidence.profile_mismatch(declared, args.profile, profile))
    legacy_replay = timescale != "qpc"     # schema v1: captured before manifests and completion records existed
    if args.campaign and legacy_replay:
        reasons.append(report.NOT_A_CAMPAIGN)
    if args.campaign and qpc:
        reasons += evidence.campaign_reasons(manifest, record, declared, minimum)
        if cond_warnings:
            reasons.append(evidence.P + "unparseable conditions snapshots in a campaign")
    code = outcome(verdicts, insufficient=report.is_insufficient(reasons), exploratory=report.is_exploratory(reasons))
    legacy = report.legacy_widths(samples)
    contract = manifest.get("capture_contract") if manifest else None
    contract = contract if type(contract) is int else None

    print(report.summary_line(args.run.name, samples, len(results), args.window))
    for line in (*report.agreement_lines(results, skip_acquiring=skip), *report.server_lines(samples),
                 *report.acceptance_lines(measured, profile["criteria"], verdicts,
                                          profile_id=args.profile, declared_utc=profile["declared_utc"],
                                          exploratory=declared_late)):
        print(line)
    for line in reasons[1 if declared_late else 0:]:     # the first is already in the acceptance lines
        print(line)
    if below:
        print(f"agreement below the declared minimum of {minimum} operators in {below} of {judged} judged windows")
    if legacy:
        print(report.LEGACY_LINE)

    print(f"\nprofile: {args.profile}")
    print(f"tail: {len(tail)} exchanges in the incomplete last window, not judged")
    if snaps:
        print(f"snapshots unreadable (dropped before link events): {unreadable}")
    print(f"invalidated windows: {len(invalid)}" if invalid else "invalidated windows: none")
    for index, reason in sorted(invalid.items()):
        print(f"  window {index}: {reason}")
    print(f"sources excluded from voting: {len(excluded)}" if excluded else "sources excluded from voting: none")
    for server, reason in sorted(excluded.items()):
        print(f"  {server}: {reason}")
    if manifest is None and legacy_replay:
        print(f"completion: {completion} (legacy replay: no manifest was written for this run)")
    else:
        print(f"completion: {completion}" + (" (legacy replay)" if legacy_replay else ""))
    print(f"capture contract: {contract if contract is not None else 'not recorded'}")
    for w in warnings:
        print(f"warning: {w}")

    payload = report.result_payload(
        run_path=args.run, profile_id=args.profile, profile=profile, window_s=args.window, measured=measured,
        verdicts=verdicts, n_windows=len(results), n_formed=formed, n_tail=len(tail), invalid=invalid,
        unreadable=unreadable, warnings=warnings, code=report.code_hashes(HERE / "utc_quorum"),
        exploratory=report.is_exploratory(reasons), outcome=code, judged_windows=judged,
        min_windows=MIN_WINDOWS, reasons=reasons, legacy_widths=legacy, completion=completion,
        legacy_replay=legacy_replay, link_unknown_windows=len(unknown), excluded_sources=excluded,
        capture_contract=contract, run_sha256=run_sha, inputs=digests,
        min_agreeing=minimum, windows_below_min_agreeing=below, campaign_mode=args.campaign,
        declared_profile=declared,
        entry_points={name: evidence.file_sha256(HERE / name) or "" for name in ENTRY_POINTS})
    if through is not None and record is not None:
        payload["round_clock"] = record["round_clock"]
        minutes = (through - record["round_clock"]["first_ns"]) / 60e9
        print(f"first to last scheduled round: {minutes:.3f} min including any silent rounds")
    path, alternate = store_result(results_dir, stem, args.profile, payload)
    if alternate:
        print("a different result for this run and profile already exists; "
              "the new one is written beside it, not over it")
    print(f"result: {path}")
    if qpc:
        print(f"campaign_pass: {payload['campaign_pass']} (requires --campaign)")
    print(report.qualification_line(code, verdicts, reasons, legacy_replay))
    return code


if __name__ == "__main__":
    sys.exit(main())
