"""Versioned acceptance profiles, measuring, judging, and immutable result files.

A profile fixes what is measured and the limits it is judged against before a
run is read. `measure` and `judge` are pure. Every complete window stays in
every denominator; a limit that was never declared is `not declared`, never a
pass, and a limit with nothing measured is `no data`.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import secrets
from pathlib import Path

from .windows import WindowResult

# Profiles are never edited once added. A changed value is a new profile ID
# (and a new run), never a re-judged old one.
PROFILES: dict[str, dict] = {
    "wht/utc-quorum-acceptance-v1": {
        # Declared about 30 minutes into the historical hour, before any of
        # its measurements were read.
        "declared_utc": "2026-12-16T22:48:44Z",
        "timescale": "system",
        "skip_acquiring": False,
        "criteria": {
            "quorum_coverage_min": 0.995,      # fraction of windows in which a quorum forms
            "span_under_1ms_min": 0.95,        # fraction of ALL windows whose voters agree within 1 ms
            "span_max_ms": 2.0,                # worst voter disagreement allowed in any quorum window
            "voter_bias_range_max_ms": 0.5,    # widest p5-p95 range of any voter's offset minus the quorum median
        },
    },
}


MIN_WINDOWS = 30   # fewer judged windows than this is insufficient evidence for a verdict
MIN_AGREEING = 3   # operators that must agree in a window, for a QPC-timescale profile that names no other number


def min_agreeing(profile: dict) -> int | None:
    """The fewest operators whose agreement makes a window count, or None for a plain majority.

    A window forms when a majority of its eligible operators overlap, and a majority of three
    is two: two operators 0.1 ms apart with the third 40 ms away form a window with a 0.1 ms
    span (third review). That is the right diagnostic and not three operators agreeing, so a
    profile states the number it needs as `min_agreeing`, before the run. The one profile
    declared before this rule (v1, system timescale) names none and keeps the majority scores it
    was declared with; every profile on the QPC timescale is newer than the rule, and one that
    names no number is read as `MIN_AGREEING`. ValueError for a number that is not a count of at
    least 2."""
    if "min_agreeing" in profile:
        value = profile["min_agreeing"]
        if type(value) is not int or value < 2:
            raise ValueError("a profile's min_agreeing must be a whole number of at least 2")
        return value
    return MIN_AGREEING if profile["timescale"] == "qpc" else None


def _agreed(r: WindowResult, minimum: int | None) -> bool:
    return r.formed and (minimum is None or len(r.members) >= minimum)


def below_minimum(results: list[WindowResult], *, skip_acquiring: bool, min_agreeing: int | None) -> int:
    """Judged windows that formed with fewer agreeing operators than `min_agreeing`. They stay
    in every denominator and count as not agreeing; this is how many there were."""
    return sum(r.formed and not _agreed(r, min_agreeing) for r in _judged(results, skip_acquiring))


def rank(sorted_vals: list[float], q: float) -> float:
    """Nearest-rank percentile: sorted_vals[ceil(q * n) - 1]."""
    n = len(sorted_vals)
    return sorted_vals[min(n - 1, max(0, math.ceil(round(q * n, 9)) - 1))]


def _judged(results: list[WindowResult], skip_acquiring: bool) -> list[WindowResult]:
    return [r for r in results if not (skip_acquiring and r.acquiring)]


def judged_windows(results: list[WindowResult], *, skip_acquiring: bool) -> int:
    """How many windows the profile judges: every complete window, less the run's first
    `acquiring` windows when the profile skips them."""
    return len(_judged(results, skip_acquiring))


def voter_biases_ms(results: list[WindowResult], *, skip_acquiring: bool,
                    min_agreeing: int | None = None) -> dict[str, list[float]]:
    """Each voter's offset minus the quorum centre, in ms, over the judged windows it voted in
    (with `min_agreeing`: only the windows in which at least that many agreed)."""
    out: dict[str, list[float]] = {}
    for r in _judged(results, skip_acquiring):
        if not _agreed(r, min_agreeing):
            continue
        for server, b in r.biases_s.items():
            out.setdefault(server, []).append(b * 1e3)
    return out


def measure(results: list[WindowResult], *, skip_acquiring: bool,
            min_agreeing: int | None = None) -> dict[str, float | None]:
    """The four measured values. With `min_agreeing`, a window counts as agreeing only when at
    least that many operators are in its deepest overlap: one that formed with fewer stays in
    both denominators and counts against coverage and the under-1 ms share, exactly as a window
    that did not form does, and lends neither its span nor its biases to the other two."""
    judged = _judged(results, skip_acquiring)
    formed = [r for r in judged if _agreed(r, min_agreeing)]
    spans = [r.span_s for r in formed if r.span_s is not None]
    ranges = []
    for vals in voter_biases_ms(results, skip_acquiring=skip_acquiring, min_agreeing=min_agreeing).values():
        vs = sorted(vals)
        ranges.append(rank(vs, 0.95) - rank(vs, 0.05))
    n = len(judged)
    return {
        "quorum_coverage_min": len(formed) / n if n else None,
        "span_under_1ms_min": sum(s < 0.001 for s in spans) / n if n else None,
        "span_max_ms": max(spans) * 1e3 if spans else None,
        "voter_bias_range_max_ms": max(ranges) if ranges else None,
    }


def judge(measured: dict, criteria: dict) -> dict[str, str]:
    verdicts: dict[str, str] = {}
    for key in [*measured, *(k for k in criteria if k not in measured)]:
        got, limit = measured.get(key), criteria.get(key)
        if limit is None:
            verdicts[key] = "not declared"
        elif got is None:
            verdicts[key] = "no data"
        elif key.endswith("_min"):
            verdicts[key] = "PASS" if got >= limit else "FAIL"
        else:
            verdicts[key] = "PASS" if got <= limit else "FAIL"
    return verdicts


def outcome(verdicts: dict[str, str], *, insufficient: bool = False, exploratory: bool = False) -> int:
    """Exit code of a judged run: 1 if any FAIL; else 3 if the run is `insufficient` (a run
    precondition is unmet), `exploratory` (judged under a profile declared after it started, or
    at another window than the declared one), or any verdict is not PASS (an empty set
    included, since nothing was shown); else 0.

    0 therefore means one thing: a qualifying pass. An exploratory result with every criterion
    passing used to exit 0 with `exploratory: true` beside it (second review, P1); a caller
    reading only the exit code could not tell."""
    if "FAIL" in verdicts.values():
        return 1
    if insufficient or exploratory or not verdicts or any(v != "PASS" for v in verdicts.values()):
        return 3
    return 0


def result_bytes(payload: dict) -> bytes:
    return (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8")


def write_result(path: Path, payload: dict) -> None:
    """Create the file, accept an identical one, refuse to replace a different one.

    The bytes are written and flushed to a temporary file beside the target, which is then
    hard-linked into place: the link either creates the whole file or fails because one exists.
    A crash can leave a stray temporary file and never a partial result, and a partial result
    can never be mistaken for "a different result already exists"."""
    path = Path(path)
    data = result_bytes(payload)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    try:
        with open(tmp, "xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            if path.read_bytes() != data:
                raise FileExistsError(f"{path} exists with different content; results are never overwritten") from None
    finally:
        tmp.unlink(missing_ok=True)


def store_result(results_dir: Path, stem: str, profile_id: str, payload: dict) -> tuple[Path, bool]:
    """Write `<stem>.<profile>.json`; if a different result is already there, write
    `<stem>.<profile>.<8 hex of the payload's SHA-256>.json` beside it. Returns (path, alternate)."""
    base = f"{stem}.{profile_id.rsplit('/', 1)[-1]}"
    target = Path(results_dir) / f"{base}.json"
    try:
        write_result(target, payload)
        return target, False
    except FileExistsError:
        digest = hashlib.sha256(result_bytes(payload)).hexdigest()[:8]
        alt = Path(results_dir) / f"{base}.{digest}.json"
        write_result(alt, payload)
        return alt, True
