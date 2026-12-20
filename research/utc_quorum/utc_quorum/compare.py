"""Contamination rates and their Wilson intervals, for comparing two labelled runs.

An exchange is contaminated when its delay exceeds its own server's best delay
in the same list by more than `spike_ms`. Only valid (ok) exchanges count.
Only a path present in both runs is compared: one server at one address over one interface.
"""
from __future__ import annotations

from math import sqrt

from .estimate import endpoint
from .exchange import Sample


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def contamination(samples: list[Sample], spike_ms: float = 5.0) -> tuple[int, int]:
    """(contaminated, valid) over the samples given."""
    best: dict[str, float] = {}
    valid = [s for s in samples if s.ok]
    for s in valid:
        best[s.server] = min(best.get(s.server, s.delay_s), s.delay_s)
    k = sum(1 for s in valid if (s.delay_s - best[s.server]) * 1e3 > spike_ms)
    return k, len(valid)


def compare(a: list[Sample], b: list[Sample], min_n: int = 300) -> dict:
    """Both arms' contamination rates (None for an arm with no valid exchange), their Wilson
    intervals and whether they are separated (both arms at least `min_n` valid exchanges)."""
    ka, na = contamination(a)
    kb, nb = contamination(b)
    ci_a, ci_b = wilson(ka, na), wilson(kb, nb)
    separated = na >= min_n and nb >= min_n and (ci_a[1] < ci_b[0] or ci_b[1] < ci_a[0])
    return dict(rate_a=ka / na if na else None, ci_a=ci_a, n_a=na,
                rate_b=kb / nb if nb else None, ci_b=ci_b, n_b=nb, separated=separated)


def label_warning(name: str, samples: list[Sample]) -> str | None:
    """A warning when one run carries more than one label (it mixes conditions), else None."""
    labels = sorted({s.label for s in samples})
    return f"{name} carries more than one label: {labels}" if len(labels) > 1 else None


def _missing(a: list[Sample], b: list[Sample]) -> dict:
    """Sent and failed counts for both arms: a different loss rate is shown, not hidden."""
    return dict(sent_a=len(a), failed_a=sum(not s.ok for s in a), sent_b=len(b), failed_b=sum(not s.ok for s in b))


def matched(rows: list[tuple[str, dict]], z: float = 1.96) -> tuple[float | None, tuple[float, float] | None]:
    """(difference, interval) of the contamination rate, arm b minus arm a, over servers
    compared like with like.

    Each server is one stratum with the same weight in both arms, w = n_a n_b / (n_a + n_b)
    normalised to 1 (the Mantel-Haenszel weight), so a change in how much of a run each server
    makes up cannot move the result. The interval combines each stratum's Newcombe interval for
    a difference (built from the two Wilson intervals) by weighted squares. (None, None) when no
    server has valid exchanges in both arms.
    """
    strata = [(r["n_a"] * r["n_b"] / (r["n_a"] + r["n_b"]), r) for _, r in rows if r["n_a"] and r["n_b"]]
    total = sum(w for w, _ in strata)
    if not total:
        return None, None
    diff = below = above = 0.0
    for w, r in strata:
        w /= total
        (la, ua), (lb, ub) = wilson(round(r["rate_a"] * r["n_a"]), r["n_a"], z), wilson(round(r["rate_b"] * r["n_b"]), r["n_b"], z)
        diff += w * (r["rate_b"] - r["rate_a"])
        below += w * w * ((r["rate_b"] - lb) ** 2 + (ua - r["rate_a"]) ** 2)
        above += w * w * ((ub - r["rate_b"]) ** 2 + (r["rate_a"] - la) ** 2)
    return diff, (diff - sqrt(below), diff + sqrt(above))


def _paths(samples: list[Sample]) -> dict[tuple[str, str, str], list[Sample]]:
    """The samples of each path: (server, address in canonical spelling, interface)."""
    out: dict[tuple[str, str, str], list[Sample]] = {}
    for s in samples:
        out.setdefault((s.server, endpoint(s.ip) or s.ip, s.iface), []).append(s)
    return out


def compare_runs(a: list[Sample], b: list[Sample], min_n: int = 300) -> list[tuple[str, dict]]:
    """(server, compare(...)) for each path present in both runs, sorted, then ("overall", ...).

    A path is one server at one address over one interface: the same name at another address,
    or over another interface, is another route and is not compared with this one (third
    review, P1). A row is named by its server, or `server #k` when a server has several paths in
    both runs. Each row also carries `sent_a`, `failed_a`, `sent_b`, `failed_b`.

    The overall row's `rate_*`, `ci_*` and `n_*` are the raw pooled figures of the servers named
    in both runs, kept as a description; its `separated` is not taken from them. Pooled rates
    move when only the mix of servers does (0% and 50% servers weighted 900/300 then 300/900
    pool to 12.5% and 37.5% with no server changing: second review, P1). `separated` comes from
    `matched`: true when the matched interval excludes zero and each arm holds at least `min_n`
    valid exchanges on the paths that interval was computed from (`matched_n_a`,
    `matched_n_b`). Exchanges on any other path support nothing about a difference between the
    arms and are counted as `unmatched_a` and `unmatched_b`; `excluded_strata` is how many paths
    were left out (in one arm only, or with nothing valid in one arm), and `endpoint_changes`
    names the servers present in both runs whose paths are not the same in both.
    `matched_difference` and `matched_ci` are None when nothing is comparable.
    """
    paths_a, paths_b = _paths(a), _paths(b)
    shared = sorted(set(paths_a) & set(paths_b))
    per_server = [key[0] for key in shared]
    rows, seen = [], dict.fromkeys(per_server, 0)
    for key in shared:
        seen[key[0]] += 1
        name = key[0] if per_server.count(key[0]) == 1 else f"{key[0]} #{seen[key[0]]}"
        scope = "endpoint and interface label" if key[2].strip() else "endpoint only"
        rows.append((name, dict(compare(paths_a[key], paths_b[key], min_n), match_scope=scope,
                                **_missing(paths_a[key], paths_b[key]))))
    keep = {s.server for s in a} & {s.server for s in b}
    pooled_a, pooled_b = [s for s in a if s.server in keep], [s for s in b if s.server in keep]
    overall = dict(compare(pooled_a, pooled_b, min_n), **_missing(pooled_a, pooled_b))
    diff, ci = matched(rows)
    used = [r for _, r in rows if r["n_a"] and r["n_b"]]      # the strata `matched` weighs: valid exchanges in both arms
    n_a, n_b = sum(r["n_a"] for r in used), sum(r["n_b"] for r in used)
    overall.update(
        match_scope=("no matches" if not used else "endpoint only" if any(
            r["match_scope"] == "endpoint only" for r in used) else "endpoint and interface label"),
        matched_difference=diff, matched_ci=ci, matched_n_a=n_a, matched_n_b=n_b,
        unmatched_a=sum(s.ok for s in a) - n_a, unmatched_b=sum(s.ok for s in b) - n_b,
        excluded_strata=len(set(paths_a) | set(paths_b)) - len(used),
        endpoint_changes=sorted(name for name in keep
                                if {k for k in paths_a if k[0] == name} != {k for k in paths_b if k[0] == name}),
        separated=bool(ci and n_a >= min_n and n_b >= min_n and (ci[0] > 0 or ci[1] < 0)))
    rows.append(("overall", overall))
    return rows
