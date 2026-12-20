"""B14.23B. Independently cross-check exact cutoff coverage against B14.22."""

from __future__ import annotations
import argparse
from collections import Counter
import logging
from pathlib import Path
import subprocess

from clock_observer import cutoff23 as c, labels22 as ref, placement23
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.labels22 import Job, check
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import clock_archive as ca, labels22 as base, native22, study20

PLAN = "513a031b55455299af9cad00f07d8701d81b49c1cfe9593d31f810ea119c1c3c"
PLACEMENT = "a198ffb22308afcf43df4fadc3c8ff5fc1af3b5b138ce27fd691ae311db5c2b2"
Label = tuple[str, int, int]


def pins() -> dict:
    root = Path(__file__).parents[1]
    require(sha((root / "docs/EXPERIMENT-B14.23.md").read_bytes()) == PLAN, "plan")
    require(
        sha((root / "docs/PLACEMENT-B14.23B.md").read_bytes()) == PLACEMENT, "extension"
    )
    return dict(
        plan=PLAN,
        extension=PLACEMENT,
        previous=base.pins(),
        files={
            path.relative_to(root).as_posix(): sha(path.read_bytes())
            for path in (
                Path(__file__),
                Path(c.__file__),
                Path(placement23.__file__),
                Path(base.__file__),
                Path(study20.__file__),
            )
        },
    )


def notice_controls() -> dict:
    x = 1_000_000
    due = x + c.LAG
    cutoff = due - c.LEADS[-1]
    first = Event(100, Point(1, 2, 12, 2))
    cases = {}
    for key, mark in (
        ("before_cutoff", cutoff - 1),
        ("at_cutoff", cutoff),
        ("after_cutoff", cutoff + 1),
        ("at_deadline", due),
        ("after_deadline", due + 1),
    ):
        s = Stream(0, 2 * due, (first, Event(mark, None)))
        for suffix, horizon in (("", cutoff), ("_frozen", due)):
            status = next(ref._delivery(Job(s, (x,), lag=horizon - x)))[2]
            check(status == ("unsupported" if mark <= horizon else "ok"), "withdrawal")
            cases[key + suffix] = status
    return cases


def replay(exe: Path, stream: Stream, lead: int, selected: dict) -> list[Label]:
    job = Job(stream, tuple(range(stream.start, stream.end, c.STEP)), lag=c.LAG - lead)
    wire = native22.invoke(exe, job.request())
    # This also checks the native queue, IDs, endpoints and each certificate.
    audit = ref.audit(job, wire)
    check(audit["queue"]["counts"]["overload"] == 0, "overflow")
    end = stream.end - c.LAG
    ticks, crossed, gap, last = 0, 0, 0, stream.start
    labels = []
    spans = []
    for line in wire.splitlines():
        columns = line.split()
        if columns[0] == "P":
            lo, hi = int(columns[1]), min(int(columns[2]), end)
            if lo < hi:
                if columns[3] == "ok":
                    ticks += hi - lo
                    spans.append((lo - stream.start, hi - stream.start))
                    gap = max(gap, lo - last)
                    last = hi
                elif columns[3] == "contradiction":
                    crossed += hi - lo
        elif columns[0] == "E":
            labels.append(
                ("tail", 0, 0)
                if int(columns[2]) >= end
                else (columns[3], int(columns[4]), int(columns[5]))
            )
    check(
        len(labels) == len(job.targets)
        and selected
        == dict(
            events=sum(a[0] == "ok" for a in labels),
            ticks=ticks,
            longest=max(gap, stream.end - last),
            contradictions=crossed,
        ),
        "native clipping",
    )
    selected["placement"] = placement23.analyze(
        c.exact._merge(spans), stream.end - stream.start, selected
    )
    return labels


def difference(before: Label, after: Label) -> str:
    if before[0] != "ok":
        return "gain" if after[0] == "ok" else "neither"
    if after[0] != "ok":
        return "loss"
    if before == after:
        return "same"
    if after[1] > before[2] or after[2] < before[1]:
        return "disjoint"
    if after[1] >= before[1] and after[2] <= before[2]:
        return "narrower"
    if after[1] <= before[1] and after[2] >= before[2]:
        return "wider"
    return "overlap"


def transitions(before: list[Label], after: list[Label]) -> dict[str, int]:
    return dict(
        Counter(
            f"{a[0]}->{b[0]}"
            for a, b in zip(before, after, strict=True)
            if a[0] != b[0]
        )
    )


def compare(exe: Path, s: Stream) -> dict:
    result = c.profile(s, boundaries=True)
    original: list[Label] = []
    for key, selected in result["selected"].items():
        lead = int(key)
        labels = replay(exe, s, lead, selected)
        if not lead:
            original = labels
        comparison = Counter(
            difference(a, b) for a, b in zip(original, labels, strict=True)
        )
        check(
            sum(comparison.values()) == result["events"]
            and selected["events"]
            == result["selected"]["0"]["events"]
            + comparison["gain"]
            - comparison["loss"],
            "label accounting",
        )
        selected["versus_frozen"] = dict(comparison)
        selected["status_changes"] = transitions(original, labels)
        selected["states"] = dict(Counter(row[0] for row in labels))
    return result


def history(exe: Path, baseline: Path, previous: Path, station: list[Path]) -> dict:
    src = base.inputs(baseline, previous, station)
    streams = study20.streams(baseline, previous, station)
    sessions = {k: compare(exe, s) for k, s in streams.items()}
    common = [(0, c.LAG)]
    for k in study20.HOURS:
        common = c.intersect(common, sessions[k]["passing"])
    check(
        sum(item["events"] for item in sessions.values()) == 162210
        and sum(item["ticks"] for item in sessions.values()) == 81103990302
        and sum(item["selected"]["0"]["events"] for item in sessions.values())
        == 160966,
        "B14.22 population",
    )
    require(base.inputs(baseline, previous, station) == src, "archive drift")
    return dict(inputs=src, sessions=sessions, both_hours_inclusive=common)


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--simulate", action="store_true")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        target = ca.output_path(a.output)
        inputs = (a.baseline, a.previous, a.station)
        require(all((v is None) == a.simulate for v in inputs), "mode")
        src = pins()
        with native22.build() as exe:
            image = sha(exe.read_bytes())
            controls = dict(
                withdrawal=notice_controls(),
                generated=compare(exe, study20.generated(True)),
            )
            archive = None if a.simulate else history(exe, *inputs)
            require(src == pins() and sha(exe.read_bytes()) == image, "changed inputs")
        write_once(
            target,
            encode(
                dict(
                    schema="wht/cutoff23-v1",
                    sources=src,
                    image=image,
                    hz=10000000,
                    controls=controls,
                    historical=archive,
                    qualified=False,
                    publication_authorized=False,
                    utc_error_ns=None,
                )
            ),
        )
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Cutoff comparison failed (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Cutoff input refused (%s). Check compiler, files, mode and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
