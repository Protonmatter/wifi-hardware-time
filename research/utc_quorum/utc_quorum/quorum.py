"""Operator lookup, interval intersection and the voting policy."""
from __future__ import annotations

from .estimate import ADDRESS_OPERATOR, Estimate, host_key, operator

MAX_STRATUM = 2     # the stated scope: stratum 1, or stratum 1-2 in a quorum
MIN_OPERATORS = 3   # below this a single wrong operator cannot be outvoted
# `operator` lives in estimate (smearing is decided per operator); it is imported here for callers too.


def _check_intervals(estimates: list[Estimate]) -> None:
    for e in estimates:
        if e.lo > e.hi:
            raise ValueError(f"inverted interval for {e.server}: lo {e.lo!r} > hi {e.hi!r}")


def intersect(estimates: list[Estimate], min_agree: int):
    """Marzullo sweep: the region covered by the most intervals.

    This is where the most voters agree. It is NOT a bound on UTC: one wrong
    voter nested inside correct ones can make it exclude the truth. Use
    `majority_region` / `bound` for a statement that holds.

    Returns (lo, hi, members) when at least `min_agree` intervals share a
    common region, else None. Servers outside `members` are the disagreeing
    ones ("falsetickers" in NTP terms).
    """
    _check_intervals(estimates)
    edges = sorted([(e.lo, -1) for e in estimates] + [(e.hi, +1) for e in estimates])
    best, depth, lo, hi = 0, 0, 0.0, 0.0
    for i, (x, kind) in enumerate(edges):
        depth -= kind
        if kind == -1 and depth > best:
            best, lo, hi = depth, x, edges[i + 1][0]
    if best < min_agree:
        return None
    return lo, hi, [e.server for e in estimates if e.lo <= lo and e.hi >= hi]


def may_vote(e: Estimate) -> bool:
    """Leap-smearing operators, servers above MAX_STRATUM, servers given as address literals and
    servers `sources` found not independent never vote (they are still recorded and reported)."""
    return (e.independent and not e.smeared and e.stratum <= MAX_STRATUM
            and not operator(e.server).startswith(ADDRESS_OPERATOR))


def eligible_voters(estimates: list[Estimate]) -> list[Estimate]:
    """One estimate per operator, its tightest interval, so several hosts
    steered to one time scale cannot form a majority alone. Only servers that
    `may_vote` take part."""
    voters: dict[str, Estimate] = {}
    for e in estimates:
        if not may_vote(e):
            continue
        op = operator(e.server)
        prev = voters.get(op)
        if prev is None or (e.half_width_s, host_key(e.server), e.server) < (
                prev.half_width_s, host_key(prev.server), prev.server):
            voters[op] = e
    return list(voters.values())


def quorum_policy(estimates: list[Estimate]):
    """Decide which servers may vote and how many must agree.

    Voters are `eligible_voters(estimates)`. Returns intersect(voters,
    majority), or None when too few operators qualify. The returned region is
    where the most voters agree; it is not a bound (see `bound`).
    """
    voters = eligible_voters(estimates)
    if len(voters) < MIN_OPERATORS:
        return None
    return intersect(voters, len(voters) // 2 + 1)


def region(intervals: list[tuple], min_agree: int) -> list[tuple]:
    """Closed pieces where at least `min_agree` of the closed intervals (lo, hi) overlap, sorted;
    [] when none. A piece may be a single point. Comparisons only: integers stay exact."""
    for lo, hi in intervals:
        if lo > hi:
            raise ValueError("inverted interval: lower end above upper end")
    # starts (0) sort before ends (1) at equal coordinates, so touching intervals meet in a point,
    # and no piece can touch the next one
    events = sorted([(lo, 0) for lo, _ in intervals] + [(hi, 1) for _, hi in intervals])
    pieces: list[tuple] = []
    depth, start = 0, None
    for x, kind in events:
        if kind == 0:
            depth += 1
            if depth >= min_agree and start is None:
                start = x
        else:
            depth -= 1
            if start is not None and depth < min_agree:
                pieces.append((start, x))
                start = None
    return pieces


def majority_region(estimates: list[Estimate], min_agree: int) -> list[tuple[float, float]]:
    """`region` over the estimates' [lo, hi]. Input not modified."""
    _check_intervals(estimates)
    return region([(e.lo, e.hi) for e in estimates], min_agree)


def bound(estimates: list[Estimate]) -> tuple[float, float, int] | None:
    """The region UTC lies in if a majority of eligible operators are right.

    (lowest piece start, highest piece end, number of pieces), or None exactly
    when `quorum_policy` declines.
    """
    voters = eligible_voters(estimates)
    if len(voters) < MIN_OPERATORS:
        return None
    pieces = majority_region(voters, len(voters) // 2 + 1)
    if not pieces:
        return None
    return pieces[0][0], pieces[-1][1], len(pieces)


def radius(centre: float, lo: float, hi: float) -> float:
    """Distance from `centre` to the far end of [lo, hi]."""
    return max(centre - lo, hi - centre)
