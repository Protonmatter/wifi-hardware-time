"""B10 inverse station replay. Event hold-outs and phase scenarios stay separate."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction as F
import logging
import math
from pathlib import Path
import subprocess
import sys
from types import ModuleType

from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.inverse import Epoch, Event, Result, immediate, inverse, settled
from clock_observer.station import Station, Tsf, load_station, upstream, PIN

PHASE_MS = (100, 250, 500, 750, 900)
DEADLINES = (50, 250, 500, 1000, 3000)
WIDTH = 300_000


class Disagreement(ValueError):
    """The pinned forward envelopes disagree with the inverse solution."""


def oracle(
    clock: Epoch, event: Event, used: list[Tsf], value: Result, rate: ModuleType
) -> None:
    """Certify both extremal roots, using only the pinned forward calculation."""
    if value.state != "available":
        return
    limits = rate.rate_limits(clock.hz, 200)
    if len(used) == 2:
        a, b = used

        def forward(x: int) -> tuple:
            return rate.envelope(
                a.tsf_us, a.lower_qpc, a.upper_qpc, F(x), limits, jump_us=25
            )

        if (
            forward(b.lower_qpc)[0] > b.tsf_us + 1
            or forward(b.upper_qpc + 1)[1] < b.tsf_us
        ):
            raise Disagreement("incompatible support samples")
    for i, x in enumerate((value.lo, value.hi)):
        bounds = [
            rate.envelope(s.tsf_us, s.lower_qpc, s.upper_qpc, x, limits, jump_us=25)
            for s in used
        ]
        lower = max(v[0] for v in bounds)
        upper = min(v[1] for v in bounds)
        # The earliest possible tick makes some sample's upper envelope
        # touch the event's lower edge. At the latest the reverse holds.
        if (
            max(lower, event.tsf_us) > min(upper, event.tsf_us + 1)
            or (i == 0 and upper != event.tsf_us)
            or (i == 1 and lower != event.tsf_us + 1)
        ):
            raise Disagreement("forward root or event infeasible")
    if (
        value.lo > value.hi
        or value.at != max([event.receipt] + [s.available_qpc for s in used])
        or value.at - value.lo > 3 * clock.hz
        or not clock.first <= value.lo <= event.receipt <= clock.end
    ):
        raise Disagreement("inverse order or delivery")


@dataclass
class Scores:
    states: Counter[str] = field(default_factory=Counter)
    overlap: Counter[str] = field(default_factory=Counter)
    metrics: list[tuple[int, int, int]] = field(default_factory=list)

    def add(self, result: Result, hz: int, held: Tsf | None) -> None:
        self.states[result.state] += 1
        if result.state != "available":
            return
        self.metrics.append(result.metrics(hz))
        if held:
            a, b = held.lower_qpc, held.upper_qpc + 1
            if result.hi < a or b < result.lo:
                state = "disjoint"
            elif result.lo <= a and b <= result.hi:
                state = "contains"
            else:
                state = "partial"
            self.overlap[state] += 1

    def report(self) -> dict:
        return dict(
            events=sum(self.states.values()),
            states=dict(self.states),
            available=len(self.metrics),
            comparison=dict(self.overlap),
            radius_ns=stats([m[0] for m in self.metrics]),
            minimum_lag_ns=stats([m[1] for m in self.metrics]),
            worst_lag_ns=stats([m[2] for m in self.metrics]),
            within_300us=sum(m[0] <= WIDTH for m in self.metrics),
            deadline_ms={
                str(d): dict(
                    delivered=sum(m[2] <= d * 10**6 for m in self.metrics),
                    joint=sum(
                        m[0] <= WIDTH and m[2] <= d * 10**6 for m in self.metrics
                    ),
                )
                for d in DEADLINES
            },
        )


def evaluate(track: Station, rate: ModuleType, phase: int | None) -> dict:
    if phase is not None and (type(phase) is not int or phase not in PHASE_MS):
        raise ValueError("bad artificial phase")
    t = Epoch(track.hz, track.first, track.end)
    samples = {s.sequence: s for s in track.samples}
    if len(samples) != len(track.samples):
        raise ValueError("duplicate sequence")
    early, late = Scores(), Scores()
    matched = 0
    improved = 0
    for s in track.samples:
        if phase is None:
            e = Event(s.tsf_us, s.available_qpc, s.sequence)
            a = samples.get(s.sequence - 1)
        else:
            if (s.sequence - 1) % 15:
                continue
            a = s
            value = a.tsf_us + phase * 1000
            # This deliberately modeled arrival uses the anchor alone.
            _, upper = inverse(a, value, t.hz)
            at = max(a.available_qpc, math.ceil(upper) + math.ceil(F(t.hz, 500)))
            e = Event(value, at, a.sequence + 1, True)
        first = immediate(t, e, a)
        b = samples.get(s.sequence + 1)
        final = settled(t, e, a, b)
        if a is not None:
            oracle(t, e, [a], first, rate)
            if b is not None:
                oracle(t, e, [a, b], final, rate)
        held = s if phase is None else None
        early.add(first, t.hz, held)
        late.add(final, t.hz, held)
        if first.state == final.state == "available":
            if final.lo < first.lo or final.hi > first.hi:
                raise Disagreement("settled interval expanded")
            matched += 1
            improved += final.hi - final.lo < first.hi - first.lo
    return dict(
        immediate=early.report(), settled=late.report(), both=matched, narrowed=improved
    )


def study(git: Path, folders: list[Path]) -> dict:
    if len(folders) != 5:
        raise ValueError("five station sessions required")
    results = []
    known: set[str] = set()
    traces: set[str] = set()
    with upstream(git) as api:
        rate = sys.modules["research.clock_models.rate_bound"]
        for folder in folders:
            track = load_station(folder, api)
            raw = track.digests["raw-timing.jsonl"]
            if track.marker in known or raw in traces:
                raise ValueError("repeated station session")
            known.add(track.marker)
            traces.add(raw)
            results.append(
                dict(
                    evidence=sha(encode(track.digests)),
                    accepted=len(track.samples),
                    missing=track.audit["requests"] - len(track.samples),
                    held_out=evaluate(track, rate, None),
                    synthetic_ms={str(p): evaluate(track, rate, p) for p in PHASE_MS},
                )
            )
    return dict(
        schema="wht/inverse-study-v1",
        pin=PIN,
        sessions=sorted(results, key=lambda x: x["evidence"]),
        prior_ppm=200,
        jump_us=25,
        deadline_s=3,
        forward_endpoints_checked=True,
        limits="Conditional station only. Overlap is a consistency check. Phases are synthetic. median2 is twice the median.",
        campaign_pass=False,
        utc_error_ns=None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wht", type=Path, required=True)
    parser.add_argument("--station", nargs=5, type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_once(args.output, encode(study(args.wht, args.station)))
        return 0
    except Disagreement as exc:
        logging.error("B10 inverse audit failed (%s)", exc)
        return 1
    except (*ERRORS, subprocess.SubprocessError) as exc:
        logging.error(
            "Station replay refused (%s). Check pinned checkout, five sources and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
