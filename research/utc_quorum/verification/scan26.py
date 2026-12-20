"""B14.26B. Compare READY and one dispatch scan on archived schedules."""

from __future__ import annotations
import argparse
from dataclasses import replace
import logging
from pathlib import Path
import subprocess

from clock_observer import hybrid25 as previous_ref, pace23, pace24, scan26 as ref
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.scan26 import LENGTH, MODES, Trial, check
from clock_observer.pace23 import GRID
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    clock_archive as ca,
    ledger26,
    native26,
    pace24 as previous,
    study20,
)

def pins() -> dict:
    paths = (
        Path(__file__),
        Path(ref.__file__),
        Path(ledger26.__file__),
        Path(pace23.__file__),
        Path(pace24.__file__),
        Path(previous.__file__),
        Path(previous_ref.__file__),
    )
    return dict(
        native=native26.pins(),
        base=previous.pins(),
        files={
            p.relative_to(native26.ROOT).as_posix(): sha(p.read_bytes()) for p in paths
        },
    )


def cases() -> dict[str, Trial]:
    start = GRID
    c = start + LENGTH
    warm = Event(7000, Point(1, 6001, 300, 1))
    narrow = Event(7000, Point(1, 2, 0, 1))

    def one(q: int, word: int = 50000, cost: int = 0, initial: Event = warm) -> Trial:
        stream = Stream(
            0, 10_000_000, (initial, Event(q, Point(start - 1, start, word, 2)))
        )
        return Trial(
            stream, first=2, count=1, radius=250, stride=int(cost > 0), extra=cost
        )

    base = study20.generated(False)
    result = {
        "just_ready": one(c - ref.DELAY - 1),
        "tie_nominal": one(c - ref.DELAY),
        "future": one(c + 1, 2**64 - 1),
        "future_changed": one(c + 1, 1),
        "unavailable": one(c - ref.DELAY - 1, cost=3_000_000),
        "hidden": one(c - ref.DELAY - 1, 2**64 - 1, 1, narrow),
        "delayed_bad": replace(
            one(c - ref.DELAY - 1, 2**64 - 1, 1000), scan_lag=2000
        ),
        "pressure": Trial(base, stall_id=41, stall_ticks=6_000_000),
        "sink_tie": Trial(base, stall_id=41, stall_ticks=200000),
        "tail": Trial(base, first=229, count=12),
    }
    for k, offset in (("before", -1), ("at", 0), ("after", 1)):
        result["budget_" + k] = replace(
            one(c - ref.DELAY - 1, cost=ref.RESERVE + offset),
            scan_lag=ref.RESERVE,
        )
        result["reset_" + k] = Trial(
            Stream(0, 10_000_000, (narrow, Event(c + offset, None))), first=2, count=1
        )
    return result


def examine(exe: Path, t: Trial) -> dict:
    request = t.request()
    return ref.audit(t, native26.invoke(exe, request), request=request)


def controls(exe: Path) -> dict:
    answers = {
        k: {m: examine(exe, replace(t, mode=i)) for i, m in enumerate(MODES)}
        for k, t in cases().items()
    }
    for m in MODES:
        check(
            answers["just_ready"][m]["credited"] == 1
            and answers["tie_nominal"][m]["credited"] == 0
            and answers["reset_at"][m]["credited"] == 0
            and answers["reset_before"][m]["credited"] == 0
            and answers["reset_after"][m]["credited"] == 1
            and answers["future"][m] == answers["future_changed"][m]
            and answers["pressure"][m]["dropped"] == list(range(46, 53))
            and answers["sink_tie"][m]["dispositions"].get("tie") == 1
            and answers["tail"][m]["dispositions"]["tail"] == 10,
            "nominal, reset, pressure or tail",
        )
    check(
        answers["budget_at"]["dispatch"]["credited"] == 1
        and answers["budget_after"]["dispatch"]["credited"] == 0
        and answers["budget_before"]["ready"]["credited"] == 0
        and answers["hidden"]["dispatch"]["raw_early"] == 1
        and answers["hidden"]["dispatch"]["credited"] == 0
        and answers["delayed_bad"]["dispatch"]["dispositions"] == {"contradiction": 1},
        "single-scan horizon or veto",
    )
    return answers


def schedule(streams: dict[str, Stream]) -> dict[str, Trial]:
    result = {}
    for scenario, group in enumerate(
        ("long", "narrow", "sustained", "intermittent", "stall")
    ):
        for source, label in enumerate(reversed(study20.HOURS)):
            s = streams[label]
            n = len(range(s.start, s.end, GRID))
            long = group in ("long", "narrow")
            is_stall = group == "stall"
            stride, cost = {"sustained": (1, 100), "intermittent": (2, 300)}.get(
                group, (0, 0)
            )
            for pair in range(1 if group == "long" else 2):
                first_mode = (scenario + source + pair) % 2
                for arm in (first_mode, 1 - first_mode):
                    t = Trial(
                        s,
                        arm,
                        first=1 + (3 * n // 4 if long else n // 2),
                        count=1200 if group == "long" else 120,
                        radius={"narrow": 250, "intermittent": 400}.get(group, 500),
                        stride=stride,
                        extra=cost * 10000,
                        real=True,
                        stall_id=41 if is_stall else 0,
                        stall_ticks=6000000 if is_stall else 0,
                    )
                    result[f"{group}-{label}-pair{pair + 1}-{MODES[arm]}"] = t
    require(
        len(result) == 36 and sum(t.count for t in result.values()) == 8640,
        "schedule",
    )
    return result


def compare(work: dict[str, Trial], runs: dict) -> dict:
    result = {}
    for key, t in work.items():
        if t.mode != ref.DISPATCH:
            continue
        name = key.removesuffix("-dispatch")
        ids = set(range(t.first, t.first + t.count))
        selected = []
        for i, m in enumerate(MODES):
            k = name + "-" + m
            check(work[k] == replace(t, mode=i), "unmatched arms")
            row = runs[k]
            group = set(row["credited_ids"])
            check(group <= ids and len(group) == row["credited"], "credit mismatch")
            selected.append(group)
        ready, dispatch = selected
        result[name] = dict(
            first=t.first,
            offered=t.count,
            radius=t.radius,
            ready=len(ready),
            dispatch=len(dispatch),
            both=len(ready & dispatch),
            dispatch_only=sorted(dispatch - ready),
            ready_only=sorted(ready - dispatch),
            neither=len(ids - (ready | dispatch)),
            same_receipts=runs[name + "-dispatch"]["same_receipts"],
        )
    check(len(result) * 2 == len(runs) == len(work), "incomplete comparison")
    return result


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = cli.add_mutually_exclusive_group(required=True)
    modes.add_argument("--simulate", action="store_true")
    modes.add_argument("--measure", type=Path)
    modes.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", nargs=5, type=Path)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        args = (a.baseline, a.previous, a.station)
        require(
            (a.digest is None) == (a.replay is None)
            and all((v is None) == a.simulate for v in args),
            "mode",
        )
        folder = a.measure or a.replay
        if folder is not None:
            ledger26.locations(target, folder, a.digest, tuple(a.station))
        source = pins()
        data = None if a.simulate else previous.prior.inputs(*args)
        streams = {} if a.simulate else study20.streams(*args)
        with native26.build() as exe:
            image = sha(exe.read_bytes())
            examples = controls(exe)
            binding = dict(
                image=image, sources=source, inputs=data, controls=sha(encode(examples))
            )

            def verify() -> None:
                require(
                    source == pins()
                    and image == sha(exe.read_bytes())
                    and (a.simulate or previous.prior.inputs(*args) == data),
                    "changed inputs",
                )

            timing = None
            if folder is not None:
                work = schedule(streams)
                timing = ledger26.collect(
                    exe,
                    folder,
                    a.digest,
                    binding,
                    {k: t.request() for k, t in work.items()},
                    lambda k, v, req: ref.audit(work[k], v, request=req),
                    verify,
                )
                timing["pairs"] = compare(work, timing["runs"])
            verify()
        write_once(
            target,
            encode(
                dict(
                    schema="wht/scan26-v1",
                    controls=examples,
                    binding=binding,
                    timing=timing,
                    qualified=False,
                    utc_error_ns=None,
                    publication_authorized=False,
                )
            ),
        )
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Single-scan comparison failed (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Comparison refused (%s). Verify mode, compiler and evidence.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
