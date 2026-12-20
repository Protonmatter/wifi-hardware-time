"""B14.21B. Invert the two original hour schedules for one common fixed delay."""

from __future__ import annotations
import argparse
from collections.abc import Callable
from functools import lru_cache
from itertools import groupby
import logging
from pathlib import Path
import subprocess
from clock_observer import delays21 as sweep, labels21 as model, station
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event, windows
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream, number
from verification import clock_archive as ca, study20 as old, delays21 as previous

PLAN = "273e4c325b1dcb32dfea0711258fa87c9481a46aa7127c97c189a8ade7c14a2a"
METHODS = ("intersection", "capped")


def pins() -> dict:
    root = Path(__file__).parents[1]
    result = previous.pins()
    doc = root / "docs" / "TARGET-B14.21B.md"
    for path in (doc, Path(__file__)):
        result[path.relative_to(root).as_posix()] = sha(path.read_bytes())
    require(result["docs/" + doc.name] == PLAN, "plan drift")
    return result


def common(left: list[model.Span], right: list[model.Span]) -> list[model.Span]:
    for seq in (left, right):
        prev = 0
        for a, b in seq:
            require(number(a) and number(b) and prev <= a < b, "unsorted pass set")
            prev = b
    answer = []
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i]
        u, v = right[j]
        if max(a, u) < min(b, v):
            answer.append((max(a, u), min(b, v)))
        if b <= v:
            i += 1
        if v <= b:
            j += 1
    return answer


def first(passes: Callable[[int], bool]) -> int:
    require(passes(500), "no passing radius within search range")
    lo, hi = 1, 500
    while lo < hi:
        r = (lo + hi) // 2
        if passes(r):
            hi = r
        else:
            lo = r + 1
    if not passes(lo) or (lo > 1 and passes(lo - 1)):
        raise ArithmeticError("radius boundary")
    return lo


def curves(s: Stream, radius: int) -> dict[str, dict]:
    require(number(radius) and 1 <= radius <= 500, "radius")
    cells: dict[str, list[sweep.Tile]] = {m: [] for m in METHODS}
    prior = s.start
    for _, items in groupby(windows(s.start, s.end, s.events), key=lambda w: w.epoch):
        block = list(items)
        support = max(block[0].p.hi, prior)
        prior = block[-1].stop
        for a, b, anchors in model._slices(block, s.start, model.Design()):
            if b <= support:
                continue
            spans = model.runs(anchors, support, b, 25, (radius,))
            for method in METHODS:
                require(not spans[method][0], "contradiction")
                cells[method].extend(
                    (a - s.start, b - s.start, u - s.start, v - s.start)
                    for u, v in spans[method][radius]
                )
    return {m: sweep.fixed(s.end - s.start, tiles) for m, tiles in cells.items()}


def resolve(hours: dict[str, Stream]) -> dict:
    require(len(hours) == 2, "pair of schedules")
    left, right = hours

    @lru_cache(maxsize=32)
    def evaluate(radius: int) -> dict:
        return {k: curves(s, radius) for k, s in hours.items()}

    def allowed(method: str, radius: int) -> list[model.Span]:
        pair = evaluate(radius)
        return common(pair[left][method]["passing"], pair[right][method]["passing"])

    choices: dict[str, dict[str, dict]] = {}
    checks = {0}
    radii = {500}
    for method in METHODS:
        r = first(lambda radius: bool(allowed(method, radius)))
        radii.add(r)
        choices[method] = {}
        for key, radius in (("minimum", r), ("standard", 500)):
            intervals = allowed(method, radius)
            lag = intervals[0][0]
            checks.update((lag, max(lag - 1, 0)))
            choices[method][key] = dict(
                radius=radius, lag=lag, common=intervals, schedules={}
            )
    # Recompute by clipping directly on the selected fixed issue axes.
    for name, s in hours.items():

        def fixed(delay: int) -> dict:
            return {
                z["lag_ticks"]: z["methods"]
                for z in model.score(
                    s,
                    model.Design(delay=delay),
                    tuple(sorted(checks)),
                    tuple(sorted(radii)),
                )
            }

        score = fixed(0)
        delayed = fixed(250000)
        for method, selection in choices.items():
            for case in selection.values():
                level = str(case["radius"])
                lag = case["lag"]
                picked = score[lag][method][level]
                if not picked["target"]:
                    raise ArithmeticError("selected lag failed")
                case["schedules"][name] = dict(
                    ticks=s.end - s.start,
                    selected=picked,
                    validation_25ms=delayed[lag][method][level],
                    earlier=score[lag - 1][method][level] if lag else None,
                    zero=score[0][method][level],
                )
    for selection in choices.values():
        for case in selection.values():
            if case["lag"] and all(
                v["earlier"]["target"] for v in case["schedules"].values()
            ):
                raise ArithmeticError("lag not minimal")
    return choices


def controls() -> dict:
    one = Stream(0, 20000, (Event(1, Point(0, 0, 100, 250)),))
    result = resolve({"left": one, "right": one})
    for item in result.values():
        if item["minimum"]["radius"] != 27 or item["minimum"]["lag"] != 0:
            raise ArithmeticError("generated boundary")
    return result


def history(baseline: Path, previous_report: Path, folders: list[Path]) -> dict:
    streams = old.streams(baseline, previous_report, folders)
    result = resolve({k: streams[k] for k in old.HOURS})
    saved = old.prev.loaded(baseline, old.prev.BASELINE)
    require(
        sorted(sha(encode(station._hashes(ca.local(p)))) for p in folders)
        == sorted(x["session"] for x in saved["sessions"])
        and ca.digest(previous_report, 4_000_000) == old.prior.BASELINE,
        "inputs changed",
    )
    return dict(baseline=old.prev.BASELINE, previous=old.prior.BASELINE, methods=result)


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
                (x is None) == args.simulate
                for x in (args.baseline, args.previous, args.station)
            ),
            "mode",
        )
        src = pins()
        result = dict(
            schema="wht/target21-v1",
            sources=src,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            hz=model.HZ,
            controls=controls(),
            historical=None
            if args.simulate
            else history(args.baseline, args.previous, args.station),
        )
        require(pins() == src, "source change")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError:
        logging.error("Target control disagreement.")
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Target study refused (%s). Verify evidence, mode and output path.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
