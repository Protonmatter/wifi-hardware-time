"""Conditions a run was made under, and the events that invalidate windows.

A result belongs to one link and one path. This module records the link
(by a salted hash only: never the network name, an address, or a public IP),
the power state, and what Windows Time is doing, and derives events (link
change, gap, clock step) that later invalidate windows. The parsers are pure:
text in, values out. `snapshot` is the only part that touches the system, and
it never raises: a failed command leaves its fields None.
"""
from __future__ import annotations

import ctypes
import hashlib
import ipaddress
import math
import re
import subprocess

from .exchange import SCHEMA, RunError, Sample, qpc_ns, wall_ns

WIRELESS_SUBGROUP = "19cbb8fa-5279-450e-9fac-8a3d5fedd0c1"
COMMAND_TIMEOUT_S = 3.0
GAP_PERIODS = 3
LINK_KEYS = ("state", "link_id", "band", "channel")
SNAPSHOT_EVERY_S = 60.0     # capture takes a snapshot between rounds once this long has passed
MAX_SPAN_WINDOWS = 100_000  # a span covering more windows than this is not walked

# "<field name> : <address>", e.g. "AP BSSID : aa:..." or ", BSSID: aa:..." in a colocated-AP list
_ROLE_MAC = re.compile(r"([A-Za-z][A-Za-z ]*?)\s*:\s*([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})(?![0-9A-Fa-f:])")
# The associated access point, alone on its line: "AP BSSID : aa:...". Where no line carries
# that name the field is the older "BSSID : aa:...", again alone on its line. An entry of the
# colocated-AP list shares its line with a band and a channel and is neither.
_AP_LINE = re.compile(r"^\s*(AP\s+)?BSSID\s*:\s*([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})\s*$")
# not an access point: all zeros, broadcast, and the placeholder some platforms return for an
# address they withhold (not known to be printed by Windows; a real access point cannot have it)
_NO_ADDRESS = ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "02:00:00:00:00:00")
_AP_LABEL = re.compile(r"^\s*AP\s+BSSID\s*:")
_NAME_LINE = re.compile(r"^\s*Name\s*:")
_KV = re.compile(r"^\s*([A-Za-z][A-Za-z ]*?)\s*:\s*(.*?)\s*$")


def link_id(entries: list[str], salt: str) -> str:
    """12 hex chars of SHA-256 over salt + the entries, in the order given.

    `parse_wlan` passes one "<field name>=<address>" entry per access point
    address, in the order reported, so two access points swapping roles
    changes the identity.
    """
    body = salt + ",".join(entries)
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def _blocks(text: str) -> list[list[str]]:
    blocks: list[list[str]] = []
    for line in text.splitlines():
        if _NAME_LINE.match(line):
            blocks.append([])
        if blocks:
            blocks[-1].append(line)
    return blocks or [text.splitlines()]


def _field(lines: list[str], key: str) -> str | None:
    for line in lines:
        m = _KV.match(line)
        if m and m.group(1) == key:
            return m.group(2) or None
    return None


def _states(lines: list[str]) -> list[str]:
    """Every `State` value in these lines, in order, case and spacing folded."""
    return [m.group(2).strip().casefold() for m in map(_KV.match, lines) if m and m.group(1) == "State"]


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def parse_wlan(text: str, salt: str) -> dict:
    """Pick the connected interface (else the first) from `netsh wlan show interfaces`.

    Only the salted `link_id` is derived from addresses: one
    "<field name>=<address>" entry per access point address on a BSSID line,
    in the order they appear. The addresses and the network name are dropped
    here and appear in nothing returned.

    `link_id` is None unless the associated access point's own address was read: exactly one
    connected interface, with exactly one access-point line holding a real address. That line is
    the one labelled `AP BSSID`. A `BSSID` field alone on its line stands in for it only in the
    older listing, which has neither that label nor a colocated-AP list: where the label is
    there and its value cannot be read, or the list is there, another line is not the
    association. A listing without the line or with two of them, with the address hidden,
    malformed or a placeholder, with the field under a name this parser does not know, with
    only the colocated-AP list, with no `Name` lines to tell interfaces apart, or with a second
    connected interface anywhere in it, however its state is spelled (nothing here says which
    one carries the traffic), identifies no link. A hash of the salt alone would be the same in
    every snapshot and read as a link that never changed (third review, P0). Five of these
    conditions came from the independent check that followed: the placeholder, the unreadable
    label beside another line, the colocated list one field a line, the missing `Name` lines,
    and the second interface however its state is spelled.
    """
    blocks = _blocks(text)
    connected = [b for b in blocks if _field(b, "State") == "connected"]
    lines = connected[0] if connected else blocks[0]
    entries = [f"{role.strip()}={mac.lower()}"
               for line in lines if "BSSID" in line for role, mac in _ROLE_MAC.findall(line)]
    found = [m for m in map(_AP_LINE.match, lines) if m]
    named = [m for m in found if m.group(1)]                   # the lines that say "AP BSSID"
    newer = any(_AP_LABEL.match(line) or "colocated" in line.casefold() for line in lines)
    associated = [m.group(2).lower() for m in (named if newer else found)]
    everywhere = text.splitlines()
    one_interface = (any(_NAME_LINE.match(line) for line in everywhere) and len(connected) == 1
                     and _states(everywhere).count("connected") == 1 and _states(lines) == ["connected"])
    identified = one_interface and len(associated) == 1 and associated[0] not in _NO_ADDRESS
    return dict(state=_field(lines, "State"), band=_field(lines, "Band"), channel=_int(_field(lines, "Channel")),
                radio=_field(lines, "Radio type"), rssi=_int(_field(lines, "Rssi")),
                link_id=link_id(entries, salt) if identified else None)


def parse_powercfg(text: str, power_source: str | None) -> int | None:
    """The power-saving index for the active source ("ac" or "battery")."""
    which = {"ac": "AC", "battery": "DC"}.get(power_source or "")
    if which is None:
        return None
    m = re.search(rf"Current {which} Power Setting Index:\s*(0x[0-9A-Fa-f]+|\d+)", text)
    return int(m.group(1), 0) if m else None


def _w32_source(value: str) -> str:
    """The source as kept: the word `address` for an IPv4 or IPv6 literal (with or without a
    `,0x..` flag suffix, IPv6 with or without brackets), so no address is written; else as given."""
    core = re.sub(r",0x[0-9A-Fa-f]+$", "", value.strip())
    if core.startswith("[") and core.endswith("]"):
        core = core[1:-1]
    try:
        ipaddress.ip_address(core)
    except ValueError:
        return value
    return "address"


def parse_w32tm(text: str) -> tuple[str | None, int | None]:
    """(time source, poll interval in seconds) from `w32tm /query /status`. A source given as
    an address literal is returned as `address`; host names are kept."""
    src = re.search(r"^\s*Source:[ \t]*(.*?)\s*$", text, re.M)
    poll = re.search(r"^\s*Poll Interval:.*\((\d+)\s*s\)", text, re.M)
    source = (src.group(1) or None) if src else None
    return (_w32_source(source) if source else None), int(poll.group(1)) if poll else None


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_uint32), ("BatteryFullLifeTime", ctypes.c_uint32)]


def power_source() -> str | None:
    """"ac" or "battery" from GetSystemPowerStatus; None if unknown."""
    try:
        st = _PowerStatus()
        if not ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(st)):
            return None
        return {1: "ac", 0: "battery"}.get(st.ACLineStatus)
    except Exception:
        return None


def decode_output(data: bytes) -> str:
    """Command output as text: UTF-8 if it decodes, else the console's OEM code page with
    undecodable bytes replaced, so a non-ASCII network name cannot make a snapshot unreadable."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data.decode("oem", errors="replace")
        except LookupError:             # no "oem" codec off Windows
            text = data.decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n")


def _run(args: list[str]) -> str | None:
    try:
        r = subprocess.run(args, capture_output=True, timeout=COMMAND_TIMEOUT_S,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return decode_output(r.stdout) if r.returncode == 0 else None
    except Exception:
        return None


def snapshot(salt: str) -> dict:
    """One row of conditions. Never raises; a failed source leaves its fields None."""
    t_ns, q_ns = wall_ns(), qpc_ns()
    src = power_source()
    wlan = _run(["netsh", "wlan", "show", "interfaces"])
    power = _run(["powercfg", "/query", "SCHEME_CURRENT", WIRELESS_SUBGROUP])
    w32 = _run(["w32tm", "/query", "/status"])
    try:
        link = parse_wlan(wlan, salt) if wlan is not None else {}
    except Exception:
        link = {}
    for k in ("state", "band", "channel", "radio", "rssi", "link_id"):
        link.setdefault(k, None)
    try:
        index = parse_powercfg(power, src) if power is not None else None
    except Exception:
        index = None
    try:
        w_src, w_poll = parse_w32tm(w32) if w32 is not None else (None, None)
    except Exception:
        w_src, w_poll = None, None
    return dict(t_ns=t_ns, q_ns=q_ns, **link, power_source=src, power_saving_index=index,
                w32time_source=w_src, w32time_poll_s=w_poll)


def link_events(snaps: list[dict], time_key: str = "t_ns") -> list[tuple[int, str]]:
    """A `link_changed` event at the later snapshot when the link differs from the previous one."""
    return [(b[time_key], "link_changed") for a, b in zip(snaps, snaps[1:])
            if any(a.get(k) != b.get(k) for k in LINK_KEYS)]


def link_spans(snaps: list[dict], time_key: str = "t_ns") -> list[tuple[int, int, str]]:
    """(earlier, later, "link_changed") for two consecutive snapshots whose link differs: the
    change happened somewhere between them, so every window from the one holding the earlier
    snapshot to the one holding the later is affected. Pass readable snapshots only."""
    return [(a[time_key], b[time_key], "link_changed") for a, b in zip(snaps, snaps[1:])
            if any(a.get(k) != b.get(k) for k in LINK_KEYS)]


def gaps(times_ns: list[int], period_s: float) -> list[tuple[int, str]]:
    """Two consecutive times more than 3 poll periods apart: a `gap` at the later time."""
    limit = GAP_PERIODS * period_s * 1e9
    return [(b, "gap") for a, b in zip(times_ns, times_ns[1:]) if b - a > limit]


def clock_steps(samples: list[Sample], limit_s: float = 0.005) -> list[tuple[int, str]]:
    """A `clock_step` at a sample's q1_ns when the system clock moved against QPC by more than limit_s.

    Two places are looked at: between consecutive samples (wall minus QPC at
    t1 jumps), and inside one successful exchange (its wall elapsed time
    t4 - t1 differs from its QPC elapsed time q4 - q1). A sample is reported
    at most once. v1 samples have no QPC and are ignored; failed samples still
    carry both clocks at t1 and count for the first check only.

    The two clocks are never read at one instant. Where a sample records how
    far apart its reads were (`wq1_ns`, `wq4_ns`), that much apparent movement
    is explained by the reads and is not a step: the wall clock at q1 lies in
    [t1, t1 + wq1], and t4 - t1 may exceed q4 - q1 by up to wq1 + wq4. A sample
    whose reads were more than limit_s apart says nothing either way: it is a
    `read_stall` (its window is invalidated under that name), and it is not
    the reference the next sample is compared with. Samples without the fields
    are judged as before.
    """
    limit_ns = limit_s * 1e9
    events: list[tuple[int, str]] = []
    prev: tuple[int, int] | None = None     # wall minus QPC at the last sample with tight reads: [low, high]
    for s in sorted((s for s in samples if s.schema == SCHEMA and s.q1_ns > 0), key=lambda s: s.q1_ns):
        w1, w4 = max(s.wq1_ns, 0), max(s.wq4_ns, 0)
        if w1 > limit_ns or (s.ok and w4 > limit_ns):
            events.append((s.q1_ns, "read_stall"))
            continue
        low, high = s.t1_ns - s.q1_ns, s.t1_ns - s.q1_ns + w1
        jumped = prev is not None and (low - prev[1] > limit_ns or prev[0] - high > limit_ns)
        excess = (s.t4_ns - s.t1_ns) - (s.q4_ns - s.q1_ns)
        inside = s.ok and s.q4_ns > 0 and (excess < -limit_ns or excess > limit_ns + w1 + w4)
        if jumped or inside:
            events.append((s.q1_ns, "clock_step"))
        prev = (low, high)
    return events


def gap_spans(times_ns: list[int], period_s: float) -> list[tuple[int, int]]:
    """(earlier, later) for two consecutive times more than 3 poll periods apart."""
    limit = GAP_PERIODS * period_s * 1e9
    return [(a, b) for a, b in zip(times_ns, times_ns[1:]) if b - a > limit]


def max_snapshot_gap_s(period_s: float | None) -> float:
    """How far apart two snapshots may be and still say the link held between them: twice the
    snapshot interval, or twice the poll period when that is longer (snapshots are taken only
    between rounds). 120 s for a 10 s period."""
    return 2 * max(SNAPSHOT_EVERY_S, period_s or 0.0)


def _connected(snap: dict) -> bool:
    return snap.get("state") == "connected" and isinstance(snap.get("link_id"), str) and bool(snap["link_id"].strip())


def check_link_ids(snaps: list[dict]) -> None:
    """Only the 12 lowercase hex digits written by link_id can establish a contract 3 link."""
    for snap in snaps:
        value = snap.get("link_id")
        if value is not None and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{12}", value)):
            raise RunError("malformed access point identity in a conditions snapshot")


def link_unknown_spans(snaps: list[dict], start_ns: int, end_ns: int, max_gap_ns: int,
                       time_key: str = "q_ns") -> list[tuple[int, int]]:
    """The parts of [start_ns, end_ns] in which nothing says the link was up and the same.

    Evidence for a stretch is two consecutive readable snapshots, both `connected` with a link
    identity, no more than `max_gap_ns` apart: the stretch between them is covered. Everything
    else is unknown: before the first such pair, after the last, across a stale gap, and either
    side of a snapshot that is not connected or carries no identity. Unknown is not broken: a
    link change seen between two snapshots is reported by `link_spans`, which invalidates. Pass
    readable snapshots in time order.
    """
    covered = [(a[time_key], b[time_key]) for a, b in zip(snaps, snaps[1:])
               if _connected(a) and _connected(b) and b[time_key] - a[time_key] <= max_gap_ns]
    unknown: list[tuple[int, int]] = []
    at = start_ns
    for a, b in covered:
        if b < at:
            continue
        if a > at:
            unknown.append((at, min(a, end_ns)))
        at = max(at, b)
        if at >= end_ns:
            break
    if at < end_ns:
        unknown.append((at, end_ns))
    return [(a, b) for a, b in unknown if a < b]


def windows_touching(spans: list[tuple[int, int]], t0_ns: int, width_ns: int, n_windows: int) -> set[int]:
    """Indices of the windows 0..n_windows-1 that a span overlaps by any amount. Each span is
    clipped to the windows that exist before it is walked. A span's two ends are open: a span
    that only touches a window's edge does not overlap it."""
    out: set[int] = set()
    for a, b in spans:
        if b <= a:
            continue
        lo = max((a - t0_ns) // width_ns, 0)
        hi = min((b - 1 - t0_ns) // width_ns, n_windows - 1)
        out.update(range(lo, hi + 1))
    return out


def invalid_windows(events: list[tuple[int, str]], t0_ns: int, window_s: float,
                    spans: list[tuple] | tuple = (), *, last_index: int | None = None) -> dict[int, str]:
    """Window index -> reason.

    A point event `(t, reason)` invalidates the window holding t. A span
    `(start, end)` (reason `gap`) or `(start, end, reason)` invalidates every
    window from the one holding its start through the one holding its end.
    When both name one window the point event's reason is kept; when two of
    the same kind compete, the earliest by time (a span's time is its start).

    Nothing is walked before it is bounded. With `last_index` (the index of the
    last window that can matter: the incomplete tail's) every event and span is
    clipped to 0..last_index first. Without it, a span that would cover more
    than MAX_SPAN_WINDOWS windows raises RunError. A window that is not a
    usable width raises RunError.
    """
    if not math.isfinite(window_s) or window_s <= 0 or round(window_s * 1e9) < 1:
        raise RunError("the window must be a finite number of at least 1 ns")
    width = round(window_s * 1e9)
    points: dict[int, tuple[int, str]] = {}
    for t, reason in sorted(events):
        if t >= t0_ns and (last_index is None or (t - t0_ns) // width <= last_index):
            points.setdefault((t - t0_ns) // width, (t, reason))
    ranged: dict[int, tuple[int, str]] = {}
    for span in spans:
        a, b = span[0], span[1]
        reason = span[2] if len(span) > 2 else "gap"
        if b < t0_ns or b < a:
            continue
        lo, hi = max(a - t0_ns, 0) // width, (b - t0_ns) // width
        if last_index is not None:
            hi = min(hi, last_index)
        elif hi - lo >= MAX_SPAN_WINDOWS:
            raise RunError(f"a span of events covers more than {MAX_SPAN_WINDOWS} windows: its times are not one run's")
        for i in range(lo, hi + 1):
            if i not in ranged or a < ranged[i][0]:
                ranged[i] = (a, reason)
    out = {i: reason for i, (_, reason) in ranged.items()}
    out.update({i: reason for i, (_, reason) in points.items()})
    return dict(sorted(out.items()))
