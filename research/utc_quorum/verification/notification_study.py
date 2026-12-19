"""B14.8B notification comparison. Never opens a device or publishes a time."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
import logging
from pathlib import Path
import subprocess

from clock_observer import notification as n, station_handoff as h
from clock_observer.capture import encode, sha, write_once
from clock_observer.consumer_report import ERRORS
from verification import handoff_study as prior, native_notification as native

DOCS = Path(__file__).resolve().parents[1] / "docs"
PLAN = DOCS / "EXPERIMENT-B14.8B.md"
FALSE_FLAGS = (
    "qualified",
    "publishable",
    "hardware_qualified",
    "acquisition_authorized",
    "change_policy",
    "utc_qualified",
)
MAX_BYTES = 12_000_000


def pins() -> dict[str, str]:
    source = prior.sources()
    for p in (
        Path(__file__),
        Path(n.__file__),
        Path(native.__file__),
        native.SOURCE,
        PLAN,
    ):
        source[p.name] = sha(p.read_bytes().replace(b"\r\n", b"\n"))
    h.require(source["station_handoff.cpp"] == native.PIN, "unrecognized prior source")
    return source


def seal(kind: str, **payload: object) -> dict:
    data = dict(
        schema="wht/notification-v1",
        kind=kind,
        sources=pins(),
        utc_error_ns=None,
        **dict.fromkeys(FALSE_FLAGS, False),
        **payload,
    )
    return dict(**data, sha256=sha(encode(data)))


def report(repo: Path | None, folders: list[Path] | None, compiled: bool) -> dict:
    h.require((repo is None) == (folders is None), "partial historical inputs")
    original = pins()
    with native.build() if compiled else nullcontext(None) as worker:
        controls = native.cases.controls(worker)
        history = (
            prior.historical(repo, folders, worker)
            if repo is not None and folders is not None
            else None
        )
    h.require(original == pins(), "source changed")
    return seal(
        "historical" if history else "control",
        arms=list(native.arms()) if compiled else [],
        controls=controls,
        historical=history,
    )


def bundle(rows: list[list[int]], frequency: int, build: dict, smoke: bool) -> dict:
    h.require(
        type(frequency) is int and 0 < frequency <= 10**10 and type(smoke) is bool,
        "timing domain",
    )
    hashes = ("image_sha256", "compiler_sha256", "source_sha256", "owner_sha256")
    h.require(
        set(build) == {*hashes, "architecture", "toolchain"}
        and all(
            type(build[k]) is str
            and len(build[k]) == 64
            and set(build[k]) <= set("0123456789abcdef")
            for k in hashes
        )
        and build["toolchain"] == "msvc"
        and build["architecture"] in ("win32", "win-amd64", "win-arm64")
        and build["owner_sha256"] == native.PIN
        and build["source_sha256"] == pins()[native.SOURCE.name],
        "invalid build evidence",
    )
    h.require(type(rows) is list, "missing rows")
    return seal(
        "smoke" if smoke else "measurement",
        arms=list(n.ARMS),
        unit="ns",
        qpc_hz=frequency,
        columns=list(n.COLUMNS),
        rows=rows,
        build=build,
        summary=n.analyze(rows, smoke=smoke),
    )


def measure(smoke: bool) -> dict:
    original = pins()
    with native.build() as worker:
        native.cases.controls(worker)
        rows, hz = worker.measure(smoke=smoke)
        h.require(original == pins(), "source changed during run")
        return bundle(rows, hz, worker.metadata, smoke)


def unique(items: list[tuple[str, object]]) -> dict:
    values = dict(items)
    h.require(len(values) == len(items), "duplicate field")
    return values


def verify(path: Path) -> dict:
    """Reconstruct the report. A digest checks integrity, not source authenticity."""
    h.require(
        path.is_file() and path.stat().st_size <= MAX_BYTES, "invalid timing input"
    )
    with path.open("rb") as file:
        raw = file.read(MAX_BYTES + 1)
    h.require(len(raw) <= MAX_BYTES, "oversized timing input")
    data = json.loads(raw, object_pairs_hook=unique)
    h.require(
        type(data) is dict and data["kind"] in ("smoke", "measurement"),
        "unsupported timing report",
    )
    rebuilt = bundle(
        data["rows"], data["qpc_hz"], data["build"], data["kind"] == "smoke"
    )
    h.require(encode(data) == encode(rebuilt), "changed timing report")
    return rebuilt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--measure", action="store_true")
    mode.add_argument("--wht", type=Path)
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--station", type=Path, nargs=5)
    parser.add_argument(
        "--native", action="store_true", help="require parity in each supported channel"
    )
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    try:
        h.require(
            (a.wht is None) == (a.station is None)
            and not a.output.exists()
            and a.output.parent.is_dir()
            and (not a.native or a.simulate or a.wht is not None),
            "check modes and fresh output",
        )
        if a.verify is not None:
            data = verify(a.verify)
        elif a.smoke or a.measure:
            data = measure(a.smoke)
        else:
            data = report(a.wht, a.station, a.native)
        write_once(a.output, encode(data))
        return 3 if a.wht is not None else 0
    except ArithmeticError:
        logging.error("Notification worker or accounting disagreement")
        return 1
    except (*ERRORS, RuntimeError, ImportError, subprocess.SubprocessError) as exc:
        logging.error(
            "Notification study refused (%s). Check platform, source, compiler, inputs and unused output.",
            type(exc).__name__,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
