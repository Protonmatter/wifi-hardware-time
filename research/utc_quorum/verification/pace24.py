"""B14.24B. Record and independently replay matched WAIT/READY trials."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import replace
import logging
from pathlib import Path
import subprocess

from clock_observer import pace23 as old, pace24 as ref
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.pace23 import GRID
from clock_observer.pace24 import (
    DELAY,
    HZ,
    LENGTH,
    MARGIN,
    POLICIES,
    READY,
    TTL,
    WAIT,
    Trial,
    check,
)
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import (
    clock_archive as ca,
    labels22 as prior,
    pace23,
    pace_native23,
    pace_native24 as native,
    study18,
    study20,
)


def pins() -> dict:
    paths = (
        Path(__file__),
        Path(ref.__file__),
        Path(old.__file__),
        Path(study20.__file__),
    )
    return dict(
        native=native.pins(),
        previous=pace23.pins(),
        files={
            p.relative_to(native.SOURCE.parents[1]).as_posix(): sha(p.read_bytes())
            for p in paths
        },
    )


def examples() -> dict[str, Trial]:
    base = study20.generated(False)
    cases = {
        "pressure": Trial(base, stall_id=41, stall_ticks=6_000_000),
        "tie": Trial(base, stall_id=41, stall_ticks=MARGIN),
        "tail": Trial(base, first=229, count=12),
        "warm": Trial(study20.generated(True), first=121),
    }
    c = GRID + LENGTH
    initial = Event(2, Point(1, 1, 0, 1))

    def one(*events: Event, extra: int = 0) -> Trial:
        return Trial(
            Stream(0, 20 * GRID, (initial, *events)),
            first=2,
            count=1,
            extra_id=2 if extra else 0,
            extra_ticks=extra,
        )

    for delta, key in ((-1, "before"), (0, "equal"), (1, "after")):
        cases[f"reset-{key}"] = one(Event(c + delta, None))
        q = c - DELAY - 10
        cases[f"conflict-{key}"] = one(
            Event(q, Point(q - 1, q - 1, 2**64 - 1, 2)), extra=10 + delta
        )
    cases["future"] = one(Event(c + 1, Point(c, c, 2**64 - 1, 2)))
    cases["hole"] = one(
        Event(4_000_000, Point(3_999_999, 3_999_999, 400_000, 2)),
        Event(4_500_000, Point(4_499_999, 4_499_999, 450_000, 3)),
        extra=3_000_000,
    )
    cases["stale"] = Trial(
        Stream(0, 50_000_000, (initial, Event(TTL + 3, Point(3, 3, 11, 2)))),
        first=52,
        count=1,
    )
    cases["backlog"] = Trial(base, extra_id=2, extra_ticks=3_000_000)
    return cases


def controls(exe: Path) -> dict:
    cases = {}
    with pace_native23.build() as previous:
        for name, t in examples().items():
            paired = {}
            for policy, label in enumerate(POLICIES):
                arm = replace(t, policy=policy)
                report = ref.audit(arm, native.invoke(exe, arm.request()))
                paired[label] = report
                if policy == WAIT and not t.extra_id:
                    legacy = old.Trial(
                        t.stream, MARGIN, t.first, t.count, t.stall_id, t.stall_ticks
                    )
                    before = old.audit(
                        legacy, pace_native23.invoke(previous, legacy.request())
                    )
                    check(
                        all(report[k] == v for k, v in before.items() if k != "ticks")
                        and before["ticks"].items() <= report["ticks"].items(),
                        "WAIT parity",
                    )
            cases[name] = paired
    for label in POLICIES:
        check(
            cases["pressure"][label]["dropped"] == list(range(46, 53))
            and cases["pressure"][label]["recovery_id"] == 53
            and cases["tie"][label]["tied_ok"] == [41]
            and cases["tie"][label]["credited"] == 118
            and cases["tail"][label]["labels"]["tail"] == 10
            and cases["warm"][label]["warm"] > 0,
            "service controls",
        )
        check(
            all(cases[k][label]["credited"] == 1 for k in ("reset-after", "future"))
            and all(
                cases[k][label]["labels"] == {"unsupported": 1}
                for k in ("reset-before", "reset-equal", "stale")
            ),
            "reset causality",
        )
    check(
        cases["conflict-before"]["ready"]["labels"] == {"contradiction": 1}
        and all(
            cases[k]["ready"]["raw_early"] == 1
            and cases[k]["ready"]["credited"] == 0
            and cases[k]["ready"]["same_wire"]["hidden_contradictions"] == [2]
            for k in ("conflict-equal", "conflict-after")
        ),
        "hidden conflict",
    )
    check(
        cases["hole"]["ready"]["credited"] == 1
        and cases["hole"]["wait"]["late_ok"] == [2]
        and cases["backlog"]["wait"]["ticks"]["frontier_lateness"]["maximum"] > 0
        and cases["backlog"]["ready"]["ticks"]["frontier_lateness"]["maximum"] == 0,
        "hole or backlog",
    )
    return cases


def schedule(streams: dict[str, Stream]) -> dict[str, Trial]:
    hours = tuple(reversed(study20.HOURS))
    work: dict[str, Trial] = {}

    def pair(key: str, trial: Trial) -> None:
        for policy in (WAIT, READY) if len(work) % 4 == 0 else (READY, WAIT):
            work[f"{key}-{POLICIES[policy]}"] = replace(trial, policy=policy)

    for stage in ("startup", "long1", "long2", "clean", "stall", "extra"):
        for name in hours[::-1] if stage == "long2" else hours:
            s = streams[name]
            n = len(range(s.start, s.end, GRID))
            long = stage.startswith("long")
            first = 1 + (3 * n // 4 if long else 0 if stage == "startup" else n // 2)
            extra = 0
            if stage == "extra":
                start = s.start + GRID * (first - 1)
                extra = next(
                    (
                        i
                        for i, e in enumerate(s.events, 1)
                        if e.p is not None and start <= e.q < e.p.lo + TTL
                    ),
                    0,
                )
                require(extra != 0, "missing injection target")
            pair(
                f"{stage}-{name}",
                Trial(
                    s,
                    first=first,
                    count=600 if long else 120,
                    real=True,
                    stall_id=41 if stage == "stall" else 0,
                    stall_ticks=6_000_000 if stage == "stall" else 0,
                    extra_id=extra,
                    extra_ticks=3_000_000 if extra else 0,
                ),
            )
    reset = 0
    for name, s in streams.items():
        for e in s.events:
            if e.p is None:
                reset += 1
                crossing = 1 + (e.q - s.start - LENGTH + GRID - 1) // GRID
                first = max(
                    1, min(crossing - 30, len(range(s.start, s.end, GRID)) - 59)
                )
                pair(f"reset{reset}-{name}", Trial(s, first=first, count=60, real=True))
    require(
        reset == 4
        and len(work) == 32
        and sum(t.count for t in work.values()) == 7200
        and all(t.policy == (i % 4 in (1, 2)) for i, t in enumerate(work.values())),
        "trial reservation",
    )
    return work


def compare(work: dict[str, Trial], runs: dict) -> dict:
    pairs = {}
    for key, t in work.items():
        if t.policy == READY:
            continue
        prefix = key.removesuffix("-wait")
        alt = f"{prefix}-ready"
        check(
            key == prefix + "-wait" and work.get(alt) == replace(t, policy=READY),
            "unmatched policies",
        )
        a, b = runs[key], runs[alt]
        widths = list(
            zip(a["width_millionths_us"], b["width_millionths_us"], strict=True)
        )
        check(len(widths) == t.count, "paired widths")
        wider = []
        lost_label = []
        for i, (u, v) in enumerate(widths, t.first):
            if u is None:
                check(v is None, "concealed nominal refusal")
            elif v is None:
                lost_label.append(i)
            else:
                check(v >= u, "paired interval narrowing")
                if v > u:
                    wider.append(i)
        left, right = set(a["credited_ids"]), set(b["credited_ids"])
        ids = set(range(t.first, t.first + t.count))
        check(
            left | right <= ids
            and len(left) == a["credited"]
            and len(right) == b["credited"],
            "original IDs",
        )
        pairs[prefix] = dict(
            first=t.first,
            count=t.count,
            wait=len(left),
            ready=len(right),
            both=len(left & right),
            neither=sorted(ids - left - right),
            gained=sorted(right - left),
            lost=sorted(left - right),
            widened=wider,
            labels_lost=lost_label,
            delta=len(right) - len(left),
        )
    check(len(pairs) * 2 == len(work), "unpaired trial")
    return pairs


# A reporting-only correction followed the one reserved block. Match the
# recording code *only* for those exact ledger and reservation bytes. Keep
# the current auditor identity in the report. The native image is unchanged.
FIRST = "c9983dab22499ac52b39acd0142fef5d2f517d367e0d537b91265736d1582c81"
RESERVED = "02077b5b8778dd58cb9dc12d6091c2363c4182df633073c4755b08c4a5fbe74e"


def recorded(binding: dict, digest: str | None) -> dict:
    if digest != FIRST:
        return binding
    sources = binding["sources"]
    files = dict(sources["files"])
    files["clock_observer/pace24.py"] = (
        "9098c7a34c9ba84c40ef66247ce4dea8de455a70f192f95f00f7739c6ce88a94"
    )
    files["verification/pace24.py"] = (
        "a44277cd3597d7b2956d4cf6e8e673bda09ab994aa44ea025c327f30aa9aaa60"
    )
    return dict(binding, sources=dict(sources, files=files))


def ledger(
    exe: Path,
    folder: Path,
    digest: str | None,
    binding: dict,
    work: dict[str, Trial],
    recheck: Callable[[], None],
) -> dict:
    requests = {key: t.request() for key, t in work.items()}
    identity: dict = dict(
        schema="wht/pace24-ledger-v1",
        binding=recorded(binding, digest),
        order=list(work),
        requests={key: sha(body.encode("ascii")) for key, body in requests.items()},
    )
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    if digest is None:
        recheck()
        ca.output_path(folder).mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        transcripts = {}
        for key, trial in work.items():
            body = native.invoke(exe, requests[key])
            raw = body.encode("ascii")
            write_once(folder / f"{key}.txt", raw)
            transcripts[key] = sha(raw)
            ref.audit(trial, body)
        recheck()
        raw = encode(dict(**identity, transcripts=transcripts))
        write_once(manifest, raw)
        digest = sha(raw)
    doc = study18.loaded(manifest, digest)
    saved = doc.get("transcripts", {})
    require(
        type(saved) is dict
        and saved.keys() == work.keys()
        and encode(doc) == encode(dict(**identity, transcripts=saved))
        and ca.digest(reservation, 2_000_000) == sha(encode(identity))
        and (digest != FIRST or sha(encode(identity)) == RESERVED)
        and {p.name for p in folder.iterdir()}
        == {reservation.name, manifest.name} | {f"{k}.txt" for k in work},
        "ledger binding or roster",
    )
    runs = {}
    for key, trial in work.items():
        path = folder / f"{key}.txt"
        require(ca.digest(path, 2_000_000) == saved[key], "transcript identity")
        raw = path.read_bytes()
        require(sha(raw) == saved[key], "transcript drift")
        runs[key] = ref.audit(trial, raw.decode("ascii"))
    require(ca.digest(manifest, 4_000_000) == digest, "manifest drift")
    return dict(
        manifest=digest,
        order=list(work),
        runs=runs,
        pairs=compare(work, runs),
        recording_files=identity["binding"].get("sources", {}).get("files", {}),
        injection_rechecked=digest == FIRST,
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--measure", type=Path)
    mode.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--station", type=Path, nargs=5)
    cli.add_argument("--output", type=Path, required=True)
    a = cli.parse_args()
    try:
        out = ca.output_path(a.output)
        archive = (a.baseline, a.previous, a.station)
        require(
            (a.replay is None) == (a.digest is None)
            and all((v is None) == a.simulate for v in archive),
            "mode",
        )
        folder = a.measure or a.replay
        if not a.simulate:
            roots = [ca.local(p).resolve() for p in a.station]
            require(
                not any(out.resolve().is_relative_to(p) for p in roots),
                "station output",
            )
        if a.measure is not None:
            require(
                ca.output_path(folder).resolve() != out.resolve()
                and not any(folder.resolve().is_relative_to(p) for p in roots),
                "output collision",
            )
        if a.replay is not None:
            require(
                ca.digest(folder / "manifest.json", 4_000_000) == a.digest
                and not out.resolve().is_relative_to(folder.resolve()),
                "replay identity",
            )
        src = pins()
        evidence = None if a.simulate else prior.inputs(*archive)
        work = {} if a.simulate else schedule(study20.streams(*archive))
        with native.build() as exe:
            image = sha(exe.read_bytes())
            generated = controls(exe)
            binding = dict(
                image=image,
                sources=src,
                inputs=evidence,
                controls=sha(encode(generated)),
            )

            def recheck() -> None:
                require(
                    pins() == src
                    and sha(exe.read_bytes()) == image
                    and (a.simulate or prior.inputs(*archive) == evidence),
                    "inputs changed",
                )

            timing = (
                None
                if folder is None
                else ledger(exe, folder, a.digest, binding, work, recheck)
            )
            recheck()
        report = dict(
            schema="wht/pace24-v1",
            binding=binding,
            controls=generated,
            timing=timing,
            qualified=False,
            publication_authorized=False,
            utc_error_ns=None,
            hz=HZ,
        )
        write_once(out, encode(report))
        return 0 if a.simulate else 3
    except ArithmeticError as exc:
        logging.error("Paced verification failed (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Paced study refused (%s). Check mode, evidence, compiler and output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
