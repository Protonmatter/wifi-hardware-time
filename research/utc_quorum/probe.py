"""Round-robin SNTP probe: per-server causal offset intervals over Wi-Fi.

Read-only. It sends standard NTP client queries and never touches the clock.
Each exchange yields a hard interval for (server - local) time:

    theta in [t3 - t4, t2 - t1]      width = round-trip delay

The midpoint is the usual NTP offset; it is only correct if the outbound and
return delays are equal. The script therefore reports delay next to every
offset, so a narrow-looking offset can never be read without its bound.

Usage:  python probe.py [--rounds 14] [--period 10] [--label TEXT] [--hop] [--prewake-ms N] [server ...]
        python probe.py --replay runs/<file>.jsonl
Exit 0 on completion. Exit 2 on refusal, a changed declaration during capture, or replay defects.

A capture writes four files under runs/: `<id>.manifest.json` before the first query (the
declaration: roster, pinned addresses, rounds, period, counter frequency), `<id>.jsonl` and
`<id>.conditions.jsonl` as it goes, and `<id>.complete.json` once both are closed (schema
`wht/ntp-run-complete-v1`: the rounds it ran and the SHA-256 of the bytes it wrote). A run
without the last one was interrupted and can never qualify.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import hashlib
import json
import platform
import random
import secrets
import socket
import sys
import time
from dataclasses import asdict
from pathlib import Path

from dataclasses import replace

from utc_quorum.conditions import snapshot
from utc_quorum.estimate import summarize
from utc_quorum.acceptance import PROFILES
from utc_quorum.evidence import completion_record, object_sha256
from utc_quorum.exchange import (MIN_PERIOD_S, QPC_HZ, RunError, Sample, client_rule_violation, defects, load_run, qpc_ns,
                                 query)
from utc_quorum.hop import default_gateway, hop_rtt, prewake
from utc_quorum.pacing import NIST_POLL_S, Pacer, argument_problem, nist_refusal, reserve_run
from utc_quorum.quorum import operator
from utc_quorum.report import run_summary
from utc_quorum.sources import exclusions

HERE = Path(__file__).resolve().parent
CONDITIONS_EVERY_S = 60.0     # between rounds, at least this long since the last snapshot
MANIFEST_SCHEMA = "wht/ntp-run-manifest-v1"
# What a capture does beyond the row schema. 2 (revision 2.2): each system-clock read is
# bracketed by counter reads (wq1_ns, wq4_ns); the pacing mark is taken after the send; a NIST
# address is queried at most once per 256 s; a completion record is written at close.
# 3 (revision 2.3): a snapshot's link identity is None unless the associated access point's
# address was read, and the completion record names the manifest's bytes.
# Manifests without the field are contract 1 (through revision 2.1).
CAPTURE_CONTRACT = 3
PACER_SPACING_S = MIN_PERIOD_S + 0.1   # 0.1 s over NIST's 4 s; the mark is taken after the query returns
LOCK_NAME = "probe.lock"
LOCK_HELD = ("another capture is running, or one ended without cleaning up: "
             "remove runs\\probe.lock if no capture is running")

DEFAULT_SERVERS = [
    "time-a.nist.gov",       # NIST Gaithersburg, the current W32Time source
    "time-a-wwv.nist.gov",   # NIST Fort Collins
    "time-a-b.nist.gov",     # NIST Boulder
    "tick.usno.navy.mil",    # USNO Washington
    "ntp2.usno.navy.mil",    # USNO
    "time.cloudflare.com",
    "time.apple.com",
    "time.google.com",
    "time.facebook.com",
    "time.windows.com",
]


def code_hashes(root: Path) -> dict[str, str]:
    files = [root / "probe.py", *sorted((root / "utc_quorum").glob("*.py"))]
    return {f.relative_to(root).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}


def acquire_lock(runs_dir: Path) -> Path:
    """Create `runs_dir/probe.lock` exclusively and return its path. FileExistsError when another
    capture holds it, or one ended without cleaning up. Two captures at once would pace
    independently, so together they could query one server faster than the minimum spacing."""
    path = Path(runs_dir) / LOCK_NAME
    with open(path, "x", encoding="utf-8"):
        pass
    return path


def release_lock(path: Path) -> None:
    Path(path).unlink(missing_ok=True)


def nist_spacing(pacer: Pacer, targets: dict[str, str]) -> Pacer:
    """Require 256 s between queries to any address a NIST name resolved to, and return the
    pacer. A round's order is shuffled, so the period alone does not keep one host's queries
    256 s apart (last in one round, first in the next)."""
    for name, address in targets.items():
        if operator(name) == "nist.gov":
            pacer.require(address, NIST_POLL_S)
    return pacer


def build_pacer(targets: dict[str, str]) -> Pacer:
    """The pacer every capture uses: 4.1 s per address, 256 s per NIST address. It takes the
    targets and nothing else: there is no parameter to relax either spacing (spec decision D7)."""
    return nist_spacing(Pacer(PACER_SPACING_S), targets)


def build_manifest(*, run_id: str, started_utc: str, args: dict, period_s: float, rounds: int,
                   targets: dict[str, str], label: str, qpc_hz: int, python: str,
                   code_sha256: dict[str, str], profile: dict[str, str] | None = None) -> dict:
    """The run's manifest. It holds the pinned server addresses and nothing else address-like,
    and never the per-run salt: with the salt, a 48-bit link hash could be reversed to the
    access point's address, so the salt lives only in memory for the run. `profile` (`id` and
    `sha256` of its definition, see `declared_profile`) names the acceptance profile the capture
    was made for; a result under any other is exploratory."""
    manifest = dict(schema=MANIFEST_SCHEMA, capture_contract=CAPTURE_CONTRACT, run_id=run_id, started_utc=started_utc,
                    args=args, period_s=period_s, rounds=rounds,
                    servers=[{"server": n, "ip": ip} for n, ip in targets.items()],
                    label=label, ifaces=[], qpc_hz=qpc_hz, python=python, code_sha256=code_sha256)
    if profile is not None:
        manifest["profile"] = dict(profile)
    return manifest


def declared_profile(name: str | None) -> tuple[dict[str, str] | None, str | None]:
    """(what the manifest records for `--profile name`, None), or (None, why it is refused).
    A capture records the QPC timescale, so only a declared profile on that timescale can be
    named. No name is no declaration: (None, None)."""
    if name is None:
        return None, None
    if name not in PROFILES:
        return None, f"refused: {name} is not a declared profile"
    if PROFILES[name]["timescale"] != "qpc":
        return None, (f"refused: {name} is for the {PROFILES[name]['timescale']} timescale; "
                      "a capture records the QPC timescale")
    return dict(id=name, sha256=object_sha256(PROFILES[name])), None


def start_run(runs_dir: Path, now: time.struct_time, *, args: dict, targets: dict[str, str], period_s: float,
              rounds: int, label: str, root: Path = HERE, profile: dict[str, str] | None = None) -> tuple[str, str]:
    """Reserve a run id, write its manifest, and return (run id, salt). The salt is made here,
    per run, and returned only to the caller's memory; it is never written."""
    run_id = reserve_run(runs_dir, time.strftime("%Y%m%dT%H%M%SZ", now))   # exclusive: never reused
    salt = secrets.token_hex(16)   # link identity is only ever a salted hash
    manifest = build_manifest(run_id=run_id, started_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", now), args=args,
                              period_s=period_s, rounds=rounds, targets=targets, label=label, qpc_hz=QPC_HZ,
                              python=platform.python_version(), code_sha256=code_hashes(root), profile=profile)
    with (Path(runs_dir) / f"{run_id}.manifest.json").open("x", encoding="utf-8") as mf:
        mf.write(json.dumps(manifest, indent=2) + "\n")
    return run_id, salt


def capture(*, targets: dict[str, str], rounds: int, period_s: float, timeout: float, label: str,
            prewake_ms: float, gateway: str | None, query_fn, pacer, clock, sleep, out, cond, hop_out,
            snapshot_fn, hop_fn, prewake_fn, qpc_fn, shuffle=random.shuffle,
            round_clock: dict[str, int] | None = None) -> dict[str, list[Sample]]:
    """The capture loop, with every collaborator passed in.

    `targets` maps name -> pinned address. For each query: `pacer.wait(address)`, the pre-wake
    (if any), `query_fn`, then `pacer.sent(address)` whether or not the query raised: the mark
    is never earlier than the send, so time a query loses before its packet leaves cannot
    shorten the next gap. A kiss-o'-death silences the address for
    the rest of the run, so no name that resolved to it is queried again. Rows go to `out`,
    conditions snapshots (`snapshot_fn()`) to `cond` between rounds, hop timings to `hop_out`
    (None: no hop timing). Returns name -> samples.
    """
    samples: dict[str, list[Sample]] = {n: [] for n in targets}
    silenced: set[str] = set()      # addresses that sent a kiss-o'-death
    hop_ports: tuple[int, ...] = (53, 80, 443)   # narrowed to the port that answered, or () once ICMP was used

    def record_conditions() -> float:
        cond.write(json.dumps(snapshot_fn()) + "\n")
        cond.flush()
        return clock()

    last_snap = record_conditions()
    for rnd in range(rounds):
        # Even an empty round consumes a period after every address has been silenced.
        if round_clock is not None:
            mark = qpc_fn()
            if rnd == 0:
                round_clock["first_ns"] = mark
            round_clock["last_ns"] = mark
        started = clock()
        order = [n for n in targets if targets[n] not in silenced]
        shuffle(order)  # no server always follows the same neighbour
        for name in order:
            address = targets[name]
            if address in silenced:      # another name at this address was told to stop this round
                continue
            pacer.wait(address)          # spacing per resolved address, from the actual send times
            if gateway and prewake_ms > 0:   # before query_fn reads its own t1/q1
                prewake_fn(gateway)
                sleep(prewake_ms / 1e3)
            try:
                s = query_fn(name, address, rnd, timeout, label=label)
            finally:
                pacer.sent(address)      # after the send, never before it: the next gap can only be longer
            samples[name].append(s)
            out.write(json.dumps(asdict(s)) + "\n")
            if s.error.startswith("kiss"):
                silenced.add(address)    # the server asked us to stop
            sleep(0.05)
        out.flush()  # a long run stays readable, and survives an interruption
        if hop_out is not None:   # after the round's queries, before the period sleep
            t_ns = qpc_fn()
            rtt, method = hop_fn(gateway, hop_ports) if gateway else (None, None)
            if method == "icmp":
                hop_ports = ()
            elif method:
                hop_ports = (int(method.split(":")[1]),)
            hop_out.write(json.dumps(dict(round=rnd, t_ns=t_ns, rtt_s=rtt, method=method)) + "\n")
            hop_out.flush()
        # between rounds only, never between a round's queries; counted in the round's time
        if rnd < rounds - 1 and clock() - last_snap >= CONDITIONS_EVERY_S:
            last_snap = record_conditions()
        sleep(max(0.0, period_s - (clock() - started)))
    if round_clock is not None:
        round_clock["end_ns"] = qpc_fn()
    record_conditions()
    return samples


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("servers", nargs="*", default=DEFAULT_SERVERS)
    ap.add_argument("--rounds", type=int, default=14)
    ap.add_argument("--period", type=float, default=10.0,
                    help="seconds between rounds; NIST asks for 4 s or more per server, and 256 s or more per host")
    ap.add_argument("--timeout", type=float, default=1.5)
    ap.add_argument("--label", default="", help="text stored on every sample and in the manifest")
    ap.add_argument("--hop", action="store_true",
                    help="time the Wi-Fi hop to the default gateway each round (<run>.hop.jsonl)")
    ap.add_argument("--prewake-ms", type=float, default=0.0,
                    help="send a datagram to the gateway, then wait this long, before each query")
    ap.add_argument("--replay", type=Path,
                    help="re-evaluate a recorded run; sends nothing")
    ap.add_argument("--profile", default=None,
                    help="the acceptance profile this capture is for, recorded in the manifest; "
                         "a result under any other profile is then exploratory")
    args = ap.parse_args(argv)
    # Resolve the output location at invocation. An isolated entry point may
    # use a temporary directory while hashing the original imported code.
    root = Path(__file__).resolve().parent if root is None else Path(root)

    if args.replay:
        loaded, warnings = load_run(args.replay)
        bad = defects(warnings)
        for w in warnings:
            print(f"warning: {w}" if w not in bad else w, file=sys.stderr)
        if bad:
            print(f"error: {args.replay.name} has defects; nothing is summarized", file=sys.stderr)
            return 2
        samples: dict[str, list[Sample]] = {}
        for s in loaded:
            samples.setdefault(s.server, []).append(s)
        report(samples, args.replay)
        return 0

    problem = (argument_problem(period=args.period, timeout=args.timeout, prewake_ms=args.prewake_ms,
                                rounds=args.rounds)
               or client_rule_violation(args.period, len(args.servers)))
    if problem:
        print(f"probe: {problem}", file=sys.stderr)
        return 2
    refusal = nist_refusal(args.servers, args.period)   # before any DNS lookup or file creation; no override
    refusal = refusal or declared_profile(args.profile)[1]
    if refusal:
        print(refusal, file=sys.stderr)
        return 2

    runs = root / "runs"
    runs.mkdir(exist_ok=True)
    try:
        lock = acquire_lock(runs)        # before any query, and before any lookup or run file
    except FileExistsError:
        print(LOCK_HELD, file=sys.stderr)
        return 2
    try:
        _capture_run(args, runs)
    except RunError as exc:
        print(f"probe: {exc}", file=sys.stderr)
        return 2
    finally:
        release_lock(lock)
    return 0


def _capture_run(args: argparse.Namespace, runs: Path) -> Path:
    """Resolve, reserve, write the manifest and capture; called with the lock held."""
    targets: dict[str, str] = {}
    for name in args.servers:
        try:
            targets[name] = str(socket.getaddrinfo(name, 123, socket.AF_INET)[0][4][0])
        except OSError as exc:
            print(f"skip {name}: {exc}")
    run_id, salt = start_run(runs, time.gmtime(), args={k: str(v) if isinstance(v, Path) else v
                                                         for k, v in vars(args).items()},
                             targets=targets, period_s=args.period, rounds=args.rounds, label=args.label,
                             profile=declared_profile(args.profile)[0])
    out = runs / f"{run_id}.jsonl"
    manifest_path = runs / f"{run_id}.manifest.json"
    manifest_digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    gateway = default_gateway() if (args.hop or args.prewake_ms > 0) else None  # in memory only
    if (args.hop or args.prewake_ms > 0) and gateway is None:
        print("warning: default gateway not found; hop rows will be null and pre-wake is skipped", file=sys.stderr)
    hop_file = (runs / f"{run_id}.hop.jsonl").open("x", encoding="utf-8") if args.hop else contextlib.nullcontext()
    round_clock: dict[str, int] = {}
    with out.open("a", encoding="utf-8") as fh, \
            (runs / f"{run_id}.conditions.jsonl").open("x", encoding="utf-8") as cond, hop_file as hop_fh:
        samples = capture(targets=targets, rounds=args.rounds, period_s=args.period, timeout=args.timeout,
                          label=args.label, prewake_ms=args.prewake_ms, gateway=gateway, query_fn=query,
                          pacer=build_pacer(targets), clock=time.monotonic, sleep=time.sleep, out=fh, cond=cond,
                          hop_out=hop_fh, snapshot_fn=functools.partial(snapshot, salt), hop_fn=hop_rtt,
                          prewake_fn=prewake, qpc_fn=qpc_ns, round_clock=round_clock)
    # Only a capture that returned reaches this line; the files are closed, so these are their final bytes.
    record = completion_record(run_id=run_id, rounds_completed=args.rounds, rows=sum(map(len, samples.values())),
                               run_path=out, conditions_path=runs / f"{run_id}.conditions.jsonl",
                                manifest_path=manifest_path, round_clock=round_clock)
    if record["manifest_sha256"] != manifest_digest:
        raise RunError("the manifest changed during capture. No completion record was written.")
    if not record["run_sha256"] or not record["conditions_sha256"]:
        raise RunError("could not hash the completed files. No completion record was written.")
    with (runs / f"{run_id}.complete.json").open("x", encoding="utf-8") as done:
        done.write(json.dumps(record, indent=2) + "\n")
    report(samples, out)
    return out


def _ms(x: float) -> str:
    return f"{x * 1e3:8.3f}"


def report(samples: dict[str, list[Sample]], out: Path) -> None:
    excluded = exclusions([s for rows in samples.values() for s in rows])
    ests = [replace(e, independent=e.server not in excluded) for e in (summarize(n, samples[n]) for n in samples) if e]
    ests.sort(key=lambda e: e.half_width_s)
    print(f"\n{'server':22}{'st':>3}{'n':>4}{'dmin ms':>9}{'dmed ms':>9}"
          f"{'offset ms':>10}{'+/- ms':>9}{'spread':>9}{'slope':>7}")
    for e in ests:
        print(f"{e.server:22}{e.stratum:>3}{e.n:>4}{_ms(e.delay_min_s):>9}{_ms(e.delay_med_s):>9}"
              f"{_ms(e.offset_s):>10}{_ms(e.half_width_s):>9}{_ms(e.offset_spread_s):>9}"
              f"{e.slope:>7.2f}{'  (smeared)' if e.smeared else ''}")
    for name in samples:
        bad = [s.error for s in samples[name] if not s.ok]
        if bad:
            print(f"  {name}: {len(bad)} failed ({', '.join(sorted(set(bad)))})")

    for name, reason in excluded.items():
        print(f"  excluded from voting: {name} ({reason})")

    print()
    for line in run_summary(ests, samples):
        print(line)
    print(f"samples: {out}")


if __name__ == "__main__":
    sys.exit(main())
