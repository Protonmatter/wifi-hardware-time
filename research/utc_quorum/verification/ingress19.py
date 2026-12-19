"""Offline B14.19A ingress experiment, derived from the pinned shared board."""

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
from verification import clock_archive as ca, native19 as native, readers19 as readers
from verification import study18 as prev, study19 as base

PLAN = "da6133acc4f49f76f40725cc39ffa74735e56d889b05bb03e2445d4494564ca2"
SHARED = "4930ca4176994cb64d5c9e5da7c7d5f6660c7881bb93f74af1d0c2d4c4cadf13"

# Invalidate never takes the frame lock. A writer already waiting for frame
# access cannot block ingress. Once inside commit, serialize the final check
# through the visibility stamp so a newer CAS cannot be lost to a stale store.
INGRESS = """    void invalidate(U id) {
        std::lock_guard<std::mutex> order(writers);
        check(id && id <= max_tick);
        U prior = id - 1;
        check(latest.compare_exchange_strong(prior, id));
    }

    template<class Stamp>
    bool install(const Frame& f, Stamp stamp) {
        std::lock_guard<std::shared_mutex> guard(lock);
        std::lock_guard<std::mutex> order(writers);
        if (f.id != latest || f.id <= current.id) return false;
        current = f;
        current.visible = stamp();
        return true;
    }

"""

# A failed exclusive try while another thread owns the shared lock makes the
# test independent of sleep durations. The old-order positive control checks
# the decision for an already validated ticket, which never takes that lock.
RACE = """
void blocked_writer(Board& board, std::shared_mutex& frame, Frame next,
                    std::promise<bool>& blocked, bool& installed) {
    if (fenced) board.invalidate(next.id);
    std::unique_lock<std::shared_mutex> probe(frame, std::try_to_lock);
    blocked.set_value(!probe);
    if (probe) return;
    if (!fenced) board.invalidate(next.id);
    installed = board.install(next, []{ return U{10402}; });
}

void hold_reader(std::shared_mutex& frame, std::promise<void>& acquired,
                 std::future<void>& release, bool& timely) {
    std::shared_lock<std::shared_mutex> held(frame);
    acquired.set_value();
    timely = release.wait_for(5s) == std::future_status::ready;
}

void ingress_control(Board& board, std::shared_mutex& frame, Frame f, bool supersede) {
    board.invalidate(1);
    check(board.install(f, []{ return U{10401}; }));
    const auto token = board.identity();
    const auto old = board.lookup(token, 10401);
    const auto accepted = board.validate(old, 10401);
    check(accepted == ok);
    std::promise<void> acquired, resume;
    auto owner = acquired.get_future();
    auto release = resume.get_future();
    bool timely = false, installed = false;
    std::thread holder(hold_reader, std::ref(frame), std::ref(acquired),
                       std::ref(release), std::ref(timely));
    if (owner.wait_for(5s) != std::future_status::ready) {
        resume.set_value();
        holder.join();
        check(false);
    }
    f.id = 2;
    std::promise<bool> blocked;
    auto barrier = blocked.get_future();
    std::thread writer(blocked_writer, std::ref(board), std::ref(frame), f,
                       std::ref(blocked), std::ref(installed));
    const bool reached = barrier.wait_for(5s) == std::future_status::ready && barrier.get();
    const auto final = board.finish(old, accepted, 10401, 10402);
    const auto again = board.validate(old, 10402);
    const auto lookup = board.lookup(token, 10402).status;
    if (supersede) board.invalidate(3);
    resume.set_value();
    holder.join();
    writer.join();
    check(reached && timely && installed == !supersede);
    if (fenced) {
        check(final == replaced && again == replaced);
        check(lookup == unpublished || lookup == busy);
    } else check(final == ok);
    if (supersede) {
        check(board.lookup(token, 10402).status == unpublished);
        f.id = 3;
        check(board.install(f, []{ return U{10402}; }));
    }
    const auto fresh = board.lookup(token, 10402);
    check(fresh.id == f.id && board.validate(fresh, 10402) == ok);
    check(board.finish(old, accepted, 10401, 10402) == replaced);
    if (fenced) {
        for (U bad : std::array<U, 5>{0, 1, f.id, f.id + 2, UINT64_MAX}) {
            bool denied = false;
            try { board.invalidate(bad); }
            catch (const Invalid&) { denied = true; }
            check(denied && board.validate(fresh, 10402) == ok);
        }
    }
}

"""
CALLS = """    Board blocked_board(end);
    ingress_control(blocked_board, blocked_board.lock, f, false);
    if (fenced) {
        Board overtaken(end);
        ingress_control(overtaken, overtaken.lock, f, true);
    }
"""


def variant(fenced: bool) -> bytes:
    raw = readers.variant()
    require(sha(raw) == SHARED, "shared source drift")
    source = raw.decode("ascii")
    if fenced:
        start = source.index("    void invalidate(U id)")
        end = source.index("    Reply lookup(", start)
        source = source[:start] + INGRESS + source[end:]
        for old, new in (
            ("bool pending = false;", "std::mutex writers;"),
            ("pending || !current.id", "current.id != latest || !current.id"),
            (
                "        return r;\n    }\n\n    Status validate",
                "        if (latest != r.id) return {unpublished};\n        return r;\n    }\n\n    Status validate",
            ),
            (
                "if (r.status != ok) return r.status;",
                "if (r.status != ok) return r.status;\n        if (r.id != latest) return replaced;",
            ),
            ("pending || current.status", "r.id != latest || current.status"),
            (
                "return piece.band.at(now - piece.start).crossing(500, true, 1) ? ok : wide;",
                "if (!piece.band.at(now - piece.start).crossing(500, true, 1)) return wide;\n"
                "        return latest == r.id ? ok : replaced;",
            ),
        ):
            require(source.count(old) == 1, "unexpected board identity checks")
            source = source.replace(old, new)
    constant = "constexpr bool fenced = " + ("true" if fenced else "false") + ";\n"
    source = source.replace("void controls() {", constant + RACE + "void controls() {")
    source = source.replace(
        "    Board x(end), y(end);", CALLS + "    Board x(end), y(end);"
    )
    return source.encode("ascii")


def pins() -> dict:
    data = readers.pins()
    doc = Path(__file__).parents[1] / "docs" / "INGRESS-B14.19A.md"
    for p in (doc, Path(__file__)):
        data[p.name] = sha(p.read_bytes())
    require(data[doc.name] == PLAN, "protocol changed")
    data["prior-order.cpp"] = sha(variant(False))
    data["ingress.cpp"] = sha(variant(True))
    return data


@contextmanager
def build(fenced: bool) -> Iterator[Path]:
    win = os.name == "nt"
    cc = native.compiler() if win else shutil.which("c++")
    if not cc:
        raise OSError("C++17 compiler required")
    kernel = native.application18.SOURCE.read_bytes()
    require(sha(kernel) == native.KERNEL, "clock drift")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("CL", "_CL_", "LINK", "_LINK_")
    }
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        image = work / ("handoff19.exe" if win else "handoff19")
        write_once(work / native.application18.SOURCE.name, kernel)
        write_once(work / native.SOURCE.name, variant(fenced))
        options = (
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
        proc = subprocess.run(
            [str(cc), *options],
            cwd=work,
            env=env,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=120,
        )
        if proc.returncode:
            raise OSError(
                "ingress build failed: "
                + (proc.stdout + proc.stderr).decode(errors="replace")[-800:]
            )
        try:
            yield image
        finally:
            native.retire_fixture(image)


def ledger(
    images: dict[str, Path],
    streams: list[Stream],
    folder: Path,
    digest: str | None,
    src: dict,
) -> tuple[dict[str, dict], str]:
    jobs = [
        (f"{len(s.events)}-{phase}", s, mode)
        for s in streams
        for mode, phase in enumerate(readers.MODES)
    ]
    require(len(jobs) == 4 and len(streams[0].events) < len(streams[1].events), "order")
    identity = dict(
        schema="wht/ingress19-ledger-v1",
        sources=src,
        images=readers.fingerprints(images),
        baseline=prev.BASELINE,
        previous=base.BASELINE,
        order=[k for k, _, _ in jobs],
        requests={
            k: sha(audit.request(s, mode).encode("ascii")) for k, s, mode in jobs
        },
    )
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    if digest is None:
        ca.output_path(folder).mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        hashes = {}
        for key, stream, mode in jobs:
            raw = native.invoke(images["ingress"], audit.request(stream, mode))
            write_once(folder / (key + ".txt"), raw.encode("ascii"))
            hashes[key] = sha(raw.encode("ascii"))
    else:
        ca.local(folder)
        doc = prev.loaded(manifest, digest)
        require(
            doc.keys() == identity.keys() | {"transcripts"}
            and all(doc[k] == v for k, v in identity.items()),
            "study changed",
        )
        hashes = doc["transcripts"]
    require(
        ca.digest(reservation, 2000000) == sha(encode(identity))
        and type(hashes) is dict
        and set(hashes) == set(identity["order"]),
        "reservation or roster",
    )
    cases = {}
    for key, stream, _ in jobs:
        path = folder / (key + ".txt")
        require(ca.digest(path, 80000000) == hashes[key], "transcript digest")
        data = path.read_bytes()
        require(sha(data) == hashes[key], "changed transcript")
        cases[key] = audit.evaluate(stream, [data.decode("ascii")])
    require(
        pins() == src and readers.fingerprints(images) == identity["images"], "drift"
    )
    if digest is None:
        payload = encode(dict(**identity, transcripts=hashes))
        write_once(manifest, payload)
        digest = sha(payload)
    require(ca.digest(manifest, 4000000) == digest, "manifest changed")
    return cases, digest


def report(
    images: dict[str, Path],
    baseline: Path,
    previous: Path,
    folders: list[Path],
    data: Path,
    digest: str | None,
    src: dict,
) -> dict:
    old = prev.loaded(baseline, prev.BASELINE)
    history = prev.loaded(previous, base.BASELINE)
    require(history["sources"] == prev.pins(), "previous sources changed")
    streams = prev.read_all(old, folders)
    hours = {}
    for s, item in zip(streams, history["historical"]["sessions"], strict=True):
        n = len(s.events)
        require(
            n == item["attempts"]
            and item["total"] == s.end - s.start
            and len(windows(s.start, s.end, s.events)) == item["accepted"],
            "session identity",
        )
        if n in readers.HOURS:
            require(n not in hours, "duplicate session")
            hours[n] = (s, item)
    require(set(hours) == set(readers.HOURS), "missing hour")
    cases, pin = ledger(images, [hours[n][0] for n in readers.HOURS], data, digest, src)
    sessions: list[dict] = []
    for n in readers.HOURS:
        item = hours[n][1]
        competing = cases[f"{n}-competing"]
        sessions.append(
            dict(
                attempts=n,
                accepted=item["accepted"],
                condition=item["condition"],
                active=cases[f"{n}-active"],
                competing=competing,
                passed=competing["runs"][0]["coverage"]["confirmed"]["500"][
                    "pass_guard"
                ],
            )
        )
    return dict(
        baseline=prev.BASELINE,
        previous=base.BASELINE,
        manifest=pin,
        sessions=sessions,
        passed=all(s["passed"] for s in sessions),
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
            "incorrect mode",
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
        with build(False) as prior, build(True) as corrected:
            images = {"original": prior, "ingress": corrected}
            hashes = readers.fingerprints(images)
            require(hashes["original"] != hashes["ingress"], "duplicate image")
            result = dict(
                schema="wht/ingress19-v1",
                sources=src,
                images=hashes,
                controls={k: base.controls(v) for k, v in images.items()},
                race=dict(
                    prior_prevalidated_accepted=True,
                    ingress_prevalidated_accepted=False,
                    superseded_writer_accepted=False,
                ),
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
            require(
                readers.fingerprints(images) == hashes and pins() == src, "code changed"
            )
        write_once(target, encode(result))
        return 0 if args.simulate else 3
    except ArithmeticError as exc:
        logging.error("Ingress audit discrepancy (%s).", exc)
        return 1
    except (*ERRORS, ImportError, RuntimeError, subprocess.SubprocessError) as exc:
        logging.error(
            "Ingress study refused (%s). Preserve the evidence.", type(exc).__name__
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
