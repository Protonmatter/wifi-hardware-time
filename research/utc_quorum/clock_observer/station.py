"""Read the persistent Qualcomm sampler's own evidence through its pinned offline validator.

No device access or fallback decoder. This uses only the local Git object database.
No network access, driver commands, ETW control or sampler activation.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import importlib
import io
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from typing import Callable, Iterator
from zipfile import ZipFile

from .capture import sha
from .model import NS

PIN = "cd97c0d700888ce8cf925648c11ed54ba338537a"
DIGEST = "930205f3eb2f6c529101cbd56d64252feceafce9d05809d10051c411ca3412ac"
MODULES = [
    "clock_models/analyze_bound_run",
    "clock_models/sample_screen",
    "clock_models/replay_causal_provider",
    "clock_models/settle",
    "clock_models/causal_provider",
    "clock_models/rate_bound",
    "clock_models/replay_wander",
    "clock_models/wander_provider",
    "clock_models/bracket_bound",
    "tsf/sampler_receipts",
    "clock_models/soc_domain_test",
    "clock_models/beacon_consistency",
    "clock_models/analyze_clock_pairing_hypothesis",
    "evidence/validate_research_bundle",
    "tsf/qualcomm_protocol",
    "tsf/tsf_sampler",
]
REQUIRED = [
    "run-result.json",
    "sampler-session-start.json",
    "sampler-session.json",
    "requests.jsonl",
    "raw-timing.jsonl",
    "live-observer.jsonl",
    "beacons.jsonl",
    "session.json",
    "sampler-schedule.jsonl",
]
STALE_S = 3


@contextlib.contextmanager
def upstream(git: Path) -> Iterator[SimpleNamespace]:
    """Load only the pinned offline code, never the current checkout or a capture's Python files."""
    names = sorted("research/" + name + ".py" for name in MODULES)
    if any(name == "research" or name.startswith("research.") for name in sys.modules):
        raise ValueError("use a fresh interpreter for pinned TSF replay")
    raw = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(git.resolve()), "archive", "--format=zip", PIN, *names],
        capture_output=True,
        check=True,
        timeout=30,
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0"),
    ).stdout
    with ZipFile(io.BytesIO(raw)) as archive:
        modules = {name: archive.read(name) for name in names}
    if sha(b"".join(modules.values())) != DIGEST:
        raise ValueError("upstream offline source digest mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        for name, body in modules.items():
            p = Path(tmp) / name
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(body)
            (p.parent / "__init__.py").touch()
        (Path(tmp) / "research/__init__.py").touch()
        sys.path.insert(0, tmp)
        try:
            replay = importlib.import_module("research.clock_models.replay_causal_provider")
            yield SimpleNamespace(
                replay=replay, settle=importlib.import_module("research.clock_models.settle").settle
            )
        finally:
            sys.path.remove(tmp)
            for key in list(sys.modules):
                if key == "research" or key.startswith("research."):
                    del sys.modules[key]


@dataclass(frozen=True)
class Tsf:
    sequence: int
    tsf_us: int
    lower_qpc: int
    upper_qpc: int
    available_qpc: int


@dataclass(frozen=True)
class Station:
    hz: int
    first: int
    end: int
    marker: str
    samples: tuple[Tsf, ...]
    audit: dict
    digests: dict


def _hashes(folder: Path) -> dict[str, str]:
    paths = [*REQUIRED]
    if (folder / "workload.json").exists():
        paths.append("workload.json")
    result = {}
    for name in paths:
        with (folder / name).open("rb") as f:
            result[name] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def receipt_index(live: list[dict]) -> dict[int, int]:
    """Reject incomplete or duplicate groups before the upstream arrival map can overwrite one."""
    order = ("report", "soc_timer", "delay")
    seen: dict[int, int] = {}
    index = previous = 0
    for r in live:
        if r.get("kind") not in order:
            continue
        tick, received = r["raw_timestamp"], r["received_qpc"]
        if (
            r["kind"] != order[index]
            or type(tick) is not int
            or type(received) is not int
            or not 0 <= tick <= received
            or received < previous
        ):
            raise ValueError("inconsistent TSF receipt")
        if not index:
            if tick in seen:
                raise ValueError("ambiguous TSF delivery")
            seen[tick] = received
        index = (index + 1) % 3
        previous = received
    if index:
        raise ValueError("incomplete observer group")
    return seen


def load_station(folder: Path, api: SimpleNamespace) -> Station:
    """Use upstream screening and causal availability. Never equate ETW occurrence with receipt."""
    hashes = _hashes(folder)
    source = api.replay
    data = source.load_run(folder)
    result = json.loads((folder / "run-result.json").read_bytes())
    sess = json.loads((folder / "sampler-session.json").read_bytes())
    if not data["completed"] or result.get("sampler") != "persistent" or result.get("cleanup_errors"):
        raise ValueError("failed or incomplete persistent TSF session")
    hz = data["qpc_hz"]
    requests = source._lines(folder / "requests.jsonl")
    schedule = source._lines(folder / "sampler-schedule.jsonl")
    if (
        not requests
        or hz != sess["qpc_frequency_hz"]
        or len(requests) != result.get("request_count")
        or len(schedule) != len(requests)
    ):
        raise ValueError("inconsistent TSF timing evidence")
    completed = {}
    for raw, slot in zip(requests, schedule, strict=True):
        if any(raw[key] != slot[key] for key in ("sequence", "qpc_request_before", "qpc_request_completed")):
            raise ValueError("TSF schedule disagrees with request")
        receipt = raw["controller_receipt_qpc"]
        if type(receipt) is not int or receipt < raw["qpc_request_completed"]:
            raise ValueError("invalid controller receipt")
        completed[raw["sequence"]] = receipt
    screen = source.screen(data["records"], data["requests"], hz)
    if screen.continuity_closed or screen.continuity_breaks or not screen.accepted:
        raise ValueError("TSF continuity unestablished")
    live = source._lines(folder / "live-observer.jsonl")
    receipts = receipt_index(live)
    arrivals = source.arrival_map(live)
    samples: list[Tsf] = []
    for s in screen.accepted:
        row = schedule[s.sequence - 1]
        if (
            row["report_raw_qpc"] != s.upper_qpc
            or row["report_received_qpc"] != receipts.get(s.upper_qpc)
            or receipts[s.upper_qpc] > arrivals[s.upper_qpc]
        ):
            raise ValueError("inconsistent report timing")
        at = source.availability(s, "causal-arrival", arrivals, completed)
        sample = Tsf(s.sequence, s.tsf_us, s.lower_qpc, s.upper_qpc, at)
        if (
            not sess["started_qpc"] <= s.lower_qpc <= s.upper_qpc < at
            or at > sess["ended_qpc"]
            or (samples and samples[-1].upper_qpc >= s.lower_qpc)
        ):
            raise ValueError("invalid TSF capture or delivery sequence")
        samples.append(sample)
    if _hashes(folder) != hashes:
        raise ValueError("TSF evidence changed during replay")
    audit = dict(
        pin=PIN,
        screen=screen.policy_version,
        accepted=len(samples),
        requests=len(requests),
        rejected=len(screen.rejected),
        own_losses=screen.own_losses,
        foreign_groups=screen.foreign_groups,
        foreign_commands=screen.foreign_commands,
        hardware_sampling_validated=result.get("firmware_sampling_validated"),
        clock="station TSF",
        qualification="offline diagnostics only",
        rate_prior_ppm=200,
        jump_us=25,
        intersect_span_s=10,
        stale_s=STALE_S,
    )
    return Station(
        hz,
        sess["started_qpc"],
        sess["ended_qpc"],
        hashes["sampler-session-start.json"],
        tuple(samples),
        audit,
        hashes,
    )


def settle_at(track: Station, ns: int, settle: Callable) -> dict:
    """Station minus QPC at one counter instant, rounded out to whole ns, with the delivery cutoff."""
    tick, remainder = divmod(ns * track.hz, NS)
    if remainder:
        return {"state": "off_counter_grid"}
    if not track.first <= tick <= track.end:
        return {"state": "outside_station"}
    if not track.samples or tick <= track.samples[0].upper_qpc or tick >= track.samples[-1].lower_qpc:
        return {"state": "unbracketed"}
    # A sample needs a later complete bracket to settle. Never settle beyond the witnessed session.
    result = settle(
        tick,
        list(track.samples),
        track.end,
        track.hz,
        rate_prior_ppm=200,
        jump_us=25,
        intersect_span_s=10,
        affine=False,
    )
    if result.state != "settled":
        return {"state": result.state}
    start, stop = result.earlier_sequence, result.later_sequence
    chosen = {s.sequence: s for s in track.samples if start <= s.sequence <= stop}
    if len(chosen) != stop - start + 1 or start not in chosen or stop not in chosen:
        return {"state": "missing_bracket_sample"}
    a, b = chosen[start], chosen[stop]
    if not a.upper_qpc < tick < b.lower_qpc or b.lower_qpc - a.upper_qpc > STALE_S * track.hz:
        return {"state": "stale_bracket"}
    when = result.settled_at_qpc
    if not max(a.available_qpc, b.available_qpc) <= when <= min(track.end, tick + STALE_S * track.hz):
        return {"state": "stale_delivery"}
    return dict(
        state="settled",
        earlier=start,
        later=stop,
        available_ns=math.ceil(Fraction(when * NS, track.hz)),
        low_ns=math.floor(result.low_us * 1000) - ns,
        high_ns=math.ceil(result.high_us * 1000) - ns,
    )
