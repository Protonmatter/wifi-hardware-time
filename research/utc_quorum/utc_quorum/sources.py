"""Which of a run's servers count as independent sources.

A vote is worth something only if it comes from a different place than the other votes. The
operator named by a host name is a claim; the resolved address is where the packets went. So a
server votes only when its address is known, is its only address in the run, and is not also
reached under a name of a different operator. Several names of one operator at one address are
one source: the name that sorts first stands for it. Excluded servers are still recorded and
reported; they take no part in a vote or in the rate.

Only names that could vote are weighed: a name with no successful reply at a voting stratum in
the whole run adds no vote, so it excludes nobody and is not listed (a stratum 3 monitor may sit
at a voter's address). A leap-smearing name is weighed even though it never votes, because it
says what its address serves.

The operator is still read from the host name (`estimate.operator`). That is a heuristic, not an
identity: a qualifying campaign must pin its roster and say who runs each host (spec decision D6).
"""
from __future__ import annotations

from .estimate import endpoint, host_key, operator
from .exchange import Sample
from .quorum import MAX_STRATUM

UNKNOWN = "address not recorded"
MOVED = "more than one address in one run"
SHARED = "address also reached under another operator's name"


def _alias(first: str) -> str:
    return f"alias of {first} (same address, same operator)"


def exclusions(samples: list[Sample]) -> dict[str, str]:
    """server -> why it is not an independent source in this run; a server not named is one.

    Decided over the whole run, from every row (failed ones included) of every server with at
    least one successful reply at stratum 1 to `MAX_STRATUM`, so the answer is the same in every
    window and does not depend on the order of the rows. A server given as an address literal is
    its own operator (`address:<literal>`), so a literal at a named host's address excludes
    both: nothing says the literal confirms the name.
    """
    candidates = {s.server for s in samples if s.ok and 1 <= s.stratum <= MAX_STRATUM}
    seen: dict[str, set[str]] = {}
    for s in samples:
        if s.server in candidates:
            seen.setdefault(s.server, set()).add(endpoint(s.ip))
    out: dict[str, str] = {}
    at: dict[str, list[str]] = {}
    for server, addresses in seen.items():
        if "" in addresses:
            out[server] = UNKNOWN
        elif len(addresses) > 1:
            out[server] = MOVED
        for address in addresses - {""}:
            at.setdefault(address, []).append(server)
    for servers in at.values():
        if len({operator(name) for name in servers}) > 1:
            for name in servers:
                out.setdefault(name, SHARED)
        else:
            first = min(servers, key=lambda name: (host_key(name), name))
            for name in servers:
                if name != first:
                    out.setdefault(name, _alias(first))
    return dict(sorted(out.items()))
