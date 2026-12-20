"""Write-once offline trial reservations and exact, roster-bound replay."""

from __future__ import annotations
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
import re

from clock_observer.capture import encode, sha, write_once
from clock_observer.station_handoff import require
from verification import clock_archive as ca, native25, study18

# Two completed recordings predate the Python audit corrections. Only these
# exact manifest/reservation pairs may use the original verifier file hashes.
RECEIVER = "a5bb1fc0cdcaca93088b14a63ecaf4979ab8e914bcf0a9bd4de7131ebb341f67"
HYBRID = "fbf47929fdf7b728ff91c052c477d769ff3243353da2f4fa40358f6ccb34c6f1"
RESERVATIONS = {
    RECEIVER: "b8d0aa20af87c7cf377979eefe28d07faaf35973b2c72f1580244e4a1efc22c5",
    HYBRID: "bbe13c53d4f972964701fe370842372f621ed3d7337bd3c7c7e0ec7f59d4a7e8",
}
SUPPLEMENT = {
    "clock_observer/labels22.py": "f226398a581b7ce87f7e4cd11363c78914f19d20fa0f6f44fc0dbca0e73ce15c",
    "clock_observer/clock_closure.py": "a821f52e0d13ef853cb7d07cfd7a25b077b37b035e5ad474386926eae09929a9",
    "clock_observer/station_handoff.py": "9ea83187693fdd8fe84cb2c83a8fd4937c0ca652a7c6a9d58408ead3c957eeaa",
    "clock_observer/capture.py": "5768661dd371cc967fe9c58dcbef4549520181fc6f7917ae1f5840328091191b",
}


def recording(binding: dict, digest: str | None) -> dict:
    if digest not in RESERVATIONS:
        return binding
    require(("inputs" in binding) == (digest == HYBRID), "wrong recording family")
    original = deepcopy(binding)
    if digest == RECEIVER:
        files = original["sources"]["sources"]
        for key, value in SUPPLEMENT.items():
            require(files.pop(key, None) == value, "receiver dependency drift")
        files["clock_observer/receiver25.py"] = (
            "9d2f76d912f4d0f5308fadd90a7de153d771491d9cae3315e1931e0c3ad7ef6e"
        )
        files["verification/receiver25.py"] = (
            "f53f8e1c6b887c4baa946a909264950453fa6b9c9fc21e2abb97101384b69e40"
        )
    else:
        files = original["sources"]["files"]
        files["clock_observer/hybrid25.py"] = (
            "89ba09e518a2b4e80240b689a1b563457bfd0407ed1ec416e452e6b55979bbb3"
        )
        files["verification/hybrid25.py"] = (
            "204420f628577ef6280ed5427890a9166f5f8abd8704b6ecade6999bb7595b1c"
        )
    files["verification/ledger25.py"] = (
        "e2f787a1b3a5504226c4a673efc125120f4c230d7df4c6980f4cf5126f485359"
    )
    return original


def locations(
    target: Path, folder: Path, digest: str | None, inputs: tuple[Path, ...] = ()
) -> None:
    roots = [ca.local(p).resolve() for p in inputs]
    directory = (
        ca.output_path(folder) if digest is None else ca.local(folder)
    ).resolve()
    require(
        not target.resolve().is_relative_to(directory)
        and all(
            not directory.is_relative_to(r) and not target.resolve().is_relative_to(r)
            for r in roots
        ),
        "evidence collision",
    )
    if digest is not None:
        require(
            ca.digest(directory / "manifest.json", 4_000_000) == digest, "ledger digest"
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
        schema="wht/offline25-v1",
        binding=recording(binding, digest),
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
            wire = native25.invoke(exe, request)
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
            and (
                digest not in RESERVATIONS
                or sha(encode(identity)) == RESERVATIONS[digest]
            )
            and ca.digest(manifest, 4_000_000) == digest
            and {p.name for p in folder.iterdir()} == names,
            "ledger identity",
        )

    verify()
    runs = {}
    for key in requests:
        path = folder / (key + ".txt")
        require(ca.digest(path, 4_000_000) == hashes[key], "trace identity")
        data = path.read_bytes()
        require(sha(data) == hashes[key], "trace drift")
        runs[key] = audit(key, data.decode("ascii"), requests[key])
    recheck()
    verify()
    for key in requests:
        require(
            ca.digest(folder / (key + ".txt"), 4_000_000) == hashes[key],
            "final trace drift",
        )
    return dict(
        manifest=digest, order=list(requests), runs=runs, recording=identity["binding"]
    )
