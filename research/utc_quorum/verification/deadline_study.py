"""Causal release decisions on five offline-screened archives. No hardware access."""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from fractions import Fraction
import logging
import math
from pathlib import Path
import subprocess
import sys

from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.deadline import run, wait_ns, Decision
from clock_observer.inverse import Epoch, Event, inverse
from clock_observer.station import PIN, Station, Tsf, load_station, upstream
from verification.inverse_study import DEADLINES, PHASE_MS, oracle, Disagreement


@dataclass
class Tally:
    states: Counter[str] = field(default_factory=Counter)
    widths: list[int] = field(default_factory=list)
    ages: list[int] = field(default_factory=list)
    waits: list[int] = field(default_factory=list)
    disjoint: int = 0

    def add(self, value: Decision, event: Event, hz: int, held: Tsf | None) -> None:
        self.states[value.state] += 1
        self.waits.append(wait_ns(value, event, hz))
        result = value.interval
        if result:
            width, _, age = result.metrics(hz)
            self.widths.append(width)
            self.ages.append(age)
            if held and (held.lower_qpc > result.hi or held.upper_qpc + 1 < result.lo):
                self.disjoint += 1

    def summary(self) -> dict:
        return dict(
            n=len(self.waits),
            issued=len(self.ages),
            states=dict(self.states),
            abstained=len(self.waits) - len(self.ages),
            disjoint=self.disjoint,
            radius_ns=stats(self.widths),
            worst_age_ns=stats(self.ages),
            all_wait_ns=stats(self.waits),
        )


def events(
    track: Station, phase: int
) -> Iterator[tuple[Event, tuple[Tsf, ...], Tsf | None]]:
    samples = {r.sequence: r for r in track.samples}
    if len(samples) != len(track.samples):
        raise ValueError("duplicate station sequence")
    earlier: Tsf | None
    for s in track.samples:
        if phase:
            if (s.sequence - 1) % 15:
                continue
            ts = s.tsf_us + phase * 1000
            _, high = inverse(s, ts, track.hz)
            receipt = max(
                s.available_qpc, math.ceil(high) + math.ceil(Fraction(track.hz, 500))
            )
            event = Event(ts, receipt, s.sequence + 1, True)
            earlier = s
        else:
            event = Event(s.tsf_us, s.available_qpc, s.sequence)
            earlier = samples.get(s.sequence - 1)
        later = samples.get(s.sequence + 1)
        yield (
            event,
            tuple(x for x in (earlier, later) if x is not None),
            None if phase else s,
        )


def study(git: Path, folders: list[Path]) -> dict:
    if len(folders) != 5:
        raise ValueError("need five station sessions")
    known: set[str] = set()
    timing: set[str] = set()
    sessions = []
    with upstream(git) as api:
        rate = sys.modules["research.clock_models.rate_bound"]
        for folder in folders:
            track = load_station(folder, api)
            digest = track.digests["raw-timing.jsonl"]
            if track.marker in known or digest in timing:
                raise ValueError("duplicate archive")
            known.add(track.marker)
            timing.add(digest)
            epoch = Epoch(track.hz, track.first, track.end)
            rows = []
            for phase in (0, *PHASE_MS):
                tallies = {
                    (d, w): Tally()
                    for d in DEADLINES
                    for w in sorted({0, min(d, 250), d})
                }
                for event, support, held in events(track, phase):
                    for (d, w), tally in tallies.items():
                        value = run(epoch, event, support, d, w)
                        if value.at > event.receipt + w * track.hz // 1000:
                            raise Disagreement("wait deadline exceeded")
                        if value.interval:
                            used = (
                                list(support)
                                if value.state == "settled"
                                else list(support[:1])
                            )
                            oracle(epoch, event, used, value.interval, rate)
                            width, _, age = value.interval.metrics(track.hz)
                            if (
                                value.interval.at != value.at
                                or width > 300000
                                or age > d * 1000000
                            ):
                                raise Disagreement("release deadline exceeded")
                        tally.add(value, event, track.hz, held)
                for (d, w), totals in tallies.items():
                    rows.append(
                        dict(
                            phase_ms=phase or None,
                            deadline_ms=d,
                            wait_ms=w,
                            **totals.summary(),
                        )
                    )
            sessions.append(
                dict(
                    evidence=sha(encode(track.digests)),
                    accepted=len(track.samples),
                    rows=rows,
                )
            )
    return dict(
        schema="wht/deadline-study-v1",
        pin=PIN,
        sessions=sorted(sessions, key=lambda s: s["evidence"]),
        campaign_pass=False,
        scope="Causal release conditional on archived screening. Non-null phases are synthetic. median2 is twice the median.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wht", type=Path, required=True)
    parser.add_argument("--station", type=Path, nargs=5, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_once(args.output, encode(study(args.wht, args.station)))
        return 0
    except Disagreement as exc:
        logging.error("Station audit disagreed (%s)", exc)
        return 1
    except (*ERRORS, subprocess.SubprocessError) as exc:
        logging.error(
            "Deadline replay refused (%s). Verify archives and checkout.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
