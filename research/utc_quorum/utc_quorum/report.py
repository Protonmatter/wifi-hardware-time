"""Run-level reporting: what `analyze.py` prints and writes, as testable functions.

Everything here is pure except the two small loaders and `code_hashes`, which
only read files. Number formats and wording of the printed sections are the
user-facing contract of `analyze.py`; additions go after them.
"""
from __future__ import annotations

import hashlib
import json
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .acceptance import rank, voter_biases_ms
from .conditions import (clock_steps, gap_spans, invalid_windows, link_spans, link_unknown_spans,
                         max_snapshot_gap_s, windows_touching)
from .estimate import Estimate, selected
from .exchange import MAX_TIME_FROM_MEDIAN_NS, SCHEMA, RunError, Sample
from .quorum import bound, eligible_voters, quorum_policy
from .windows import WindowResult, grid, timescale_of

SPIKE_MS = 5.0  # excess delay over a server's best that marks an exchange as contaminated
DECLARED_WINDOW_S = 60.0   # the window every profile is declared for; any other makes a result exploratory

# Stated in every result (spec P15, P17): what this kind of run cannot see or claim.
LIMITS = [
    "conditions are sampled once per 60 s; a change of association between two snapshots would not be seen",
    "one host, one network, one access point: the result does not generalise",
    "the bound is conditional: a majority of voting operators within their advertised root distance, "
    "and the counter's rate error within 100 ppm; neither is measured here",
    "agreement among servers is not accuracy against UTC: no independent reference is in this result",
]
LEGACY_LINE = "interval widths are legacy (schema v1): recorded from the QPC delay, not recomputed"


def load_manifest(path: Path) -> dict | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_conditions(path: Path, data: bytes | None = None) -> tuple[list[dict], list[str]]:
    """Snapshot rows from a conditions file; ([], []) when there is none. With `data`, those
    bytes are parsed and the file is not read."""
    path = Path(path)
    if data is None and not path.exists():
        return [], []
    rows: list[dict] = []
    warnings: list[str] = []
    text = path.read_text(encoding="utf-8") if data is None else data.decode("utf-8")
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("not a JSON object")
            rows.append(row)
        except ValueError as exc:
            warnings.append(f"{path.name}: line {n} skipped ({type(exc).__name__}: {exc})")
    return rows, warnings


def _time(timescale: str):
    return (lambda s: s.q1_ns) if timescale == "qpc" else (lambda s: s.t1_ns)


def poll_period(samples: list[Sample], manifest: dict | None) -> float | None:
    """The manifest's `period_s`, else the median spacing of consecutive rounds' first
    exchanges; None when the run has fewer than two rounds."""
    if manifest and isinstance(manifest.get("period_s"), (int, float)) and manifest["period_s"] > 0:
        return float(manifest["period_s"])
    clock = _time(timescale_of(samples))
    first: dict[int, int] = {}
    for s in samples:
        t = clock(s)
        if t > 0 and (s.round not in first or t < first[s.round]):
            first[s.round] = t
    times = [first[r] for r in sorted(first)]
    spacing = [(b - a) / 1e9 for a, b in zip(times, times[1:])]
    return statistics.median(spacing) if spacing else None


def invalidation(samples: list[Sample], snaps: list[dict], period_s: float | None,
                 window_s: float, *, through_ns: int | None = None) -> tuple[dict[int, str], int]:
    """(window index -> reason, unreadable snapshot count).

    Events and the cut share one clock: QPC for a QPC-timescale run, the system
    clock otherwise. A snapshot whose state could not be read, or that lacks
    that clock's time key, is unreadable: it is counted, and dropped before
    link changes are derived, so a failed read never looks like a link change.
    A link change between two consecutive readable snapshots invalidates every
    window from the one holding the earlier to the one holding the later; a
    gap invalidates every window it overlaps. Without a poll period there is
    no gap check.

    Nothing is walked before it is bounded (second review, R45): the window grid is validated
    first, every span is clipped to it, and a readable snapshot whose time is out of order or
    more than 7 days from the run is a RunError, not a span to expand.
    """
    qpc = timescale_of(samples) == "qpc"
    key = "q_ns" if qpc else "t_ns"
    first, _, n_windows, last = grid(samples, window_s, through_ns=through_ns)
    readable = readable_snapshots(snaps, key, first, last)
    unreadable = len(snaps) - len(readable)
    spans: list[tuple] = list(link_spans(readable, time_key=key))
    if period_s is not None:
        clock = _time("qpc" if qpc else "system")
        spans += gap_spans(sorted(t for t in map(clock, samples) if t > 0), period_s)
    events = clock_steps(samples) if qpc else []
    return invalid_windows(events, first, window_s, spans=spans, last_index=n_windows), unreadable


def readable_snapshots(snaps: list[dict], key: str, first_ns: int, last_ns: int) -> list[dict]:
    """The snapshots whose state was read and that carry this clock's time. RunError when they
    are not in time order, or one is more than 7 days from the run: either means the file is
    not this run's record."""
    readable = [s for s in snaps if s.get("state") is not None and type(s.get(key)) is int]
    times = [s[key] for s in readable]
    if any(b < a for a, b in zip(times, times[1:])):
        raise RunError("conditions snapshots are not in time order")
    if any(t < first_ns - MAX_TIME_FROM_MEDIAN_NS or t > last_ns + MAX_TIME_FROM_MEDIAN_NS for t in times):
        raise RunError("a conditions snapshot's time is far outside the run")
    return readable


def link_unknown(samples: list[Sample], snaps: list[dict], period_s: float | None, window_s: float,
                 *, through_ns: int | None = None) -> set[int]:
    """Indices of the complete windows some part of which no evidence covers (QPC runs).

    A window is covered when consecutive `connected` snapshots with a link identity, no more
    than `max_snapshot_gap_s` apart, span all of it. A single snapshot covers nothing, whatever
    it says and wherever it is: one disconnected record at counter zero used to turn "not
    checked" into a pass (second review, P1). Unknown is not broken: these windows are still
    judged, and the run cannot qualify.
    """
    first, width, n_windows, last = grid(samples, window_s, through_ns=through_ns)
    readable = readable_snapshots(snaps, "q_ns", first, last)
    spans = link_unknown_spans(readable, first, first + n_windows * width,
                               round(max_snapshot_gap_s(period_s) * 1e9))
    return windows_touching(spans, first, width, n_windows)


def clip_invalidation(invalid: dict[int, str], n_windows: int) -> dict[int, str]:
    """Only complete windows are judged: drop indices at or beyond `n_windows` (a gap that
    ends in the incomplete tail names the tail's index)."""
    return {k: v for k, v in invalid.items() if 0 <= k < n_windows}


def _utc_ns(text: str) -> int:
    if not isinstance(text, str) or not text.endswith("Z"):
        raise ValueError(f"not an ISO 8601 UTC time ending in Z: {text!r}")
    moment = datetime.fromisoformat(text[:-1])
    if moment.tzinfo is not None:
        raise ValueError("UTC text must not include both an offset and Z")
    moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp()) * 10**9 + moment.microsecond * 1000


def exploratory(declared_utc: str, run_start_ns: int) -> bool:
    """True when the profile was declared after the run started (system UTC, ns since the epoch)."""
    return _utc_ns(declared_utc) > run_start_ns


def run_start_ns(samples: list[Sample], manifest: dict | None, *, strict: bool = False) -> int:
    """A campaign declaration cannot be moved past its first observed clock read."""
    first = min(samples, key=lambda s: (s.q1_ns, s.t1_ns)).t1_ns
    if manifest:
        try:
            start = _utc_ns(manifest["started_utc"])
        except (KeyError, ValueError, TypeError) as exc:
            if strict:
                raise RunError("the campaign start time cannot be read") from exc
        else:
            if strict and start > first:
                raise RunError("the manifest starts after the first exchange")
            return start
    return first


def run_reasons(*, declared_late: bool, window_s: float, judged: int, min_windows: int, qpc: bool,
                readable_snapshots: int, link_unknown: int = 0, windows: int = 0,
                completion: list[str] | tuple[str, ...] = (), other_profile: str | None = None) -> list[str]:
    """Why a result is exploratory or insufficient, one printed line each, in a fixed order.

    Exploratory: the profile was declared after the run started, or the window is not the
    declared 60 s. Insufficient: fewer than `min_windows` judged windows; a schema v2 run whose
    link continuity was not checked (no conditions file, or no readable snapshot) or whose link
    state is not established for `link_unknown` of its `windows` windows; and every reason
    `evidence.completion` gives. Any one reason stops the result qualifying."""
    reasons = []
    if declared_late:
        reasons.append("exploratory: the profile was declared after this run started")
    if window_s != DECLARED_WINDOW_S:
        reasons.append(f"exploratory: window is not the declared {DECLARED_WINDOW_S:g} s")
    if other_profile:        # `evidence.profile_mismatch`: the capture named another profile, or another definition
        reasons.append(other_profile)
    if judged < min_windows:
        reasons.append(f"insufficient evidence: {judged} judged windows, minimum {min_windows}")
    if qpc and readable_snapshots == 0:
        reasons.append("link continuity was not checked")
    elif qpc and link_unknown:
        reasons.append(f"insufficient evidence: link state not established for {link_unknown} of {windows} windows")
    reasons.extend(completion)
    return reasons


LEGACY_STATUS = "legacy replay"
CAMPAIGN_STATUS = "campaign"
NOT_A_CAMPAIGN = "insufficient evidence: a schema v1 run is a legacy replay, not a campaign"


def qualification(code: int, legacy_replay: bool) -> str:
    """What an outcome is a qualification of: `campaign` (exit 0 on a run with its manifest,
    link record and completion record), `legacy replay` (exit 0 on a schema v1 run, which has
    none of those and is scored on its rows alone), or `none`. A replay that passes keeps its
    exit code and its scores; it is never called a campaign (third review, P1)."""
    if code != 0:
        return "none"
    return LEGACY_STATUS if legacy_replay else CAMPAIGN_STATUS


def qualification_line(code: int, verdicts: dict[str, str], reasons: list[str], legacy_replay: bool = False) -> str:
    """The one line that says what the exit code means. Exit 0 on a run with its evidence is a
    qualifying pass; exit 0 on a schema v1 run is a legacy replay pass and says so; nothing else
    is either: an exploratory result, however clean, is not one."""
    if code == 0 and legacy_replay:
        return ("qualification: LEGACY REPLAY PASS (not a campaign qualification: a schema v1 run has no "
                "manifest, link record or completion record to qualify on)")
    if code == 0:
        return "qualification: QUALIFYING PASS"
    why = ["a criterion failed"] if "FAIL" in verdicts.values() else []
    why += reasons
    if any(v not in ("PASS", "FAIL") for v in verdicts.values()):
        why.append("a criterion has no data or no declared limit")
    return f"qualification: not qualifying ({'; '.join(why)})"


def is_exploratory(reasons: list[str]) -> bool:
    return any(r.startswith("exploratory: ") for r in reasons)


def is_insufficient(reasons: list[str]) -> bool:
    """True when a run precondition is unmet: the outcome is then 1 on any FAIL, else 3."""
    return any(r.startswith("insufficient evidence: ") or r == "link continuity was not checked" for r in reasons)


def legacy_widths(samples: list[Sample]) -> bool:
    """True when the run's estimates carry `legacy_width`: a successful schema v1 exchange."""
    return any(s.ok and s.schema != SCHEMA for s in samples)


def run_summary(ests: list[Estimate], samples: dict[str, list[Sample]]) -> list[str]:
    """The whole-run quorum lines printed under the per-server table. Each server contributes
    its single best exchange, taken at its own time, so this is a comparison across time, not a
    window: the region where a majority of those intervals overlap is not a bound at any one
    instant, and the lines say so."""
    q = quorum_policy(ests)
    b = bound(ests)
    if not q or not b:
        return ["quorum: declined (too few eligible operators, or no majority overlap)"]
    lo, hi, members = q
    blo, bhi, _ = b
    times = [s.t1_ns for s in (selected(samples.get(v.server, [])) for v in eligible_voters(ests)) if s]
    apart = (max(times) - min(times)) / 1e9
    return [
        f"quorum of {len(members)}: {', '.join(members)}",
        f"  overlap region of each voter's best exchange: [{blo * 1e3:+.3f}, {bhi * 1e3:+.3f}] ms "
        f"(taken up to {apart:.1f} s apart; not a bound at any one instant)",
        f"  tightest overlap (not a bound): [{lo * 1e3:+.3f}, {hi * 1e3:+.3f}] ms",
        f"  selected exchanges span {apart:.1f} s of the run",
        "  this summary compares exchanges taken at different times; use analyze.py for per-window results",
    ]


def server_rows(samples: list[Sample]) -> list[tuple[str, int, int, float]]:
    """(server, sent, failed, contaminated fraction of its good exchanges)."""
    per: dict[str, list[Sample]] = defaultdict(list)
    for s in samples:
        per[s.server].append(s)
    rows = []
    for server, ss in per.items():
        good = [s for s in ss if s.ok]
        best = min((s.delay_s for s in good), default=0.0)
        spikes = sum((s.delay_s - best) * 1e3 > SPIKE_MS for s in good)
        rows.append((server, len(ss), len(ss) - len(good), spikes / len(good) if good else 0.0))
    return rows


def summary_line(name: str, samples: list[Sample], n_windows: int, window_s: float) -> str:
    hours = (samples[-1].t1_ns - samples[0].t1_ns) / 3.6e12
    return (f"run {name}: {hours * 60:.1f} min, {len(samples)} exchanges, "
            f"{n_windows} complete {window_s:g} s windows")


def agreement_lines(results: list[WindowResult], *, skip_acquiring: bool) -> list[str]:
    """Quorum, span, bound radius, overlap, agreement, median-offset lines and the voter
    table; empty if no window formed."""
    judged = [r for r in results if not (skip_acquiring and r.acquiring)]
    formed = [r for r in judged if r.formed]
    if not formed:
        return []
    def ms(values) -> list[float]:      # a formed window carries every one of these; None is for windows that did not form
        return [v * 1e3 for v in values if v is not None]
    spans = sorted(ms(r.span_s for r in formed))
    radii = sorted(ms(r.provable_half_width_s for r in formed))
    overlaps = sorted(ms(r.overlap_half_width_s for r in formed))
    medians = ms(r.offset_s for r in formed)
    outvoted = sum(r.voters - len(r.members) for r in formed)
    agreeing = sum(len(r.members) == r.voters for r in formed)
    lines = [
        f"quorum formed in {len(formed)}/{len(judged)} windows; operators outvoted: {outvoted}",
        f"voter agreement span ms: p50 {rank(spans, .5):.3f}  p90 {rank(spans, .9):.3f}  "
        f"p99 {rank(spans, .99):.3f}  max {spans[-1]:.3f}",
        f"bound radius (majority-compatible) ms:  p50 {rank(radii, .5):.3f}  max {radii[-1]:.3f}",
        f"tightest overlap half-width (not a bound) ms:  p50 {rank(overlaps, .5):.3f}  max {overlaps[-1]:.3f}",
        f"all voters agreeing in {agreeing} of {len(formed)} formed windows",
        f"quorum median offset ms: first {medians[0]:+.3f}  last {medians[-1]:+.3f}  "
        f"min {min(medians):+.3f}  max {max(medians):+.3f}   (server minus tablet clock)",
        f"\n{'voter':22}{'windows':>8}{'bias med ms':>13}{'p5-p95 ms':>11}",
    ]
    bias = voter_biases_ms(results, skip_acquiring=skip_acquiring)
    for server, vals in sorted(bias.items(), key=lambda kv: -len(kv[1])):
        vs = sorted(vals)
        lines.append(f"{server:22}{len(vs):>8}{statistics.median(vs):>13.3f}{rank(vs, .95) - rank(vs, .05):>11.3f}")
    return lines


def server_lines(samples: list[Sample]) -> list[str]:
    lines = [f"\n{'server':22}{'sent':>6}{'failed':>8}{'contaminated':>14}"]
    for server, sent, failed, frac in server_rows(samples):
        lines.append(f"{server:22}{sent:>6}{failed:>8}{frac:>13.1%}")
    return lines


def acceptance_lines(measured: dict, criteria: dict, verdicts: dict, *, profile_id: str, declared_utc: str,
                     exploratory: bool) -> list[str]:
    lines = [f"\nacceptance profile {profile_id}, declared {declared_utc}"]
    if exploratory:
        lines.append("exploratory: the profile was declared after this run started")
    for key, verdict in verdicts.items():
        got, limit = measured.get(key), criteria.get(key)
        lines.append(f"  {key:26} measured {'-' if got is None else format(got, '.4f'):>9}   "
                     f"limit {'-' if limit is None else limit!s:>7}   {verdict}")
    return lines


def code_hashes(package_dir: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(package_dir).glob("*.py"))}


def result_payload(*, run_path: Path, profile_id: str, profile: dict, window_s: float, measured: dict,
                   verdicts: dict, n_windows: int, n_formed: int, n_tail: int, invalid: dict[int, str],
                   unreadable: int, warnings: list[str], code: dict[str, str], exploratory: bool,
                   outcome: int, judged_windows: int, min_windows: int, reasons: list[str],
                   legacy_widths: bool, completion: str = "not recorded", legacy_replay: bool = False,
                   link_unknown_windows: int = 0, excluded_sources: dict[str, str] | None = None,
                   inputs: dict[str, str | None] | None = None,
                   entry_points: dict[str, str] | None = None, capture_contract: int | None = None,
                   run_sha256: str | None = None, min_agreeing: int | None = None,
                   windows_below_min_agreeing: int = 0, campaign_mode: bool = False,
                   declared_profile: dict[str, str] | None = None) -> dict:
    """Deterministic: nothing here depends on when the analysis ran.

    `qualification` is `campaign`, `legacy replay` or `none` (see `qualification`), and
    `qualifying` is true for `campaign` only: a consumer reading that one flag can never take a
    replay of a schema v1 run for a campaign. `campaign_mode` records that the analysis was run
    with `--campaign`, under which a replay cannot exit 0. Everything the verdict was computed from
    is bound by hash: the run file, the manifest, conditions and completion record beside it
    (`inputs`, None for one that does not exist), the profile as evaluated, every module of the
    package (`code_sha256`) and the three entry points."""
    return dict(
        judged_windows=judged_windows, min_windows=min_windows, reasons=list(reasons),
        limits=list(LIMITS), legacy_widths=legacy_widths,
        qualifying=qualification(outcome, legacy_replay) == CAMPAIGN_STATUS,
        campaign_pass=campaign_mode and outcome == 0 and not legacy_replay and profile["timescale"] == "qpc",
        qualification=qualification(outcome, legacy_replay), campaign_mode=campaign_mode,
        completion=completion, legacy_replay=legacy_replay,
        link_unknown_windows=link_unknown_windows, capture_contract=capture_contract,
        min_agreeing=min_agreeing, windows_below_min_agreeing=windows_below_min_agreeing,
        declared_profile=declared_profile,
        sources=dict(excluded=dict(sorted((excluded_sources or {}).items()))),
        inputs=dict(inputs or {}), entry_points_sha256=dict(entry_points or {}),
        run=dict(name=Path(run_path).name,     # `run_sha256`: of the bytes that were parsed, when the caller holds them
                 sha256=run_sha256 or hashlib.sha256(Path(run_path).read_bytes()).hexdigest()),
        profile=dict(id=profile_id, declared_utc=profile["declared_utc"], timescale=profile["timescale"],
                     skip_acquiring=profile["skip_acquiring"], criteria=profile["criteria"],
                     sha256=hashlib.sha256(json.dumps(profile, sort_keys=True, separators=(",", ":"))
                                           .encode("utf-8")).hexdigest()),
        window_s=window_s, windows=n_windows, windows_formed=n_formed, tail_exchanges=n_tail,
        measured=measured, verdicts=verdicts, exploratory=exploratory, outcome=outcome,
        invalidated_windows={str(k): v for k, v in sorted(invalid.items())},
        unreadable_snapshots=unreadable,
        warnings=[w.replace(str(run_path), Path(run_path).name) for w in warnings],
        code_sha256=code,
    )
