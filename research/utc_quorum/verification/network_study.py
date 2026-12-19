"""B10 network feasibility using virtual time, synthetic endpoints and one offline pilot."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, asdict
import io
import logging
import math
from pathlib import Path
from random import Random
import sys

import probe
from clock_observer.capture import encode, write_once
from clock_observer.consumer_report import ERRORS, stats
from clock_observer.model import NS
from utc_quorum import evidence, pacing, windows
from utc_quorum.acceptance import MIN_AGREEING, MIN_WINDOWS
from utc_quorum.clockmodel import growth_ns
from utc_quorum.estimate import QUANT_NS, allowance_ns, usable
from utc_quorum.exchange import Sample, client_rule_violation
from utc_quorum.sources import exclusions
from verification.path_audit import pilot, radius_ns

CAP = 400_000
GAP = round(probe.PACER_SPACING_S * NS)
NIST = round(pacing.NIST_POLL_S * NS)
SEED = 20261217
# 20e-6 as a binary float exceeds 20 microseconds. The production
# outward ceiling on the preceding float gives exactly 20,000 ns.
SYNTHETIC_ROOT = math.nextafter(20e-6, 0.0)


def nonnegative(*args: int) -> None:
    if any(type(v) is not int or v < 0 for v in args):
        raise ValueError("nonnegative whole units required")


def sustained(gap: int, return_ns: int) -> dict:
    """Necessary density for one host required in every window, ignoring all overhead."""
    nonnegative(gap, return_ns)
    width = 3 * (gap + return_ns)
    return dict(
        spacing_ns=gap,
        return_ns=return_ns,
        minimum_window_ns=width,
        transport_ns=growth_ns((width + 1) // 2),
    )


def diameter(age: int, root: int, delay: int) -> int:
    """Selected exchange midpoint age, integer root distance and zero processing."""
    nonnegative(age, root, delay)
    # Midpoint is the lower integer tick if a round trip has odd length.
    return (
        delay
        + 2 * (root + QUANT_NS)
        + growth_ns(age + delay // 2)
        + growth_ns(age - (delay + 1) // 2)
    )


def ceiling(age: int, root: int) -> int | None:
    """Maximum delay for this single symmetric diameter screen, even on rounding steps."""
    if diameter(age, root, 0) > 2 * CAP:
        return None
    a, b = 0, 2 * CAP + 1
    while b > a + 1:
        x = (a + b) // 2
        if diameter(age, root, x) <= 2 * CAP:
            a = x
        else:
            b = x
    return a


def assess(
    w: windows.WindowResult, unknown: bool, width: int
) -> tuple[str, int | None, int | None]:
    if w.invalidated:
        return "invalid", None, None
    if unknown:
        return "link_unknown", None, None
    if not w.formed:
        return "unformed", None, None
    if w.acquiring:
        return "acquiring", None, None
    if len(w.members) < MIN_AGREEING:
        return "too_few_agree", None, None
    mid = radius_ns(w)
    return "eligible", mid, mid + growth_ns(width * NS // 2)


@dataclass(frozen=True)
class Case:
    name: str
    period: int
    width: int = 60
    mode: str = "fixed"
    delay_ns: int = 200_000
    rounds: int = 360
    seed: int = SEED


class Virtual:
    """The real Pacer reads virtual seconds. All generated timestamps use integer ns."""

    def __init__(self, case: Case, targets: dict[str, str]):
        self.case = case
        self.t = NS
        self.last: dict[str, int] = {}
        self.gaps: list[int] = []
        self.special: list[int] = []
        self.silent: set[str] = set()
        self.first = next(iter(targets))
        self.nist = targets[self.first] if case.mode == "nist" else None

    def now(self) -> float:
        return self.t / NS

    def sleep(self, duration: float) -> None:
        if duration > 0:
            self.t += max(1, round(duration * NS))

    def query(
        self, name: str, address: str, rnd: int, timeout: float, *, label: str
    ) -> Sample:
        if address in self.silent:
            raise ValueError("query after synthetic KoD")
        start = self.t
        if address in self.last:
            spacing = start - self.last[address]
            self.gaps.append(spacing)
            if address == self.nist:
                self.special.append(spacing)
            if spacing < (NIST if address == self.nist else GAP):
                raise ValueError("post-return pacing violation")
        case = self.case
        delay = case.delay_ns
        if case.mode == "center" and rnd % 6 != 3:
            # A deliberate minimum-delay selection sensitivity, never a proposal to add latency.
            delay += 2_000
        error = ""
        if rnd == 36 and name == self.first:
            if case.mode == "timeout":
                error = "timeout"
                delay = round(timeout * NS)
            if case.mode in ("kiss", "alias_kiss"):
                error = "kiss RATE"
                self.silent.add(address)
        self.t += delay
        self.last[address] = self.t
        wall = 1_800_000_000 * NS + start
        return Sample(
            server=name,
            ip=address,
            round=rnd,
            t1_ns=wall,
            t4_ns=wall + delay,
            t2_ns=wall + delay // 2,
            t3_ns=wall + delay // 2,
            q1_ns=start,
            q4_ns=self.t,
            ok=not error,
            error=error,
            delay_s=delay / NS,
            offset_s=0.0,
            root_disp_s=SYNTHETIC_ROOT,
            stratum=1,
            label=label,
            wq1_ns=0,
            wq4_ns=0,
        )


def simulate(case: Case) -> dict:
    nonnegative(case.period, case.width, case.rounds, case.delay_ns, case.seed)
    if not (
        1 <= case.rounds <= 360
        and 1 <= case.width <= 86400
        and 1 <= case.period <= 86400
        and 0 < case.delay_ns <= 1_500_000_000
        and case.mode
        in (
            "fixed",
            "center",
            "nist",
            "timeout",
            "alias",
            "kiss",
            "same_operator",
            "alias_kiss",
        )
    ):
        raise ValueError("unsupported offline scenario")
    names = [f"site{i}.example" for i in range(4)]
    if case.mode == "nist":
        names[0] = "synthetic.nist.gov"  # classification only, never resolved
    if case.mode in ("same_operator", "alias_kiss"):
        names[1] = "alternate." + names[0]
    targets = {name: f"192.0.2.{i+1}" for i, name in enumerate(names)}
    if case.mode in ("alias", "same_operator", "alias_kiss"):
        targets[names[1]] = targets[names[0]]
    if client_rule_violation(case.period, len(targets)) or pacing.nist_refusal(
        names, case.period
    ):
        raise ValueError("existing client rules refuse this scenario")
    clock = Virtual(case, targets)
    # Use the production spacing rules with injected virtual time only.
    pacer = probe.nist_spacing(
        pacing.Pacer(probe.PACER_SPACING_S, clock.now, clock.sleep), targets
    )
    marks: dict[str, int] = {}
    data = probe.capture(
        targets=targets,
        rounds=case.rounds,
        period_s=case.period,
        timeout=1.5,
        label="synthetic",
        prewake_ms=0,
        gateway=None,
        query_fn=clock.query,
        pacer=pacer,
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
        round_clock=marks,
    )
    rows = sorted((s for r in data.values() for s in r), key=lambda s: s.q1_ns)
    reasons: list[str] = []
    last = evidence.schedule_end(
        rows,
        dict(capture_contract=3, period_s=case.period, rounds=case.rounds),
        dict(round_clock=marks, rounds_completed=case.rounds),
        reasons,
    )
    if last != marks["last_ns"] or reasons:
        raise ValueError("virtual time inconsistent with the client")
    votes, tail = windows.evaluate(rows, case.width, through_ns=last)
    grouped: dict[int, Counter[str]] = defaultdict(Counter)
    for s in usable(rows):
        grouped[(s.q1_ns - rows[0].q1_ns) // (case.width * NS)][s.server] += 1
    density = 0
    midpoint = []
    close = []
    states: Counter[str] = Counter()
    judged = [w for w in votes if not w.acquiring]
    for w in judged:
        density += sum(x >= 3 for x in grouped[w.index].values()) >= MIN_AGREEING
        status, mid, stop = assess(w, False, case.width)
        states[status] += 1
        if mid is not None and stop is not None:
            midpoint.append(mid)
            close.append(stop)
    return dict(
        case=asdict(case),
        attempts=len(rows),
        failures=sum(not s.ok for s in rows),
        excluded=len(exclusions(rows)),
        min_after_return_ns=min(clock.gaps, default=None),
        min_special_ns=min(clock.special, default=None),
        complete=len(votes),
        tail=len(tail),
        acquiring=len(votes) - len(judged),
        judged=len(judged),
        enough_windows=len(judged) >= MIN_WINDOWS,
        raw_three_hosts_with_three=density,
        independent_density=sum(w.voters >= MIN_AGREEING for w in judged),
        max_voters=max((w.voters for w in judged), default=0),
        usable_by_judged_window=dict(
            Counter(str(sum(grouped[w.index].values())) for w in judged)
        ),
        formed=sum(w.formed for w in judged),
        reacquiring=sum(w.reacquiring for w in judged),
        states=dict(states),
        agreed=len(midpoint),
        at_midpoint=sum(d <= CAP for d in midpoint),
        at_close=sum(d <= CAP for d in close),
        midpoint_ns=stats(midpoint),
        close_ns=stats(close),
    )


def study(path: Path) -> dict:
    measured = [pilot(path, width) for width in (60, 200)]
    if measured[0]["evidence"] != measured[1]["evidence"]:
        raise ValueError("pilot changed")
    cases = [Case(f"period_{p}", p) for p in (10, 15, 20, 30, 60)]
    cases.extend(
        (
            Case("stress", 10, delay_ns=36_000_000),
            Case("center", 10, mode="center"),
            Case("order", 10, seed=SEED + 1),
            Case("timeout", 10, mode="timeout"),
            Case("kiss", 10, mode="kiss"),
            Case("alias", 10, mode="alias"),
            Case("same_operator", 10, mode="same_operator"),
            Case("alias_kiss", 10, mode="alias_kiss"),
            Case("short", 5, 15),
            Case("long", 256, 768, "nist"),
        )
    )
    return dict(
        schema="wht/network-study-v1",
        pilot=measured,
        simulated=[simulate(c) for c in cases],
        density_limits=[
            sustained(gap, rtt)
            for gap in (GAP, NIST)
            for rtt in (0, 200_000, 36_000_000)
        ],
        limits=[
            dict(age_ns=age, root_ns=root, max_delay_ns=ceiling(age, root))
            for root in (0, 20_000, 100_000)
            for age in (0, NS, 2 * NS, 3 * NS, 4 * NS, 30 * NS)
        ],
        budget_ns=CAP,
        simulated_endpoint_allowance_ns=allowance_ns(0.0, SYNTHETIC_ROOT),
        reference=dict(
            source_limit_ns=50_000,
            route_limit_ns=100_000,
            verified=False,
            transfer_ns=None,
            association_ns=None,
            absolute_bias_ns=None,
        ),
        campaign_pass=False,
        utc_error_ns=None,
        scope="Offline only. Synthetic votes assume a stable link and zero processing. Counts after acquisition. No live source eligibility. median2 is twice the median.",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_once(args.output, encode(study(args.network)))
        return 0
    except ERRORS as exc:
        logging.error(
            "Network study rejected (%s). Check the completed QPC bundle and fresh output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
