"""B14.19A exploratory comparison of two process-local board locking policies."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from clock_observer import board19 as audit
from clock_observer.capture import sha, encode, write_once
from clock_observer.consumer_report import ERRORS
from clock_observer.joint_replay import windows
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import clock_archive as ca, native19 as native, study18 as prev
from verification import study19 as base

PROTOCOL = "4f9c768e59a439b447224f9219fad1d4a002d4afa63c962c7dd395a299ae926d"
MUTEX = "6ce0af2b2b69d221e63061a999af348033c37d218e713f51766b85db442fa6a9"
ORDERS = (("mutex", "shared"), ("shared", "mutex"))
MODES = ("active", "competing")
HOURS = (3585, 3589)

# These two additions execute in the generated self-test only. The original
# exclusive-holder probe remains in place under the exclusive writer lock.
SECOND_READER = """void check_reader(Board& board, U event, std::promise<bool>& result) {
    const auto r = board.lookup(board.identity(), event);
    result.set_value(r.status == ok && board.validate(r, event) == ok);
}

"""
SHARED_CONTROL = """    std::shared_lock<std::shared_mutex> reading(x.lock);
    std::promise<bool> shared_ok;
    auto shared_done = shared_ok.get_future();
    std::thread second(check_reader, std::ref(x), old.event, std::ref(shared_ok));
    const auto concurrent = shared_done.wait_for(5s);
    reading.unlock();
    second.join();
    check(concurrent == std::future_status::ready && shared_done.get());

"""


def variant() -> bytes:
    raw = native.SOURCE.read_bytes()
    require(sha(raw) == base.SOURCE, "original board changed")
    before, head, remainder = raw.decode("ascii").partition("class Board {")
    board, marker, tail = remainder.partition("struct Attempt {")
    require(
        bool(head and marker)
        and board.count("std::mutex") == 5
        and board.count("std::unique_lock") == 2
        and board.count("std::lock_guard") == 2,
        "unexpected board declarations",
    )
    board = board.replace("std::mutex", "std::shared_mutex").replace(
        "std::unique_lock", "std::shared_lock"
    )
    source = "#include <shared_mutex>\n" + before + head + board + marker + tail
    for old, new in (
        ("void check_busy(", SECOND_READER + "void check_busy("),
        (
            "    std::unique_lock<std::mutex> held(x.lock);",
            SHARED_CONTROL + "    std::unique_lock<std::shared_mutex> held(x.lock);",
        ),
    ):
        require(source.count(old) == 1, "control unavailable")
        source = source.replace(old, new)
    return source.encode("ascii")


def pins() -> dict:
    sources = base.pins()
    doc = Path(__file__).parents[1] / "docs" / "READERS-B14.19A.md"
    for p in (doc, Path(__file__), Path(base.__file__)):
        sources[p.name] = sha(p.read_bytes())
    sources["handoff19-shared.cpp"] = sha(variant())
    require(sources[doc.name] == PROTOCOL, "reader protocol drift")
    return sources


@contextmanager
def shared_build() -> Iterator[Path]:
    """Use native19's release options and filenames without mutating its module."""
    win = os.name == "nt"
    cc = native.compiler() if win else shutil.which("c++")
    if not cc:
        raise OSError("C++17 compiler required")
    kernel = native.application18.SOURCE.read_bytes()
    require(sha(kernel) == native.KERNEL, "clock source drift")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        image = work / ("handoff19.exe" if win else "handoff19")
        write_once(work / native.application18.SOURCE.name, kernel)
        write_once(work / native.SOURCE.name, variant())
        args = (
            [
                "/nologo",
                "/std:c++17",
                "/O2",
                "/EHsc",
                "/W4",
                "/WX",
                "/Brepro",
                native.SOURCE.name,
                "/link",
                "/INCREMENTAL:NO",
                "/Brepro",
                "/OUT:" + image.name,
            ]
            if win
            else [
                "-std=c++17",
                "-O2",
                "-pthread",
                "-Wall",
                "-Wextra",
                "-Werror",
                native.SOURCE.name,
                "-o",
                image.name,
            ]
        )
        job = subprocess.run(
            [str(cc), *args],
            cwd=work,
            env=env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=120,
        )
        if job.returncode:
            raise OSError(
                "shared build failed: "
                + (job.stdout + job.stderr).decode(errors="replace")[-620:]
            )
        try:
            yield image
        finally:
            native.retire_fixture(image)


def layout(streams: list[Stream]) -> list[tuple[str, Stream, int, str]]:
    sizes = [len(s.events) for s in streams]
    require(len(sizes) == 2 and sizes[0] < sizes[1], "two ordered schedules required")
    return [
        (f"b{block}-{phase}-{len(s.events)}-{kind}", s, mode, kind)
        for block, order in enumerate(ORDERS, 1)
        for s in streams
        for mode, phase in enumerate(MODES)
        for kind in order
    ]


def fingerprints(images: dict[str, Path]) -> dict[str, str]:
    return {k: sha(p.read_bytes()) for k, p in images.items()}


def ledger(
    images: dict[str, Path],
    streams: list[Stream],
    folder: Path,
    digest: str | None,
    sources: dict,
) -> tuple[dict[str, dict], str]:
    jobs = layout(streams)
    identity = dict(
        schema="wht/readers19-ledger-v1",
        sources=sources,
        images=fingerprints(images),
        baseline=prev.BASELINE,
        previous=base.BASELINE,
        order=[name for name, *_ in jobs],
        requests={
            name: sha(audit.request(s, mode).encode("ascii"))
            for name, s, mode, _ in jobs
        },
    )
    manifest = folder / "manifest.json"
    measure = digest is None
    if measure:
        ca.output_path(folder).mkdir(exist_ok=False)
        ca.local(folder)
        write_once(folder / "reservation.json", encode(identity))
        hashes = {}
        for name, s, mode, kind in jobs:
            raw = native.invoke(images[kind], audit.request(s, mode)).encode("ascii")
            write_once(folder / (name + ".txt"), raw)
            hashes[name] = sha(raw)
        require(
            pins() == sources and fingerprints(images) == identity["images"], "drift"
        )
    else:
        ca.local(folder)
        assert digest is not None
        doc = prev.loaded(manifest, digest)
        require(
            doc.keys() == identity.keys() | {"transcripts"}
            and all(doc[k] == v for k, v in identity.items()),
            "study identity mismatch",
        )
        hashes = doc["transcripts"]
    require(
        ca.digest(folder / "reservation.json", 2000000) == sha(encode(identity))
        and type(hashes) is dict
        and set(hashes) == set(identity["order"]),
        "incorrect reservation or roster",
    )
    results = {}
    for name, s, mode, kind in jobs:
        path = folder / (name + ".txt")
        require(ca.digest(path, 80000000) == hashes[name], "transcript digest")
        body = path.read_bytes()
        require(sha(body) == hashes[name], "changed transcript")
        results[name] = audit.evaluate(s, [body.decode("ascii")])
    if measure:
        payload = encode(dict(**identity, transcripts=hashes))
        write_once(manifest, payload)
        digest = sha(payload)
    assert digest is not None
    require(ca.digest(manifest, 4000000) == digest, "manifest changed")
    return results, digest


def passes(pair: dict) -> bool:
    original = pair["mutex"]["runs"][0]
    shared = pair["shared"]["runs"][0]
    return bool(
        shared["coverage"]["confirmed"]["500"]["pass_guard"]
        and shared["status"].get("busy", 0) < original["status"].get("busy", 0)
    )


def report(
    images: dict[str, Path],
    baseline: Path,
    previous: Path,
    folders: list[Path],
    data: Path,
    digest: str | None,
    src: dict,
) -> dict:
    original = prev.loaded(baseline, prev.BASELINE)
    earlier = prev.loaded(previous, base.BASELINE)
    require(earlier["sources"] == prev.pins(), "previous study changed")
    streams = prev.read_all(original, folders)
    hours = {}
    for s, item in zip(streams, earlier["historical"]["sessions"], strict=True):
        n = len(s.events)
        require(
            n == item["attempts"]
            and s.end - s.start == item["total"]
            and len(windows(s.start, s.end, s.events)) == item["accepted"],
            "incorrect source roster",
        )
        if n in HOURS:
            require(n not in hours, "repeated hour")
            hours[n] = (s, item)
    require(set(hours) == set(HOURS), "missing hour")
    results, pin = ledger(images, [hours[n][0] for n in HOURS], data, digest, src)
    blocks: list[dict] = []
    for block, order in enumerate(ORDERS, 1):
        sessions = []
        for n in HOURS:
            metadata = hours[n][1]
            cases = {
                phase: {kind: results[f"b{block}-{phase}-{n}-{kind}"] for kind in order}
                for phase in MODES
            }
            sessions.append(
                dict(
                    condition=metadata["condition"],
                    attempts=n,
                    accepted=metadata["accepted"],
                    passed=passes(cases["competing"]),
                    **cases,
                )
            )
        blocks.append(dict(block=block, order=list(order), sessions=sessions))
    return dict(
        baseline=prev.BASELINE,
        previous=base.BASELINE,
        manifest=pin,
        blocks=blocks,
        passed=all(s["passed"] for b in blocks for s in b["sessions"]),
    )


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--simulate", action="store_true")
    group.add_argument("--measure", type=Path)
    group.add_argument("--replay", type=Path)
    cli.add_argument("--digest")
    cli.add_argument("--station", nargs=5, type=Path)
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    try:
        target = ca.output_path(args.output)
        require(
            (args.replay is None) == (args.digest is None)
            and all(
                (x is None) == args.simulate
                for x in (args.baseline, args.previous, args.station)
            ),
            "invalid mode",
        )
        if args.measure is not None:
            require(
                ca.output_path(args.measure).resolve() != target.resolve(), "collision"
            )
        if args.replay is not None:
            require(
                ca.digest(args.replay / "manifest.json", 4000000) == args.digest,
                "manifest digest",
            )
        src = pins()
        with native.build() as mutex, shared_build() as shared:
            images = {"mutex": mutex, "shared": shared}
            hashes = fingerprints(images)
            require(hashes["mutex"] != hashes["shared"], "duplicate image")
            if not args.simulate:
                require(hashes["mutex"] == MUTEX, "original binary mismatch")
            result = dict(
                schema="wht/readers19-v1",
                sources=src,
                images=hashes,
                controls={k: base.controls(v) for k, v in images.items()},
                historical=None,
                qualified=False,
                publication_authorized=False,
                utc_error_ns=None,
            )
            if not args.simulate:
                result["historical"] = report(
                    images,
                    args.baseline,
                    args.previous,
                    args.station,
                    args.measure or args.replay,
                    args.digest,
                    src,
                )
            require(fingerprints(images) == hashes and pins() == src, "code changed")
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Reader comparison disagreed with reference (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Reader comparison refused (%s). Preserve evidence and check inputs.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
