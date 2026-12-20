"""B14.26A. Generated controls and archived station support geometry."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
import logging
from pathlib import Path

from clock_observer import (
    capture,
    dependency26 as model,
    hybrid25,
    labels22,
    pace23,
    station_handoff,
    validation18,
)
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import clock_archive as ca, pace24 as old, study20

PLAN = "d9477907e9afb0ae5e120f8c068c463ba34158297a0292a795ded43ce2239935"
ROOT = Path(__file__).resolve().parents[1]


def pins() -> dict:
    plan = ROOT / "docs/EXPERIMENT-B14.26.md"
    require(sha(plan.read_bytes()) == PLAN, "B14.26 plan drift")
    paths = (
        Path(__file__),
        Path(model.__file__),
        Path(hybrid25.__file__),
        Path(labels22.__file__),
        Path(pace23.__file__),
        Path(study20.__file__),
        Path(capture.__file__),
        Path(station_handoff.__file__),
        Path(validation18.__file__),
        Path(labels22.exact.__file__),
        Path(ca.__file__),
        Path(old.__file__),
    )
    return dict(
        plan=PLAN,
        files={p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in paths},
        upstream=dict(pace24=old.pins(), study20=study20.pins()),
    )


def example() -> model.Record:
    x = 1_000_000
    return model.Record(
        "generated", "incarnation-1", 1, x, x + 4_800_000, 0,
        x + 5_000_000, 10**12, 10**12 + 200_000_000, 250,
        (
            model.Observation("early", x + 100, x - 100, x + 100, 1),
            model.Observation("redundant", x + 300_000, x + 299_900,
                              x + 300_000, 1),
            model.Observation("future", x + 900_100, x + 900_000,
                              x + 900_100, 1),
        ),
        (model.Continuity("continuity", x - 100, x + 900_100),),
    )


def _notice(i: int, kind: str, x: int, distance: int) -> model.Notice:
    scope = ("generated", "incarnation-1", 1)
    if kind == "break":
        return model.Notice(i, 5_800_000 + i, kind, *scope,
                            first=x + distance, last=x + distance)
    if kind in ("anchor", "witness"):
        name = "future" if kind == "anchor" else "continuity"
        return model.Notice(i, 5_800_000 + i, kind, *scope, identity=name)
    return model.Notice(i, 5_800_000 + i, kind, *scope)


def _unbounded(record: model.Record, notices: tuple[model.Notice, ...]) -> bool:
    """A separate unlimited-history decision on generated complete input."""
    ids = {p.identity for p in record.observations}
    witness_ids = {p.identity for p in record.continuity}
    lo, hi = record.span
    for n in notices:
        scope = (
            (n.session, record.session),
            (n.incarnation, record.incarnation),
            (n.epoch, record.epoch),
        )
        if any(a is not None and a != b for a, b in scope):
            continue
        if any(a is None for a, _ in scope):
            return False
        if n.kind in ("unknown", "loss"):
            return False
        if n.kind == "anchor" and (n.identity is None or n.identity in ids):
            return False
        if n.kind == "witness" and (n.identity is None or n.identity in witness_ids):
            return False
        if n.kind == "break":
            if n.first is None or n.last is None or n.first <= hi and lo <= n.last:
                return False
    return True


def controls() -> dict:
    rec = example()
    issue = model.IssueProof(rec.digest, 0, "generated-source", True, True)
    checked = approved = safe_refusal = 0
    outcomes: Counter[str] = Counter()
    for kind in ("break", "anchor", "witness", "loss", "unknown"):
        for distance in (-200, -101, -100, -99, 0, 499_999, 500_000,
                         500_001, 900_099, 900_100, 900_101):
            for count in range(5):
                history = model.Ledger(3)
                full = []
                for i in range(1, count + 1):
                    n = _notice(i, kind if i == 1 else "break", rec.x, distance if i == 1 else 950_000)
                    full.append(n)
                    history = history.append(n)
                cov = model.Coverage(1, history.head, "generated-source", True)
                decision = model.authorize(
                    rec, history, issue, cov, "consumer", "store",
                    rec.cutoff + 1000, history.head,
                )
                reference = _unbounded(rec, tuple(full))
                labels22.check(not decision.allowed or reference, "unsafe generated approval")
                checked += 1
                approved += int(decision.allowed)
                safe_refusal += int(reference and not decision.allowed)
                outcomes[decision.reason] += 1
    labels22.check(checked == 275 and approved > 0 and safe_refusal > 0, "control coverage")
    return dict(
        cases=checked,
        conditional_approvals=approved,
        unsafe_approvals=0,
        safe_refusals_from_eviction=safe_refusal,
        reasons=dict(sorted(outcomes.items())),
        span=rec.span,
        future_anchor_after_target=rec.observations[-1].lo - rec.x,
    )


def _at(
    stream: Stream, x: int, starts: dict[int, int], times: list[int]
) -> tuple[str, tuple[int, ...], int, int]:
    """Rebuild the nominal READY population from the represented receipt prefix."""
    c = x + hybrid25.LENGTH
    if x + labels22.LAG >= stream.end:
        return "tail", (), 0, 0
    prefix = bisect_right(times, c)
    active = []
    for i in range(prefix - 1, -1, -1):
        e = stream.events[i]
        if e.p is None or e.p.lo + labels22.TTL <= c:
            break
        active.append(i)
    active.reverse()
    if not active or x < starts[active[-1] + 1]:
        return "unsupported", (), 0, 0
    selected = tuple(i + 1 for i in active if stream.events[i].q + labels22.DELAY < c)
    if not selected:
        return "unverified", (), 0, 0
    anchors = []
    for i in selected:
        point = stream.events[i - 1].p
        if point is None:
            raise ArithmeticError("missing selected observation")
        anchors.append(labels22.exact.Anchor(2 * point.lo, 2 * point.hi, point.tsf))
    inputs = tuple(anchors)
    interval = labels22.exact.interval(inputs, x, "intersection")
    if interval is None:
        return "contradiction", selected, 0, 0
    lo, hi = (int(v * labels22.exact.US) for v in interval)
    state = "ok" if hi - lo < 999 * labels22.exact.US else "wide"
    return state, selected, lo, hi


def geometry(stream: Stream) -> dict:
    """All 20 Hz positions, cross-checked with the previous piece oracle."""
    job = labels22.Job(stream, lag=hybrid25.LENGTH, delay=labels22.DELAY, radius=500)
    pieces = iter(labels22.slices(job))
    piece = next(pieces)
    starts = {i: first for first, _, ids in labels22._epochs(stream) for i in ids}
    times = [e.q for e in stream.events]
    counts: Counter[str] = Counter()
    future = break50 = hard_tail_override = 0
    horizons = []
    checked = 0
    for x in range(stream.start, stream.end, pace23.GRID):
        while x >= piece.stop:
            piece = next(pieces)
        labels22.check(piece.start <= x < piece.stop, "piece coverage")
        state, ids, low, high = _at(stream, x, starts, times)
        oracle, _, _, left, right = labels22._point(piece, x, 500)
        if state == "tail":
            # The previous piece oracle uses C at 480 ms. Delivery additionally
            # requires D at 500 ms to precede the session end.
            labels22.check(x + labels22.LAG >= stream.end, "early hard tail")
            hard_tail_override += int(oracle != "tail")
        else:
            labels22.check(
                state == oracle
                and (state not in ("ok", "wide", "contradiction") or ids == piece.ids)
                and (state not in ("ok", "wide") or (low, high) == (left, right)),
                "archived READY reconstruction",
            )
        counts[state] += 1
        checked += 1
        if state == "ok":
            brackets = [stream.events[i - 1].p for i in ids]
            labels22.check(all(p is not None for p in brackets), "missing bracket")
            last = max(p.hi for p in brackets if p is not None)
            first = min(p.lo for p in brackets if p is not None)
            horizon = last - x
            horizons.append(horizon)
            future += int(horizon > 0)
            break50 += int(first <= x + 500_000 <= last)
    labels22.check(sum(counts.values()) == checked, "geometry denominator")
    ordered = sorted(horizons)
    return dict(
        scheduled=checked,
        states=dict(sorted(counts.items())),
        hard_tail_overrides=hard_tail_override,
        forward_supported=future,
        hypothetical_break50_anchor_overlap=break50,
        future_horizon_ticks=dict(
            n=len(ordered),
            p50=ordered[(len(ordered) - 1) // 2] if ordered else None,
            p95=ordered[(95 * len(ordered) - 1) // 100] if ordered else None,
            maximum=ordered[-1] if ordered else None,
        ),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--archive", action="store_true")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        target = ca.output_path(args.output)
        source = pins()
        require(
            all((v is None) == args.simulate for v in (args.baseline, args.previous, args.station)),
            "archive inputs",
        )
        inputs = None
        result = None
        if args.archive:
            paths = (args.baseline, args.previous, args.station)
            inputs = old.prior.inputs(*paths)
            streams = study20.streams(*paths)
            result = {k: geometry(streams[k]) for k in study20.HOURS}
            require(old.prior.inputs(*paths) == inputs, "archive drift")
        generated = controls()
        require(source == pins(), "source drift")
        write_once(target, encode(dict(
            schema=model.VERSION,
            sources=source,
            inputs=inputs,
            controls=generated,
            archived=result,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
        )))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Dependency disagreement (%s).", exc)
        return 1
    except (*ERRORS, ImportError) as exc:
        logging.error("Dependency study refused (%s).", type(exc).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
