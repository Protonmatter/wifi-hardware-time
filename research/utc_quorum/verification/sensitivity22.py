"""B14.22B. Power and blind spots of the internal omission check."""

from __future__ import annotations
import argparse
from bisect import bisect_right
from collections import Counter
from dataclasses import replace
from fractions import Fraction as F
import logging
from pathlib import Path
import subprocess
from clock_observer import holdout22 as h, station
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import clock_archive as ca, holdout22 as base, study20 as old

PIN = "b12d4acda1104005e9a3a8a62f1014f2b5d7f37299d15aae65214146230616ac"
STEPS = (-1000, -750, -500, -250, -100, 0, 100, 250, 500, 750, 1000)
Band = tuple[F, F, F, F]  # Min/max lower, min/max upper (µs) over one eligible run.


def pins() -> dict:
    src = base.pins()
    root = Path(__file__).parents[1]
    plan = root / "docs" / "SENSITIVITY-B14.22B.md"
    for p in (plan, Path(__file__)):
        src[p.relative_to(root).as_posix()] = sha(p.read_bytes())
    require(src["docs/" + plan.name] == PIN, "sensitivity protocol")
    return src


def ranges(
    p: Point, slices: list[h.fifo.Slice], starts: list[int]
) -> tuple[list[Band], bool]:
    """Evaluate only after the primary auditor has checked full coverage."""
    bands = []
    later = False
    i = bisect_right(starts, p.lo) - 1
    require(i >= 0, "missing slice")
    while i < len(slices) and starts[i] <= p.hi:
        s = slices[i]
        a, b = max(s.start, p.lo), min(s.stop - 1, p.hi)
        first = h.exact.interval(s.anchors, a, "intersection")
        last = h.exact.interval(s.anchors, b, "intersection")
        if first is None or last is None or a > b:
            raise ArithmeticError("unverified interval")
        bands.append((first[0], last[0], first[1], last[1]))
        later |= any(anchor.lo > 2 * p.hi for anchor in s.anchors)
        i += 1
    return bands, later


def verdict(bands: list[Band], y: int) -> str:
    require(bool(bands), "missing predictions")
    if all(lo <= y and hi >= y + 1 for _, lo, hi, _ in bands):
        return "contained"
    # Within each eligible slice a cone edge moves by at most 0.10002 µs
    # per tick. It cannot skip the 1 µs reference bin between two ticks.
    if all(lo > y + 1 or hi < y for lo, _, _, hi in bands):
        return "disjoint"
    return "overlap"


def thresholds(bands: list[Band], word: int) -> tuple[int, int]:
    """First integer magnitude beyond the outside edge, excluding contact."""
    return (
        max(0, (max(v[3] for v in bands) - word) // 1 + 1),
        max(0, (word + 1 - min(v[0] for v in bands)) // 1 + 1),
    )


def alternate(s: Stream) -> Stream:
    return replace(
        s,
        events=tuple(
            replace(e, p=replace(e.p, tsf=e.p.tsf + 1000)) if e.p else e
            for e in s.events
        ),
    )


def omit(s: Stream, blocks: bool) -> tuple[dict, list[int], list[int]]:
    counts: Counter[str] = Counter({k: 0 for k in h.OUTCOMES})
    detected: Counter[int] = Counter({step: 0 for step in STEPS})
    upward = []
    downward = []
    later = total = 0
    for fold in range(h.FOLDS):
        hidden = []
        keep = []
        for index, e in enumerate(s.events):
            group = (e.q - s.start) // 300_000_000 if blocks else index
            if e.p is not None and group % h.FOLDS == fold:
                hidden.append(e.p)
            else:
                keep.append(e)
        total += len(hidden)
        if not hidden:
            continue
        if not keep:
            counts["incomplete"] += len(hidden)
            continue
        training = replace(s, events=tuple(keep))
        seq = list(h.fifo.slices(h.fifo.Job(training)))
        shift = list(h.fifo.slices(h.fifo.Job(alternate(training))))
        starts = [w.start for w in seq]
        if starts != [w.start for w in shift]:
            raise ArithmeticError("changed boundaries")
        for item in hidden:
            result = h.classify(seq, starts, item)
            counts[result[0]] += 1
            moved = replace(item, tsf=item.tsf + 1000)
            if h.classify(shift, starts, moved) != result:
                raise ArithmeticError("common displacement")
            if result[0] in ("incomplete", "contradiction"):
                continue
            bands, future = ranges(item, seq, starts)
            other, together = ranges(moved, shift, starts)
            if future != together or other != [
                tuple(t + 1000 for t in values) for values in bands
            ]:
                raise ArithmeticError("translated endpoints")
            if verdict(bands, item.tsf) != result[0]:
                raise ArithmeticError("primary comparison")
            later += int(future)
            a, b = thresholds(bands, item.tsf)
            upward.append(a)
            downward.append(b)
            for step in STEPS:
                detected[step] += int(verdict(bands, item.tsf + step) == "disjoint")
    if sum(counts.values()) != total or total != sum(e.p is not None for e in s.events):
        raise ArithmeticError("lost observation")
    return (
        dict(
            total=total,
            counts=dict(counts),
            testable=len(upward),
            with_later=later,
            common_shift_matches=total,
            disjoint={str(k): v for k, v in detected.items()},
        ),
        upward,
        downward,
    )


def study(streams: dict[str, Stream]) -> dict:
    result = {}
    for name in ("interleaved", "blocks"):
        sessions = {}
        pos = []
        neg = []
        for key, s in streams.items():
            report, a, b = omit(s, name == "blocks")
            sessions[key] = report
            pos.extend(a)
            neg.extend(b)

        def rank(data: list[int]) -> int | None:
            return sorted(data)[(95 * len(data) - 1) // 100] if data else None

        result[name] = dict(
            sessions=sessions, p95_positive_us=rank(pos), p95_negative_us=rank(neg)
        )
    return result


def history(baseline: Path, prior: Path, folders: list[Path]) -> dict:
    rows = old.streams(baseline, prior, folders)
    result = study(rows)
    frozen = old.prev.loaded(baseline, old.prev.BASELINE)
    require(
        sorted(sha(encode(station._hashes(ca.local(f)))) for f in folders)
        == sorted(x["session"] for x in frozen["sessions"])
        and ca.digest(prior, 4_000_000) == old.prior.BASELINE,
        "original drift",
    )
    if sum(v["total"] for v in result["interleaved"]["sessions"].values()) != 7902:
        raise ArithmeticError("omission roster")
    return dict(baseline=old.prev.BASELINE, previous=old.prior.BASELINE, results=result)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--simulate", action="store_true")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            all(
                (v is None) == args.simulate
                for v in (args.baseline, args.previous, args.station)
            ),
            "mode",
        )
        sources = pins()
        control = study({"steady": old.generated(False)})
        c = control["interleaved"]["sessions"]["steady"]
        if c["counts"]["contained"] <= 0 or c["disjoint"]["1000"] <= 0:
            raise ArithmeticError("inactive controls")
        result = dict(
            schema="wht/sensitivity22-v1",
            sources=sources,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            independent=False,
            controls=control,
            historical=None
            if args.simulate
            else history(args.baseline, args.previous, args.station),
        )
        require(sources == pins(), "changed source")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Sensitivity controls or accounting failed.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Sensitivity study refused (%s). Verify files, mode and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
