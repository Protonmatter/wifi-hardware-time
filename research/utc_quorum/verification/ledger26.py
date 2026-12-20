"""B14.26B write-once reservation and exact transcript replay."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import re

from clock_observer.capture import encode, sha, write_once
from clock_observer.station_handoff import require
from verification import clock_archive as ca, native26, study18

VERSION = "wht/scan26-ledger-v1"


def locations(
    target: Path, folder: Path, digest: str | None, inputs: tuple[Path, ...]
) -> None:
    roots = [ca.local(p).resolve() for p in inputs]
    directory = (
        ca.output_path(folder) if digest is None else ca.local(folder)
    ).resolve()
    require(
        not target.resolve().is_relative_to(directory)
        and all(
            not directory.is_relative_to(r)
            and not target.resolve().is_relative_to(r)
            for r in roots
        ),
        "evidence collision",
    )
    if digest is not None:
        require(
            ca.digest(directory / "manifest.json", 4_000_000) == digest,
            "ledger digest",
        )


def collect(
    exe: Path,
    folder: Path,
    digest: str | None,
    binding: dict,
    requests: dict[str, str],
    audit: Callable[[str, str, str], dict],
    recheck: Callable[[], None],
) -> dict:
    require(
        bool(requests)
        and len(requests) <= 100
        and all(re.fullmatch("[a-z0-9-]{1,75}", k) for k in requests),
        "invalid roster",
    )
    identity = dict(
        schema=VERSION,
        binding=binding,
        order=list(requests),
        requests={k: sha(s.encode("ascii")) for k, s in requests.items()},
    )
    reservation = folder / "reservation.json"
    manifest = folder / "manifest.json"
    recheck()
    if digest is None:
        ca.output_path(folder).mkdir(exist_ok=False)
        ca.local(folder)
        write_once(reservation, encode(identity))
        traces = {}
        for key, request in requests.items():
            wire = native26.invoke(exe, request)
            data = wire.encode("ascii")
            write_once(folder / (key + ".txt"), data)
            traces[key] = sha(data)
            audit(key, wire, request)
        recheck()
        raw = encode(dict(**identity, transcripts=traces))
        write_once(manifest, raw)
        digest = sha(raw)
    doc = study18.loaded(manifest, digest)
    hashes = doc.get("transcripts")
    if not isinstance(hashes, dict):
        raise ValueError("missing transcript hashes")
    names = {manifest.name, reservation.name} | {k + ".txt" for k in requests}

    def verify() -> None:
        require(
            hashes.keys() == requests.keys()
            and encode(doc) == encode(dict(**identity, transcripts=hashes))
            and ca.digest(reservation, 4_000_000) == sha(encode(identity))
            and ca.digest(manifest, 4_000_000) == digest
            and {p.name for p in folder.iterdir()} == names,
            "ledger identity",
        )

    verify()
    runs = {}
    for key, request in requests.items():
        path = folder / (key + ".txt")
        require(ca.digest(path, 4_000_000) == hashes[key], "trace identity")
        data = path.read_bytes()
        require(sha(data) == hashes[key], "trace drift")
        runs[key] = audit(key, data.decode("ascii"), request)
    recheck()
    verify()
    for key in requests:
        require(
            ca.digest(folder / (key + ".txt"), 4_000_000) == hashes[key],
            "final trace drift",
        )
    return dict(manifest=digest, order=list(requests), runs=runs)
