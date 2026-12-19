"""Cut a run into fixed windows and evaluate each one on its own.

On the QPC timescale (every exchange schema v2) the window is cut on q1, and
each server's best exchange in a window becomes a point (x = QPC instant from
q1 and q4, o = server UTC from t2 and t3 minus x) with a width from q4 - q1,
t3 - t2 and the root distance. The system clock (t1, t4) is read only to set
aside an exchange during which it stepped backwards (`estimate.usable`) and
for `offset_s`, a diagnostic. No system-clock value enters the arithmetic of
the points, the rate or the bound. A backward step can still change them by
that one route: the exchange it spoils is set aside and another is selected.

The counter's rate, the median of one slope per voting operator, moves every
point to one instant fixed in advance, the window's midpoint x_ns, for the
point estimate and the members only; those intervals grow by the rate's error
times the distance moved. Runs with any older exchange fall back to the system
timescale: system-clock offsets, no detrending.

The bound uses nothing fitted (`conservative_interval`). An exchange states two
one-sided facts at two instants: UTC - QPC <= t2 - q1 when the request left
(q1), and UTC - QPC >= t3 - q4 when the reply arrived (q4). Each is moved
outward once by the advertised root distance and a declared quantisation
allowance, and then carried to x_ns from its own instant, growing by the
declared limit on the counter's rate error (RATE_UNKNOWN) times its own
distance. All of it is whole nanoseconds rounded outward. One host stands for
each operator, chosen from those conservative intervals alone, so the fitted
rate and its spread can move the point estimate but never an end of the bound.
They do decide whether a window forms at all: a bound is reported only for a
window whose fitted vote found a majority, so the point estimate can lie
outside the bound it is reported with (the radius still covers the bound).

Each formed window reports the majority-compatible bound and its radius
about the point estimate (the L1 claim), and, separately, the deepest
overlap, which is where most voters agree and not a bound. The bound is
conditional: it holds if a majority of the voting operators are within their
advertised root distance of UTC and the counter's rate error is within
RATE_UNKNOWN. An operator is right in that sense only if the host that speaks
for it is, and the narrowest host speaks: one wrong host advertising a small
root distance makes its operator wrong. Neither condition is measured here.

Every complete window yields a result, formed or not: it stays in every
denominator.
"""
from __future__ import annotations

import math
import statistics
from collections import defaultdict, deque
from dataclasses import dataclass, field, replace
from fractions import Fraction

from .clockmodel import RATE_UNKNOWN, growth_ns, operator_rate
from .estimate import Estimate, host_key, summarize
from .exchange import SCHEMA, RunError, Sample
from .quorum import MIN_OPERATORS, bound, eligible_voters, may_vote, operator, quorum_policy, radius, region
from .sources import exclusions

MAX_WINDOWS = 100_000   # a span implying more windows than this is refused before allocating


@dataclass
class WindowResult:
    index: int
    x_ns: int                     # judged at: origin + index * width + width // 2 (QPC, or system for v1 runs)
    timescale: str                # "qpc" or "system"
    formed: bool
    acquiring: bool               # one of the run's first `acquiring` windows (a profile may skip these)
    invalidated: str              # reason from invalid_windows, or ""
    members: list[str] = field(default_factory=list)   # the deepest overlap's voters
    voters: int = 0               # operators eligible to vote in this window
    provable_half_width_s: float | None = None   # radius of [bound_lo_s, bound_hi_s] about the point estimate
    o_ns: int | None = None       # quorum UTC minus QPC at x_ns (the point estimate, QPC timescale)
    offset_s: float | None = None # median system-clock offset of the members: a diagnostic
    span_s: float | None = None   # range of the members' values
    biases_s: dict[str, float] = field(default_factory=dict)
    rate: float | None = None     # QPC rate used to move points to x_ns (point estimate and members only)
    claim_level: str = "none"     # "L1" when formed, else "none"; L2 and L3 are run verdicts
    half_width_cal_s: float | None = None
    rate_err: float | None = None  # stated error of `rate`; None when there is no rate
    # The majority-compatible region's ends relative to the point estimate (o_ns on the QPC
    # timescale, offset_s on the system one), in seconds: usually bound_lo_s <= 0 <= bound_hi_s, not always.
    bound_lo_s: float | None = None
    bound_hi_s: float | None = None
    bound_pieces: int = 0         # pieces of the region (more than 1: voters split into groups)
    overlap_half_width_s: float | None = None    # half the deepest overlap: not a bound
    # One of the `acquiring` windows after an invalidated one (not that one itself): the rate history
    # is short again. Information only: nothing skips these; they are judged like any other window.
    reacquiring: bool = False
    # QPC timescale: the bound's ends as whole ns of UTC minus QPC at x_ns (absolute, rounded
    # outward; bound_lo_s / bound_hi_s are these less o_ns, as floats rounded outward again).
    bound_lo_ns: int | None = None
    bound_hi_ns: int | None = None
    bound_voters: list[str] = field(default_factory=list)   # the host standing for each operator in the bound
    point_voters: list[str] = field(default_factory=list)   # the host standing for each operator in the point estimate


def _on_qpc(samples: list[Sample]) -> bool:
    return bool(samples) and all(s.schema == SCHEMA for s in samples)


def timescale_of(samples: list[Sample]) -> str:
    """"qpc" when every sample is schema v2, else "system"."""
    return "qpc" if _on_qpc(samples) else "system"


def _clock(samples: list[Sample]):
    """The time a sample is placed by: q1_ns for v2 runs, t1_ns otherwise."""
    if _on_qpc(samples):
        for s in samples:
            if s.ok and s.q4_ns <= 0:
                raise ValueError(f"{s.server} round {s.round}: successful exchange without QPC times "
                                 "(q4_ns <= 0); it cannot be placed on the run's clock")
            if not s.ok and s.q1_ns <= 0:
                raise ValueError(f"{s.server} round {s.round}: no QPC reading (q1_ns <= 0); "
                                 "the sample cannot be placed on the run's clock")
        return lambda s: s.q1_ns
    return lambda s: s.t1_ns


def window_origin(samples: list[Sample]) -> int:
    """The instant `cut` starts from, on the clock it cuts on (0 for no samples)."""
    if not samples:
        return 0
    clock = _clock(samples)
    return min(clock(s) for s in samples)


def width_ns(window_s: float) -> int:
    """The window width in whole ns. RunError unless it is a finite number of at least 1 ns."""
    if not math.isfinite(window_s) or window_s <= 0:
        raise RunError("the window must be a finite number above zero")
    width = round(window_s * 1e9)
    if width < 1:
        raise RunError("the window is narrower than 1 ns")
    return width


def grid(samples: list[Sample], window_s: float, *, through_ns: int | None = None) -> tuple[int, int, int, int]:
    """(first, width, number of complete windows, last clock time): the run's window grid,
    validated before anything is allocated or any span is walked. RunError for a window that is
    not a usable width or a span of more than MAX_WINDOWS windows."""
    width = width_ns(window_s)
    if not samples:
        return 0, width, 0, 0
    clock = _clock(samples)
    first = window_origin(samples)
    last = max(clock(s) for s in samples)
    if through_ns is not None:
        # The last round can be empty. Never put a synthetic exchange in that round.
        last = max(last, through_ns)
    n = (last - first) // width
    if n > MAX_WINDOWS:
        raise RunError(f"the run's times span {n} windows of {window_s:g} s; "
                       f"more than {MAX_WINDOWS} windows is not one run")
    return first, width, n, last


def _split(samples: list[Sample], window_s: float, *, through_ns: int | None = None):
    """(first, width, complete windows, tail) cut on q1_ns for v2 runs, t1_ns otherwise."""
    first, width, n, _ = grid(samples, window_s, through_ns=through_ns)
    if not samples:
        return 0, width, [], []
    clock = _clock(samples)
    windows: list[list[Sample]] = [[] for _ in range(n)]
    tail: list[Sample] = []
    for s in samples:
        i = (clock(s) - first) // width
        (windows[i] if i < n else tail).append(s)
    return first, width, windows, tail


def cut(samples: list[Sample], window_s: float) -> tuple[list[list[Sample]], list[Sample]]:
    """Complete windows and the incomplete tail."""
    _, _, windows, tail = _split(samples, window_s)
    return windows, tail


def _estimates(window: list[Sample], qpc: bool, excluded: dict[str, str] | None = None) -> list[Estimate]:
    """Per-server estimates; one with a negative half-width (a server advertising a negative
    root distance) is left out, since it supports no interval. A server named in `excluded`
    (`sources.exclusions`) is marked not independent: it is kept, and never votes."""
    by_server: dict[str, list[Sample]] = defaultdict(list)
    for s in window:
        by_server[s.server].append(s)
    # Stable voter order also fixes the order of the floating-point slope sums.
    ests = [e for name in sorted(by_server) if (e := summarize(name, by_server[name]))]
    ests = [replace(e, independent=False) if excluded and e.server in excluded else e for e in ests]
    return [e for e in ests if (e.half_width_qpc_s if qpc else e.half_width_s) >= 0]


def _imedian(values: list[int]) -> int:
    """Median of integers kept exact (values are about 1e18; floats would round)."""
    v = sorted(values)
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) // 2


# --- rate bookkeeping: per window, the points of servers that may vote ---

def _rate_points(ests: list[Estimate]) -> dict[str, tuple[int, int]]:
    """This window's (x, o) per server that may vote in it."""
    return {e.server: (e.x_ns, e.o_ns) for e in ests if may_vote(e)}


def _by_operator(history: deque) -> dict[str, dict[str, list[tuple[int, int]]]]:
    """The history's points as operator -> server -> points, for `operator_rate`."""
    points: dict[str, dict[str, list[tuple[int, int]]]] = defaultdict(lambda: defaultdict(list))
    for window_points in history:
        for server, point in window_points.items():
            points[operator(server)][server].append(point)
    return points


def _reacquiring(index: int, acquiring: int, last_break: int | None) -> bool:
    """One of the `acquiring` windows after the last invalidated window (not that window)."""
    return last_break is not None and 0 < index - last_break <= acquiring


# --- voting ---

def conservative_interval(e: Estimate, x_ns: int) -> tuple[int, int]:
    """[lower, upper] in whole ns for UTC minus QPC at counter instant x_ns, from one estimate.

    Each end starts from the instant it was observed at and grows by `growth_ns` of its own
    distance to x_ns: the lower end from q_lower_ns (q4), the upper end from q_upper_ns (q1).
    Nothing fitted enters. An estimate with no raw ends (stated directly as o_ns +/-
    half_width_qpc_s at x_ns) has both ends at its x_ns, the half-width rounded up to a whole ns.
    """
    if e.lower_ns is not None and e.upper_ns is not None:
        lower, at_lower, upper, at_upper = e.lower_ns, e.q_lower_ns, e.upper_ns, e.q_upper_ns
    else:
        half = math.ceil(Fraction(e.half_width_qpc_s) * 10**9)
        lower, at_lower, upper, at_upper = e.o_ns - half, e.x_ns, e.o_ns + half, e.x_ns
    return lower - growth_ns(x_ns - at_lower), upper + growth_ns(x_ns - at_upper)


def _representatives(ests: list[Estimate], x_ns: int) -> list[tuple[int, int, str]]:
    """(lower, upper, server): for each operator, its narrowest conservative interval at x_ns.
    Hosts are taken in name order and only a strictly narrower one replaces the holder, so a tie
    goes to the name that sorts first and the order of `ests` does not matter."""
    chosen: dict[str, tuple[int, int, str]] = {}
    for e in sorted(ests, key=lambda e: (host_key(e.server), e.server)):
        lower, upper = conservative_interval(e, x_ns)
        op = operator(e.server)
        if op not in chosen or upper - lower < chosen[op][1] - chosen[op][0]:
            chosen[op] = (lower, upper, e.server)
    return list(chosen.values())


def _outward(ns: int, *, up: bool) -> float:
    """`ns` in seconds as a float no closer to zero-side than the exact value: at or above it
    when `up`, at or below it otherwise."""
    return math.nextafter(ns / 1e9, math.inf if up else -math.inf)


def _vote(r: WindowResult, ests: list[Estimate], centre_of) -> tuple[list[str], float] | None:
    """System timescale. Vote on `ests` for the members and the deepest overlap, take the bound
    from the same intervals, and record the bound, its radius about centre_of(members) and the
    deepest overlap. Returns (members, centre) or None when the quorum declines or there is no bound."""
    q = quorum_policy(ests)
    b = bound(ests) if q is not None else None
    if q is None or b is None:
        return None
    lo, hi, members = q
    low, high, pieces = b
    centre = centre_of(members)
    r.formed, r.claim_level, r.members = True, "L1", members
    r.bound_lo_s, r.bound_hi_s, r.bound_pieces = low - centre, high - centre, pieces
    r.provable_half_width_s = radius(centre, low, high)
    r.overlap_half_width_s = (hi - lo) / 2
    return members, centre


def _vote_qpc(r: WindowResult, ests: list[Estimate]) -> None:
    """Two separate votes on the servers that may vote:

    - the point estimate, the members (deepest overlap), span, biases and o_ns use each
      voter's point moved to r.x_ns with r.rate, its interval widened by the rate's error over
      the distance moved (unmoved and widened by RATE_UNKNOWN when there is no rate). The host
      standing for an operator here is the one with the tightest fitted interval (`point_voters`);
    - the bound uses each operator's narrowest `conservative_interval` at r.x_ns
      (`bound_voters`), in whole ns. Neither the fitted rate nor its error enters the choice or
      the ends: no spread of operator slopes can see an error common to all operators, so only
      the declared limit is safe.

    The window is formed when both votes succeed.
    """
    ests = [e for e in ests if may_vote(e)]
    if not ests:
        return
    err = r.rate_err if r.rate is not None and r.rate_err is not None else RATE_UNKNOWN
    rate = r.rate
    moved = {e.server: e.o_ns - (round(rate * (e.x_ns - r.x_ns)) if rate is not None else 0)
             for e in ests}
    base = min(e.o_ns for e in ests)
    rel = [replace(e, offset_s=(moved[e.server] - base) / 1e9,
                   half_width_s=e.half_width_qpc_s + err * abs(e.x_ns - r.x_ns) / 1e9) for e in ests]
    reps = _representatives(ests, r.x_ns)
    pieces = (region([(lower, upper) for lower, upper, _ in reps], len(reps) // 2 + 1)
              if len(reps) >= MIN_OPERATORS else [])
    q = quorum_policy(rel)
    if q is None or not pieces:
        return
    lo, hi, members = q
    centre = _imedian([moved[m] for m in members])
    low, high = pieces[0][0], pieces[-1][1]
    r.formed, r.claim_level, r.members, r.o_ns = True, "L1", members, centre
    r.bound_lo_ns, r.bound_hi_ns, r.bound_pieces = low, high, len(pieces)
    r.bound_lo_s, r.bound_hi_s = _outward(low - centre, up=False), _outward(high - centre, up=True)
    r.provable_half_width_s = _outward(max(centre - low, high - centre), up=True)   # reaches both ends
    r.overlap_half_width_s = (hi - lo) / 2
    r.bound_voters = sorted(server for _, _, server in reps)
    r.point_voters = sorted(v.server for v in eligible_voters(rel))
    values = [moved[m] for m in members]
    system = {e.server: e.offset_s for e in ests}
    r.span_s = (max(values) - min(values)) / 1e9
    r.biases_s = {m: (moved[m] - centre) / 1e9 for m in members}
    r.offset_s = statistics.median(system[m] for m in members)


def _vote_system(r: WindowResult, ests: list[Estimate]) -> None:
    offs = {e.server: e.offset_s for e in ests}
    got = _vote(r, ests, lambda members: statistics.median(offs[m] for m in members))
    if got is None:
        return
    members, centre = got
    r.span_s = max(offs[m] for m in members) - min(offs[m] for m in members)
    r.biases_s = {m: offs[m] - centre for m in members}
    r.offset_s = centre


def evaluate(samples: list[Sample], window_s: float = 60.0, *, invalid: dict[int, str] | None = None,
             through_ns: int | None = None,
             horizon: int = 10, acquiring: int = 5) -> tuple[list[WindowResult], list[Sample]]:
    """One WindowResult per complete window, and the incomplete tail.

    On the QPC timescale the rate comes from `operator_rate` over the
    per-server minimum-delay points of servers that may vote (not smeared,
    stratum <= MAX_STRATUM, judged window by window) in the trailing
    `horizon` windows including this one. An invalidated window discards the
    history, the rate and its error; the `acquiring` windows after it are
    marked `reacquiring` but stay `acquiring` False, so a profile that skips
    acquiring windows still judges them (only the run's first `acquiring`
    windows are `acquiring`).

    Which servers are independent sources is decided once, over the whole run
    (`sources.exclusions`): the others are kept and never vote, on either
    timescale, and never enter the rate.
    """
    invalid = invalid or {}
    qpc = _on_qpc(samples)
    excluded = exclusions(samples)
    first, width, windows, tail = _split(samples, window_s, through_ns=through_ns)
    history: deque[dict[str, tuple[int, int]]] = deque(maxlen=horizon)
    last_break: int | None = None
    results: list[WindowResult] = []
    for index, window in enumerate(windows):
        ests = _estimates(window, qpc, excluded)
        reason = invalid.get(index, "")
        if reason:
            last_break = index
        r = WindowResult(index=index, x_ns=first + index * width + width // 2,
                         timescale="qpc" if qpc else "system", formed=False,
                         acquiring=qpc and index < acquiring, invalidated=reason,
                         voters=len(eligible_voters(ests)),
                         reacquiring=qpc and not reason and _reacquiring(index, acquiring, last_break))
        if qpc:
            if reason:
                history.clear()
            else:
                history.append(_rate_points(ests))
                r.rate, r.rate_err = operator_rate(_by_operator(history)) or (None, None)
        if ests and not reason:
            (_vote_qpc if qpc else _vote_system)(r, ests)
        results.append(r)
    return results, tail
