"""Read-only B1 inventory. This command can explain a hold but cannot release one."""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
from pathlib import Path
import stat
import subprocess
import sys

from .capture import Windows, encode
from .model import Model
from .station import DIGEST, PIN, upstream

MARKER = "qualcomm-campaign-active-or-quarantined.json"
MAX_MARKER = 65_536


def administrator() -> bool:
    """Use the same effective administrator check as the persistent campaign."""
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def _unique(pairs: list[tuple[str, object]]) -> dict:
    fields: dict[str, object] = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("duplicate field")
        fields[key] = value
    return fields


def _campaign(path: Path) -> str:
    try:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or info.st_size > MAX_MARKER
        ):
            return "unknown"
        with path.open("rb") as f:
            data = f.read(MAX_MARKER + 1)
        if len(data) != info.st_size:
            return "unknown"
        body = json.loads(data, object_pairs_hook=_unique)
        state = body.get("state") if isinstance(body, dict) else None
        if state in ("quarantined", "active"):
            return state
    except (OSError, ValueError, RecursionError):
        pass  # Unreadable never means released.
    return "unknown"


def inventory(state_root: Path) -> dict:
    """Use the acquisition owner's artifacts folder, including unfinished campaigns."""
    parent = state_root / "artifacts"
    try:
        with os.scandir(parent) as entries:
            names = {item.name.casefold() for item in entries}
    except OSError:
        return dict(campaign="unknown", passive_marker=None, bound_marker=None, unfinished_bound=None)
    return dict(
        campaign=_campaign(parent / MARKER) if MARKER in names else "absent",
        passive_marker="passive-observation-active.json" in names,
        bound_marker="bound-campaign-quarantine.json" in names,
        unfinished_bound=any(
            n.startswith("bound-campaign-in-progress-") and n.endswith(".json") for n in names
        ),
    )


def check(state_root: Path, wht: Path) -> dict:
    with upstream(wht):
        pass  # Verify the allowlist and digest without starting an acquisition.
    before = inventory(state_root)
    admin = administrator()
    reader = Windows()
    sample = reader.sample(0, 7)
    point = Model().push(sample)
    markers = inventory(state_root)
    blockers = []
    if before != markers:
        blockers.append("markers_changed")
    if markers["campaign"] in ("active", "quarantined"):
        blockers.append("private_campaign_" + markers["campaign"])
    else:
        blockers.append("disposition_unverified")
    for name in ("passive_marker", "bound_marker", "unfinished_bound"):
        if markers[name]:
            blockers.append(name)
    if not admin:
        blockers.append("administrator_required")
    if sample.power != "ac":
        blockers.append("ac_required")
    if point.state != "anchor" or reader.hz <= 0:
        blockers.append("clock_unavailable")
    return dict(
        schema="wht/b1-preflight-v1",
        live_authorized=False,
        campaign_pass=False,
        acquisition=markers,
        blockers=blockers,
        not_assessed=["lifecycle_approval", "adapter_identity", "roster", "operator_permissions"],
        administrator=admin,
        qpc_hz=reader.hz,
        power=sample.power,
        local_state=point.state,
        local_reason=point.reason,
        offline_pin=PIN,
        offline_digest=DIGEST,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-root", type=Path, required=True, help="authoritative acquisition checkout")
    parser.add_argument("--wht", type=Path, required=True, help="trusted full-history Git checkout")
    args = parser.parse_args()
    try:
        report = check(args.state_root, args.wht)
        sys.stdout.buffer.write(encode(report))
    except (
        AttributeError,
        OSError,
        ValueError,
        ImportError,
        ArithmeticError,
        subprocess.SubprocessError,
    ) as exc:
        logging.error("Cannot verify local clock or pinned offline source (%s)", type(exc).__name__)
        return 2
    # No file-state observation proves that acquisition was authorized.
    return 3


if __name__ == "__main__":
    sys.exit(main())
