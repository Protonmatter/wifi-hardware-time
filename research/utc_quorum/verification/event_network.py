"""Direct independent endpoint bounds. Only archived or virtual replies are used."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import io
import logging
from pathlib import Path
from random import Random
import sys

import probe
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.joint import load_ntp
from clock_observer.model import NS
from utc_quorum import pacing, windows
from utc_quorum.estimate import (
    Estimate,
    host_key,
    operator,
    selected,
    summarize,
    usable,
)
from utc_quorum.exchange import SCHEMA, Sample, load_run
from utc_quorum.quorum import may_vote, region
from utc_quorum.sources import exclusions
from verification.network_study import Case, Virtual
from verification.path_audit import pilot

RATES = (100, 50, 25, 10, 5, 1)
METHODS = ("delay", "width")
CAP = 400_000


@dataclass(frozen=True)
class Interval:
    name: str
    lo: int
    hi: int
    point: int

    @property
    def width(self) -> int:
        return self.hi - self.lo


class Disagreement(ValueError):
    pass


def direct(e: Estimate, x: int, ppm: int) -> Interval:
    if (
        type(ppm) is not int
        or ppm not in RATES
        or type(x) is not int
        or type(e.lower_ns) is not int
        or type(e.upper_ns) is not int
        or type(e.q_upper_ns) is not int
        or type(e.q_lower_ns) is not int
        or not 0 < e.q_upper_ns <= e.q_lower_ns
    ):
        raise ValueError("raw causal endpoints required")

    def grow(at: int) -> int:
        return (abs(x - at) * ppm + 999999) // 1000000

    lo = e.lower_ns - grow(e.q_lower_ns)
    hi = e.upper_ns + grow(e.q_upper_ns)
    if ppm == 100 and (lo, hi) != windows.conservative_interval(e, x):
        raise Disagreement("100 ppm endpoint mismatch")
    if lo > hi:
        raise ValueError("incompatible endpoints at this prior")
    return Interval(e.server, lo, hi, e.o_ns)


def prefix(
    rows: list[Sample], x: int, cutoff: int, width: int
) -> dict[str, list[Estimate]]:
    """The identity roster uses only completed rows, independently of the event window."""
    if any(type(i) is not int or i <= 0 for i in (x, cutoff, width)) or cutoff < x:
        raise ValueError("bad event or cutoff")
    known = []
    for s in rows:
        if s.q1_ns > cutoff:
            continue
        if s.schema != SCHEMA or s.q1_ns <= 0 or s.q4_ns < s.q1_ns:
            raise ValueError("missing reply or attempt completion")
        if s.q4_ns <= cutoff:
            known.append(s)
    excluded = exclusions(known)
    groups: dict[str, list[Sample]] = defaultdict(list)
    for s in known:
        if x - width * NS <= s.q1_ns < x and s.server not in excluded:
            groups[s.server].append(s)
    sources = {}
    for name, items in groups.items():
        best = selected(items)
        if best is None:
            continue
        candidates = []
        # Keep the actual minimum-delay selection first, including its tie rule.
        for s in [best] + [
            r
            for r in sorted(usable(items), key=lambda r: (r.q1_ns, r.round, r.iface))
            if r is not best
        ]:
            e = summarize(name, [s], min_good=1)
            if e is None:
                raise ValueError("unusable exchange")
            candidates.append(e)
        sources[name] = candidates
    return sources


def representatives(
    sources: dict[str, list[Estimate]], x: int, ppm: int, method: str
) -> list[Interval]:
    if method not in METHODS:
        raise ValueError("unknown selection")
    by_operator: dict[str, Interval] = {}
    for name, items in sorted(sources.items(), key=lambda kv: (host_key(kv[0]), kv[0])):
        candidates = items[:1] if method == "delay" else items
        options = [
            direct(e, x, ppm)
            for e in candidates
            if may_vote(e) and e.half_width_qpc_s >= 0
        ]
        if not options:
            continue
        best = min(options, key=lambda v: v.width)
        op = operator(name)
        if op not in by_operator or best.width < by_operator[op].width:
            by_operator[op] = best
    return list(by_operator.values())


def vote(reps: list[Interval]) -> dict:
    """Keep all majority pieces. Diagnostic point uses deepest earliest overlap."""
    if len({operator(v.name) for v in reps}) != len(reps):
        raise ValueError("duplicate operator")
    out = dict(voters=len(reps), pieces=[], agreeing=0, radius_ns=None, point_ns=None)
    if len(reps) < 3:
        return out
    pieces = region([(v.lo, v.hi) for v in reps], len(reps) // 2 + 1)
    if not pieces:
        return out
    edges = sorted({v.lo for v in reps})
    members = max(
        ([v.point for v in reps if v.lo <= edge <= v.hi] for edge in edges), key=len
    )
    point = windows._imedian(members)
    return dict(
        voters=len(reps),
        pieces=pieces,
        point_ns=point,
        agreeing=len(members),
        radius_ns=max(point - pieces[0][0], pieces[-1][1] - point),
    )


def grid(
    rows: list[Sample],
    targets: list[tuple[int, bool]],
    width: int,
    delay: int,
    keep: bool = False,
) -> list[dict]:
    groups: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for x, valid in targets:
        known = prefix(rows, x, x + delay, width) if valid else {}
        for p in RATES:
            for method in METHODS:
                result = vote(representatives(known, x, p, method))
                groups[method, p].append(result)
    reports = []
    for (method, ppm), out in groups.items():
        judged = out[5:]
        radii = [v["radius_ns"] for v in judged if v["agreeing"] >= 3]
        reports.append(
            dict(
                method=method,
                ppm=ppm,
                cutoff_lag_ns=delay,
                events=len(out),
                acquiring=min(len(out), 5),
                acquisition_formed=sum(bool(v["pieces"]) for v in out[:5]),
                judged=len(judged),
                invalid_or_unknown=sum(not flag for _, flag in targets[5:]),
                formed=sum(bool(v["pieces"]) for v in judged),
                split=sum(len(v["pieces"]) > 1 for v in judged),
                agreed=len(radii),
                within=sum(v <= CAP for v in radii),
                radius_ns=stats(radii),
                **({"private_events": out} if keep else {}),
            )
        )
    return reports


def virtual(case: Case) -> list[Sample]:
    if case not in scenarios():
        raise ValueError("fixed cases only")
    targets = {f"site{i}.example": f"192.0.2.{i+1}" for i in range(4)}
    clock = Virtual(case, targets)
    samples = probe.capture(
        targets=targets,
        rounds=case.rounds,
        period_s=case.period,
        timeout=1.5,
        label="synthetic",
        prewake_ms=0,
        gateway=None,
        query_fn=clock.query,
        pacer=pacing.Pacer(probe.PACER_SPACING_S, clock.now, clock.sleep),
        clock=clock.now,
        sleep=clock.sleep,
        out=io.StringIO(),
        cond=io.StringIO(),
        hop_out=None,
        snapshot_fn=lambda: {},
        hop_fn=None,
        prewake_fn=None,
        qpc_fn=lambda: clock.t,
        shuffle=Random(case.seed).shuffle,
    )
    return sorted(
        [s for group in samples.values() for s in group], key=lambda s: s.q1_ns
    )


def scenarios() -> tuple[Case, ...]:
    return (
        Case("fixed", 10),
        Case("center", 10, mode="center"),
        Case("stress", 10, delay_ns=36_000_000),
        Case("dense", 5, 15),
    )


def reference(
    terms: dict[str, int] | None,
    identities: list[tuple[str, str, str]],
    independent: bool,
) -> dict:
    """Numerical necessary conditions only, with no qualification authority."""
    keys = {"source", "transfer", "association", "calibration", "bias", "holdover"}
    if (
        terms is None
        or set(terms) != keys
        or len(identities) != len(keys)
        or independent is not True
    ):
        return dict(fits=False, total_ns=None, qualified=False)
    if (
        any(type(v) is not int or (k != "bias" and v < 0) for k, v in terms.items())
        or any(
            type(i) is not tuple
            or len(i) != 3
            or not all(isinstance(k, str) and k.strip() for k in i)
            for i in identities
        )
        or len(set(identities)) != 1
    ):
        return dict(fits=False, total_ns=None, qualified=False)
    total = sum(abs(v) for v in terms.values())
    return dict(
        fits=terms["source"] <= 50000 and total <= 100000,
        total_ns=total,
        qualified=False,
    )


def study(path: Path, keep: bool = False) -> dict:
    raw = path.read_bytes()
    rows, warnings = load_run(path, raw)
    if not rows or warnings:
        raise ValueError("invalid pilot")
    original = []
    tables = []
    for width in (60, 200):
        n = load_ntp(path, width)
        if n.hashes["raw"] != sha(raw):
            raise ValueError("changed pilot")
        base = pilot(path, width)
        if base["evidence"] != sha(encode(n.hashes)):
            raise ValueError("inconsistent grid inputs")
        original.append(base)
        targets = [
            (w.x_ns + width * NS // 2, not w.invalidated and w.index not in n.unknown)
            for w in n.windows
        ]
        tables.append(
            dict(
                source="pilot",
                width_s=width,
                phase_ms=0,
                rows=grid(rows, targets, width, 0, keep)
                + grid(rows, targets, width, 250000000, keep),
            )
        )
    if original[0]["evidence"] != original[1]["evidence"]:
        raise ValueError("different pilots")
    for case in scenarios():
        replies = virtual(case)
        origin, step, count, end = windows.grid(replies, case.width)
        for ms in (0, 250):
            events = [
                (origin + j * step + ms * 10**6, True)
                for j in range(1, count + 1)
                if origin + j * step + ms * 10**6 <= end
            ]
            tables.append(
                dict(
                    source=case.name,
                    width_s=case.width,
                    phase_ms=ms,
                    rows=grid(replies, events, case.width, 0, keep)
                    + grid(replies, events, case.width, 250000000, keep),
                )
            )
    # Three replies per host. One third reply is unavailable at the target.
    control = virtual(scenarios()[-1])[:12]
    event = control[-1].q1_ns + 100000
    example = []
    for delay in (0, 250000000):
        selection = prefix(control, event, event + delay, 15)
        result = vote(representatives(selection, event, 100, "delay"))
        example.append(
            dict(lag_ns=delay, voters=result["voters"], agreeing=result["agreeing"])
        )
    return dict(
        schema="wht/event-network-v1",
        pilot=original,
        studies=tables,
        late_control=example,
        source_ceiling_ns=50_000,
        reference_ceiling_ns=100_000,
        reference=reference(None, [], False),
        campaign_pass=False,
        scope="q4 availability optimistic. Diagnostic median, synthetic phases and alternate rates are offline only. median2 is twice the median.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument(
        "--include-events",
        action="store_true",
        help="Keep private per-event offsets and majority pieces",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_once(args.output, encode(study(args.network, args.include_events)))
        return 0
    except Disagreement as exc:
        logging.error("Endpoint verification failed (%s)", exc)
        return 1
    except ERRORS as exc:
        logging.error(
            "Offline network study refused (%s). Check the completed pilot.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
