"""B12 recorded pilot, known-truth scenarios and isolated controller rehearsal."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
from fractions import Fraction as F
import hashlib
import json
import logging
from pathlib import Path
import sys

from clock_observer import application as app, witness
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.joint import load_ntp
from utc_quorum.estimate import allowance_ns, endpoint, host_key
from utc_quorum.exchange import SCHEMA, Sample, load_run
from verification import application_fixture as sim, witness_review as wire

NS = app.NS


class Disagreement(ValueError):
    pass


def network_only(s: Sample, available: int) -> app.Exchange:
    """The adapter's numerical path never consumes local wall fields."""
    if s.schema != SCHEMA:
        raise ValueError("need raw counter endpoints")
    return app.Exchange(
        host_key(s.server),
        endpoint(s.ip),
        s.q1_ns,
        s.q4_ns,
        s.t2_ns,
        s.t3_ns,
        allowance_ns(s.root_delay_s, s.root_disp_s),
        available,
        s.stratum,
        s.leap,
        s.ok,
    )


def replay(
    rows: list[Sample],
    domain: app.Domain,
    roster: dict[str, str],
    continuous: list[bool],
) -> list[app.Snapshot]:
    engine = app.Clock(domain, roster)
    states = []
    for index, known in enumerate(continuous):
        cohort = tuple(network_only(s, s.q4_ns) for s in rows if s.round == index)
        if not cohort:
            raise ValueError("archived pilot requires every cohort")
        if engine.current.state != "invalid":
            cut = max(s.available for s in cohort)
            if not known:
                engine.current = app.Snapshot(domain, index + 1, "invalid", cut)
            else:
                engine.advance(domain, index, cut, cohort)
        states.append(engine.current)
    return states


def connected(snaps: list[dict], at: int, gap: int) -> bool:
    prefix = [s for s in snaps if s["q_ns"] <= at]
    return bool(
        prefix
        and at - prefix[-1]["q_ns"] <= gap
        and all(
            s["state"] == "connected"
            and s["link_id"]
            and s["link_id"] == prefix[0]["link_id"]
            for s in prefix
        )
        and all(b["q_ns"] - a["q_ns"] <= gap for a, b in zip(prefix, prefix[1:]))
    )


def pilot(path: Path) -> dict:
    # Legacy replay is a file integrity check and retrospective comparator.
    # Neither its windows nor any wall-based flags enter the application fit.
    archived = load_ntp(path, 60)
    raw = path.read_bytes()
    conditions = path.with_suffix(".conditions.jsonl").read_bytes()
    manifest = path.with_suffix(".manifest.json").read_bytes()
    if any(
        sha(blob) != archived.hashes[name]
        for name, blob in (
            ("raw", raw),
            ("conditions", conditions),
            ("manifest", manifest),
        )
    ):
        raise ValueError("pilot changed")
    rows, warnings = load_run(path, raw)
    if (
        warnings
        or not rows
        or any(not s.ok or s.wq1_ns < 0 or s.wq4_ns < 0 for s in rows)
    ):
        raise ValueError("need complete successful bracketed pilot")
    meta = json.loads(manifest)
    roster = {host_key(s["server"]): endpoint(s["ip"]) for s in meta["servers"]}
    if len(roster) != len(meta["servers"]):
        raise ValueError("duplicate pilot name")
    domain = app.Domain("archive-session", "unattested-boot", 1, archived.hz, "archive")
    snaps = [json.loads(line) for line in conditions.splitlines()]
    if (
        not snaps
        or any(type(s["q_ns"]) is not int for s in snaps)
        or any(a["q_ns"] >= b["q_ns"] for a, b in zip(snaps, snaps[1:]))
    ):
        raise ValueError("condition order")
    continuous = []
    for i in range(meta["rounds"]):
        current = [s for s in rows if s.round == i]
        if len(current) != len(roster):
            raise ValueError("incomplete cohort")
        end = max(s.q4_ns for s in current)
        gap = int(3 * meta["period_s"] * NS)
        continuous.append(connected(snaps, end, gap))
    states = replay(rows, domain, roster, continuous)
    # Negative control on the already admitted raw exchanges.
    changed = [
        replace(
            s,
            t1_ns=0,
            t4_ns=-1,
            wq1_ns=-1,
            wq4_ns=-1,
            offset_s=999999.0,
            delay_s=-123.0,
        )
        for s in rows
    ]
    if replay(changed, domain, roster, continuous) != states:
        raise Disagreement("wall leakage")
    board = app.Board(domain)
    reasons: Counter[str] = Counter()
    widths = []
    differences = []
    comparisons: list[dict | None] = []
    opportunities = 0
    released = 0
    by_round = []
    for j, s in enumerate(states):
        prior = states[j - 1] if j else None
        for obs in [r for r in rows if r.round == j]:
            for lo, hi, wall in (
                (obs.q1_ns - obs.wq1_ns, obs.q1_ns, obs.t1_ns),
                (obs.q4_ns, obs.q4_ns + obs.wq4_ns, obs.t4_ns),
            ):
                opportunities += 1
                # The current cohort cannot contribute at its own wall reads.
                if not (connected(snaps, lo, gap) and connected(snaps, hi, gap)):
                    board.revoke()
                answer = board.lookup(domain, lo)
                reason = board.validate(answer, hi)
                reasons[reason] += 1
                released += reason == "ok"
                if (
                    not board.closed
                    and prior
                    and prior.rate is not None
                    and prior.pieces
                    and lo >= prior.cut
                ):
                    a, b = app.project(prior, lo), app.project(prior, hi)
                    widths.append(max(a.guard, b.guard))
                    differences.append((a.utc + b.utc) // 2 - wall)
                    # Each endpoint is monotone at the declared <=100 ppm.
                    lower = lo + a.pieces[0][0] - wall - 200
                    upper = hi + b.pieces[-1][1] - wall + 200
                    comparisons.append(
                        dict(
                            lower_ns=lower,
                            upper_ns=upper,
                            excess_400us_ns=max(0, widths[-1] - app.CAP),
                            excess_1ms_ns=max(0, widths[-1] - 1_000_000),
                        )
                    )
                else:
                    comparisons.append(None)
        if not board.closed and s.state != "invalid":
            board.publish(s, lambda: s.cut)
        else:
            board.revoke()
        by_round.append(
            dict(
                round=j,
                state=s.state,
                agreeing=s.agreeing,
                voters=s.voters,
                rate_ppb=round(s.rate * NS) if s.rate is not None else None,
                radius_ns=s.radius if s.pieces else None,
                revision_ns=s.revision,
                forecast_error_ns=s.forecast_error,
            )
        )
    return dict(
        evidence=sha(encode(archived.hashes)),
        exchanges=len(rows),
        opportunities=opportunities,
        released=released,
        abstained=opportunities - released,
        reasons=dict(reasons),
        cohorts=by_round,
        diagnostic_only=dict(
            guard_ns=stats(widths),
            application_minus_windows_ns=stats(differences),
            bracket_comparisons=comparisons,
        ),
        legacy_60s_formed=sum(w.formed for w in archived.windows),
        wall_mutation_invariant=True,
        scope="Prior cohort at measured wall brackets, q4 optimistic. Archive-scoped boot and screen. Diagnostic projections are never released or scored as UTC.",
    )


def rate_trace(policy: str, values: list[tuple[int, int]], x: int) -> int:
    """Two abstract controller outputs with the same observations. No system writes."""
    q, y = values[-1]
    if policy == "phase" or len(values) < 2:
        return x + y
    if policy != "frequency":
        raise ValueError("unknown simulated controller")
    q0, y0 = values[-2]
    return x + y + round(F((x - q) * (y - y0), q - q0))


def scenario(case: str, block: int, policy: str) -> dict:
    ppm = 20 if block % 2 == 0 else -20
    load = block in (2, 3, 6, 7)
    # All compared policies see the same virtual input, independent of execution order.
    bias = {
        "symmetric": 0,
        "asymmetric": 80000,
        "wide": 2000000,
        "majority_fault": 2000000,
    }[case]
    delay = 6000000 if case == "wide" else 200000
    origin = (400 + block * 200) * NS
    key: dict = dict(
        run=f"test-{case}-{block}",
        boot=f"boot-{block}",
        epoch=1,
        hz=10**7,
        layer="application-event",
    )
    domain = app.Domain(key["run"], key["boot"], 1, key["hz"], "synthetic")
    model = app.Clock(domain, sim.ROSTER)
    board = app.Board(domain)
    events: list[dict] = []
    forecasts = []
    history = []
    trace = []
    states: Counter[str] = Counter()
    for j in range(sim.WARM + 12):
        cut = origin + (j - sim.WARM) * sim.INTERVAL
        noise = ((block * 13 + j * 17) % 9 - 4) * 1000
        rows = sim.packets(j, cut, ppm, bias + noise, delay)
        sample = rows[-1]
        history.append((sample.midpoint, sample.offset))
        state = model.advance(domain, 2 * j, cut, rows)
        publication = cut + (5000000 if load else 500000)
        board.publish(state, lambda: publication)
        trace.append([cut, ppm, noise, delay, bias, publication])

        # A declared missed heartbeat, with no new evidence, must not renew the horizon.
        def miss() -> None:
            held = model.advance(domain, 2 * j + 1, cut + NS, ())
            if state.expiry != held.expiry and state.state in ("tracking", "stale"):
                raise Disagreement("renewed holdover")
            board.publish(held, lambda: cut + NS + 500000)

        if j < sim.WARM:
            miss()
            continue
        for phase in (25, 1500, 2750, 4900):
            if phase == 1500:
                miss()
            q = cut + phase * 10**6
            e = wire.event(key, len(events), q)
            events.append(e)
            result = board.lookup(domain, q)
            at = q + (40000 if load else 10000)
            accepted = board.validate(result, at) == "ok"
            states[result.status] += 1
            s = result.publication
            pred = wire.estimate(
                result.value.utc if accepted and result.value else None,
                result.value.guard if accepted and result.value else None,
                s.published if s else q,
                at,
                result.status if accepted else "stale",
                generation=state.generation if s is None else s.snapshot.generation,
                expiry=state.expiry if s is None else s.snapshot.expiry,
            )
            other = wire.estimate(
                rate_trace(policy, history, q),
                100_000,
                publication,
                at,
                generation=j + 1,
                expiry=cut + sim.INTERVAL,
            )
            forecasts.append(dict(event=e, application=pred, comparison=other))
    # Freeze both outputs before constructing the separate scoring channel.
    fixed = wire.freeze(key, events, forecasts)
    return dict(
        frozen=fixed,
        case=case,
        block=block,
        policy=policy,
        ppm=ppm,
        states=dict(states),
        trace_sha256=sha(encode(trace)),
        workload="loaded" if load else "desktop",
    )


def scored(s: dict, truth: list[int]) -> dict:
    fixed = s["frozen"]
    forecasts = json.loads(fixed["predictions"])["rows"]
    misses = 0
    for a, t in zip(forecasts, truth, strict=True):
        v = a["application"]
        if v["ns"] is not None:
            misses += abs(v["ns"] - t) > v["radius_ns"]
    if misses and s["case"] != "majority_fault":
        raise Disagreement("known truth outside guard")
    parts, seal, blobs = wire.attach(fixed, truth)
    checked = witness.review(parts, seal)
    wire.verify_artifacts(parts, blobs.__getitem__)
    return dict(
        **{k: v for k, v in s.items() if k != "frozen"},
        truth_misses=misses,
        estimates_sha256=sha(fixed["predictions"]),
        score=checked,
    )


def compare_controllers(pair: list[dict]) -> tuple[list[dict], dict]:
    a, b = sorted(pair, key=lambda p: p["policy"], reverse=True)
    if (
        a["policy"] != "phase"
        or b["policy"] != "frequency"
        or a["frozen"]["plan"] != b["frozen"]["plan"]
        or a["trace_sha256"] != b["trace_sha256"]
    ):
        raise Disagreement("unmatched experiment")
    stamp = json.loads(a["frozen"]["plan"])
    # Unseal the known synthetic event labels only after both arms are frozen.
    truth = [sim.truth(e["lo"], a["ppm"]) for e in stamp["schedule"]]
    measured = [scored(s, truth) for s in pair]
    ref = measured[0]["score"]["route_ns"]
    if ref != measured[1]["score"]["route_ns"]:
        raise Disagreement("different witnesses")
    rows = [json.loads(s["frozen"]["predictions"])["rows"] for s in (a, b)]
    decisions: Counter[str] = Counter()
    error: dict[str, list[int]] = {"phase": [], "frequency": []}
    for x, y, target in zip(*rows, truth, strict=True):
        if x["event"] != y["event"] or x["application"] != y["application"]:
            raise Disagreement("different event or application state")
        first = x["comparison"]["ns"]
        second = y["comparison"]["ns"]
        result = witness.rank(first, second, target - ref, target + ref)
        decisions[
            {"application": "phase", "comparison": "frequency"}.get(result, result)
        ] += 1
        error["phase"].append(first - target)
        error["frequency"].append(second - target)
    return measured, dict(
        case=a["case"],
        block=a["block"],
        workload=a["workload"],
        first=pair[0]["policy"],
        scheduled=len(truth),
        witness_wins=dict(decisions),
        truth_errors={
            k: dict(signed=stats(v), absolute=stats(list(map(abs, v))))
            for k, v in error.items()
        },
    )


def recovery() -> dict:
    """Exercise a clean missed refresh, a contradictory vote and a fresh epoch."""
    start = 400 * NS
    key = app.Domain("recovery", "synthetic-boot", 1, 10**7, "synthetic")
    engine = app.Clock(key, sim.ROSTER)
    board = app.Board(key)
    for i in range(33):
        cut = start + (i - 32) * sim.INTERVAL
        state = engine.advance(key, i, cut, sim.packets(i, cut))
    board.publish(state, lambda: start + 1)
    before = board.lookup(key, start + NS // 2)
    grace = engine.advance(key, 33, start + NS, ())
    board.publish(grace, lambda: start + NS + 1)
    during = board.lookup(key, start + NS + 2)
    boundary = board.lookup(key, state.expiry)
    restored = engine.advance(key, 34, start + 5 * NS, sim.packets(34, start + 5 * NS))
    board.publish(restored, lambda: start + 5 * NS + 1)
    resumed = board.lookup(key, start + 5 * NS + 2)
    bad = sim.packets(35, start + 10 * NS, bias=4_000_000)
    conflict = engine.advance(key, 35, start + 10 * NS, bad)
    board.publish(conflict, lambda: start + 10 * NS + 1)
    invalid = board.lookup(key, start + 10 * NS + 2)
    new = replace(key, epoch=2)
    other = app.Clock(new, sim.ROSTER)
    states = []
    for j in range(33):
        cut = start + (j + 3) * sim.INTERVAL
        states.append(other.advance(new, j, cut, sim.packets(j, cut)).state)
    chain = [
        before.status,
        during.status,
        boundary.status,
        resumed.status,
        invalid.status,
    ]
    if (
        chain != ["tracking", "holdover", "stale", "tracking", "revoked"]
        or grace.expiry != state.expiry
        or states[-1] != "tracking"
    ):
        raise Disagreement("recovery or revocation")
    return dict(
        states=chain,
        first_invalid_age_ns=state.expiry - state.anchor,
        initial_radius_ns=state.radius,
        rate_ppb=round(state.rate * NS) if state.rate else 0,
        new_epoch_acquiring=states.index("tracking"),
        new_epoch_first_tracking_s=states.index("tracking") * 5,
    )


def study(path: Path) -> dict:
    cases = []
    comparisons = []
    for name in ("symmetric", "asymmetric", "wide", "majority_fault"):
        order = sorted(
            range(8),
            key=lambda i: hashlib.sha256(f"B12.2|{name}|{i}".encode()).digest(),
        )
        for i in range(8):
            policies = (
                ("phase", "frequency") if i in order[:4] else ("frequency", "phase")
            )
            pair = [scenario(name, i, k) for k in policies]
            if pair[0]["trace_sha256"] != pair[1]["trace_sha256"]:
                raise Disagreement("unmatched controller inputs")
            scored_pair, comp = compare_controllers(pair)
            cases.extend(scored_pair)
            comparisons.append(comp)
    return dict(
        schema="wht/application-study-v1",
        pilot=pilot(path),
        recovery=recovery(),
        simulated=cases,
        comparisons=comparisons,
        limits="Synthetic controllers only. No product measurement. median2 denotes twice median.",
        campaign_pass=False,
        physical_witness=None,
        utc_accuracy_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_once(args.output, encode(study(args.network)))
        return 0
    except Disagreement as exc:
        logging.error("B12 study disagreement (%s)", exc)
        return 1
    except ERRORS as exc:
        logging.error(
            "Application replay refused (%s). Check the sealed pilot and destination.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
