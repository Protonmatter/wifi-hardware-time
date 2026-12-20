"""B14.22B. Timed queue-only replays, with precomputed untimed outcomes."""

from __future__ import annotations

from collections.abc import Callable
from itertools import permutations
from pathlib import Path

from clock_observer.capture import encode, sha, write_once
from clock_observer.joint_fit import Point
from clock_observer.joint_replay import Event
from clock_observer.labels22 import Job, check
from clock_observer.station_handoff import require
from clock_observer.validation18 import Stream
from verification import clock_archive as ca, native22 as native, study18


def cases() -> dict[str, Job]:
    """All runs offer 24,000 events over 120 represented seconds, at 2 Hz source cadence."""
    s = Stream(
        0,
        1_200_000_000,
        tuple(
            Event(x + 230000, Point(x - 1000, x + 1000, x // 10, i + 1))
            for i, x in enumerate(range(10000, 1_200_000_000, 5_000_000))
        ),
    )
    steady = tuple(range(0, s.end, 50000))
    burst = tuple(x - x % 10_000_000 if x < 1_000_000_000 else x for x in steady)
    return dict(
        steady=Job(s, steady, capacity=128),
        full=Job(s, steady, capacity=100),
        burst=Job(s, burst, capacity=100),
    )


def verify(wire: str, q: dict) -> dict:
    fields = wire.rstrip("\n").split(" ")
    check(
        len(fields) == 10
        and fields[0] == "B"
        and wire == " ".join(fields) + "\n"
        and all(
            0 < len(v) <= 20 and v.isascii() and v.isdecimal() and str(int(v)) == v
            for v in fields[1:]
        ),
        "benchmark frame",
    )
    duration, accepted, drops, peak, ok, checksum, slot, fifo, state = map(
        int, fields[1:]
    )
    check(
        (accepted, drops, peak, ok, checksum)
        == (
            q["accepted"],
            q["counts"]["overload"],
            q["peak"],
            q["counts"]["ok"],
            q["checksum"],
        )
        and 0 < duration <= 60_000_000_000
        and slot == 16
        and fifo == q["capacity"] * slot
        and state == 872,
        "benchmark counters or sizes",
    )
    return dict(
        duration_ns=duration,
        accepted=accepted,
        overload=drops,
        peak=peak,
        ok=ok,
        checksum=checksum,
        slot_bytes=slot,
        fifo_bytes=fifo,
        state_bytes=state,
        offered_per_second=q["inputs"] * 10**9 // duration,
        accepted_per_second=accepted * 10**9 // duration,
        ok_per_second=ok * 10**9 // duration,
    )


def ledger(
    exe: Path,
    folder: Path,
    digest: str | None,
    binding: dict,
    controls: dict,
    recheck: Callable[[], None],
) -> dict:
    work = cases()
    schedule = {
        f"{block}-{name}": name
        for block, order in enumerate(permutations(work))
        for name in order
    }
    requests = {name: job.request(True) for name, job in work.items()}
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    identity = dict(
        schema="wht/throughput22-v1",
        binding=binding,
        order=list(schedule),
        requests={n: sha(t.encode("ascii")) for n, t in requests.items()},
    )
    if digest is None:
        recheck()
        ca.output_path(folder).mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        transcripts = {}
        for key, name in schedule.items():
            body = native.invoke(exe, requests[name])
            raw = body.encode("ascii")
            write_once(folder / f"{key}.txt", raw)
            transcripts[key] = sha(raw)
            verify(body, controls[name]["queue"])
        recheck()
        payload = encode(dict(**identity, transcripts=transcripts))
        write_once(manifest, payload)
        digest = sha(payload)
    doc = study18.loaded(manifest, digest)
    require(
        doc.keys() == identity.keys() | {"transcripts"}
        and encode({k: doc[k] for k in identity}) == encode(identity)
        and ca.digest(reservation, 2_000_000) == sha(encode(identity)),
        "reservation mismatch",
    )
    saved = doc["transcripts"]
    require(
        type(saved) is dict
        and saved.keys() == schedule.keys()
        and {p.name for p in folder.iterdir()}
        == {reservation.name, manifest.name} | {f"{key}.txt" for key in schedule},
        "run roster",
    )
    runs = {}
    for key, name in schedule.items():
        path = folder / f"{key}.txt"
        require(ca.digest(path, 512) == saved[key], "changed benchmark transcript")
        data = path.read_bytes()
        require(sha(data) == saved[key], "transcript drift")
        runs[key] = verify(data.decode("ascii"), controls[name]["queue"])
    require(ca.digest(manifest, 4_000_000) == digest, "manifest drift")
    return dict(manifest=digest, order=list(schedule), runs=runs)
