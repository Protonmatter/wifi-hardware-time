"""One NTP exchange: packet build and parse, clock reads, the run-file loader.

`parse_reply` is a pure function of bytes and integers. Each exchange yields a
hard interval for (server - local) time, theta in [t3 - t4, t2 - t1] on the
system clock, whose width is (t4 - t1) - (t3 - t2) from those same readings
(schema v2). `delay_s` is the QPC round-trip less server time, so a step or
slew of the wall clock cannot change it; it is the selection key. Schema v1
rows kept only the midpoint and `delay_s`; their width is legacy.
"""
from __future__ import annotations

import ctypes
import json
import math
import socket
import struct
from dataclasses import dataclass, fields
from pathlib import Path

SCHEMA = "wht/ntp-exchange-v2"
SCHEMA_V1 = "wht/ntp-exchange-v1"

class RunError(ValueError):
    """A run that cannot be judged, for a reason safe to print: the message names what is wrong
    and never a value, an address or a name from the files."""


MIN_PERIOD_S = 4.0     # NIST asks for at least 4 s between queries to one host
MAX_SERVERS = 12
MAX_TIME_FROM_MEDIAN_NS = 7 * 86400 * 10**9   # a row placed further than this from the file's median is a defect

NTP_UNIX_DELTA_S = 2_208_988_800               # 1900-01-01 -> 1970-01-01
FILETIME_UNIX_DELTA = 116_444_736_000_000_000  # 1601-01-01 -> 1970, 100 ns units

_k32 = ctypes.WinDLL("kernel32")
_k32.GetSystemTimePreciseAsFileTime.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
_k32.GetSystemTimePreciseAsFileTime.restype = None
_k32.QueryPerformanceCounter.argtypes = [ctypes.POINTER(ctypes.c_int64)]
_k32.QueryPerformanceCounter.restype = ctypes.c_int
_k32.QueryPerformanceFrequency.argtypes = [ctypes.POINTER(ctypes.c_int64)]
_k32.QueryPerformanceFrequency.restype = ctypes.c_int


def _qpc_hz() -> int:
    hz = ctypes.c_int64()
    if not _k32.QueryPerformanceFrequency(ctypes.byref(hz)) or hz.value <= 0:
        raise OSError("QueryPerformanceFrequency failed")
    return hz.value


QPC_HZ = _qpc_hz()


def wall_ns() -> int:
    """System UTC in ns since 1970, 100 ns resolution (not the 1 ms tick)."""
    ft = ctypes.c_uint64()
    _k32.GetSystemTimePreciseAsFileTime(ctypes.byref(ft))
    return (ft.value - FILETIME_UNIX_DELTA) * 100


def qpc_ns() -> int:
    """QueryPerformanceCounter in ns; steady, unaffected by clock steps."""
    ticks = ctypes.c_int64()
    if not _k32.QueryPerformanceCounter(ctypes.byref(ticks)):
        raise OSError("QueryPerformanceCounter failed")
    return ticks.value * 10**9 // QPC_HZ


def to_ntp(ns: int) -> tuple[int, int]:
    sec, rem = divmod(ns, 1_000_000_000)
    return sec + NTP_UNIX_DELTA_S, (rem << 32) // 1_000_000_000


def from_ntp(sec: int, frac: int) -> int:
    return (sec - NTP_UNIX_DELTA_S) * 1_000_000_000 + ((frac * 1_000_000_000) >> 32)


@dataclass(kw_only=True)
class Sample:
    server: str
    ip: str
    round: int
    t1_ns: int
    ok: bool
    schema: str = SCHEMA
    label: str = ""
    iface: str = ""
    t4_ns: int = 0
    q1_ns: int = 0
    q4_ns: int = 0
    t2_ns: int = 0
    t3_ns: int = 0
    error: str = ""
    stratum: int = 0
    leap: int = 0
    refid: str = ""
    root_delay_s: float = 0.0
    root_disp_s: float = 0.0
    offset_s: float = 0.0   # midpoint of the causal interval, system clock: ((t2 - t1) + (t3 - t4)) / 2
    delay_s: float = 0.0    # QPC round trip less server time, (q4 - q1) - (t3 - t2): the selection key, not the width
    # The system clock and the counter cannot be read at one instant. t1_ns was read between a
    # counter read and q1_ns, wq1_ns apart; t4_ns between q4_ns and a counter read wq4_ns later.
    # So the system clock at q1 is within [t1, t1 + wq1 of clock time], and likewise at q4.
    # -1: not recorded (rows written before revision 2.2). Neither field enters the bound.
    wq1_ns: int = -1
    wq4_ns: int = -1


def client_rule_violation(period_s: float, n_servers: int) -> str | None:
    """Why a run may not start, or None. Checked before any network or file use."""
    if not math.isfinite(period_s) or period_s <= 0:
        return f"--period {period_s!r} must be a finite number above zero"
    if period_s < MIN_PERIOD_S:
        return f"--period {period_s:g} is under {MIN_PERIOD_S:g} s; NIST requires 4 s or more between queries"
    if n_servers > MAX_SERVERS:
        return f"{n_servers} servers given; at most {MAX_SERVERS} are allowed"
    return None


def build_request(t1_ns: int) -> tuple[bytes, tuple[int, int]]:
    """A client packet carrying t1 as its transmit time, and that time as (sec, frac)."""
    pkt = bytearray(48)
    pkt[0] = 0x23  # LI 0, version 4, mode 3 (client)
    origin = to_ntp(t1_ns)
    struct.pack_into("!II", pkt, 40, *origin)
    return bytes(pkt), origin


def parse_reply(data: bytes, origin: tuple[int, int], *, server: str, ip: str, rnd: int,
                t1_ns: int, t4_ns: int, q1_ns: int, q4_ns: int,
                label: str = "", iface: str = "", wq1_ns: int = -1, wq4_ns: int = -1) -> Sample:
    s = Sample(server=server, ip=ip, round=rnd, label=label, iface=iface, t1_ns=t1_ns,
               t4_ns=t4_ns, q1_ns=q1_ns, q4_ns=q4_ns, ok=False, wq1_ns=wq1_ns, wq4_ns=wq4_ns)
    if len(data) < 48:
        s.error = "short reply"
        return s
    li_vn_mode, s.stratum = data[0], data[1]
    s.leap = li_vn_mode >> 6
    root_delay, root_disp = struct.unpack_from("!ii", data, 4)   # signed 16.16: a set top bit is negative
    s.root_delay_s, s.root_disp_s = root_delay / 65536, root_disp / 65536
    s.refid = (data[12:16].rstrip(b"\0").decode("ascii", "replace")
               if s.stratum <= 1 else socket.inet_ntoa(data[12:16]))
    ts = struct.unpack_from("!8I", data, 16)  # ref, origin, receive, transmit
    if li_vn_mode & 7 != 4:
        s.error = "not a server reply"
    elif (ts[2], ts[3]) != origin:
        s.error = "origin mismatch"       # stale or spoofed reply
    elif s.stratum == 0:
        s.error = f"kiss-o'-death {s.refid}"
    elif s.stratum > 15 or s.leap == 3:
        s.error = "server unsynchronized"
    elif s.root_delay_s < 0 or s.root_disp_s < 0:
        s.error = "negative root distance"   # it would shrink the interval below the causal one
    elif (ts[6], ts[7]) == (0, 0):
        s.error = "zero transmit time"
    elif (ts[4], ts[5]) == (0, 0):
        s.error = "zero receive time"
    elif from_ntp(ts[6], ts[7]) < from_ntp(ts[4], ts[5]):
        s.error = "server timestamps out of order"
    elif (q4_ns - q1_ns) < from_ntp(ts[6], ts[7]) - from_ntp(ts[4], ts[5]):
        s.error = "negative delay"     # the server claims to have held it longer than we waited
    else:
        s.t2_ns, s.t3_ns = from_ntp(ts[4], ts[5]), from_ntp(ts[6], ts[7])
        s.ok = True
        s.offset_s = ((s.t2_ns - t1_ns) + (s.t3_ns - t4_ns)) / 2e9
        s.delay_s = ((q4_ns - q1_ns) - (s.t3_ns - s.t2_ns)) / 1e9  # QPC span: immune to clock slew
    return s


def query(server: str, ip: str, rnd: int, timeout: float, *, bind_ip: str | None = None,
          label: str = "", iface: str = "") -> Sample:
    # Stamp the attempt before anything can fail, so a failed sample is placeable
    # on the run's clock; the precise reads before send overwrite these on success.
    # Every system-clock read sits between two counter reads (qa .. q1, q4 .. qb): the width of
    # that bracket is how well the two clocks were paired, and a pause there is not a clock step.
    qa = qpc_ns()
    t1 = wall_ns()
    q1 = qpc_ns()
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        if bind_ip is not None:
            sock.bind((bind_ip, 0))
        sock.connect((ip, 123))
        qa = qpc_ns()
        t1 = wall_ns()
        pkt, origin = build_request(t1)
        q1 = qpc_ns()               # the last thing before the send, as before
        sock.send(pkt)
        data = sock.recv(512)
        q4 = qpc_ns()               # the first thing after the reply, as before
        t4 = wall_ns()
        qb = qpc_ns()
    except OSError as exc:
        return Sample(server=server, ip=ip, round=rnd, label=label, iface=iface,
                      t1_ns=t1, q1_ns=q1, ok=False, error=type(exc).__name__, wq1_ns=q1 - qa)
    finally:
        if sock is not None:
            sock.close()
    return parse_reply(data, origin, server=server, ip=ip, rnd=rnd, t1_ns=t1, t4_ns=t4,
                       q1_ns=q1, q4_ns=q4, label=label, iface=iface, wq1_ns=q1 - qa, wq4_ns=qb - q4)


_RAW_NS = ("t1_ns", "t2_ns", "t3_ns", "t4_ns", "q1_ns", "q4_ns")
_BRACKETS = ("wq1_ns", "wq4_ns")
_INTEGERS = ("round", *_RAW_NS, "stratum", "leap", *_BRACKETS)
_NUMBERS = ("root_delay_s", "root_disp_s", "offset_s", "delay_s")
_STRINGS = ("server", "ip", "schema", "label", "iface", "error", "refid")
_ALWAYS = ("server", "ip", "round", "t1_ns", "ok")            # every row: where, when, and whether it worked
_QUALITY = ("stratum", "leap", "root_delay_s", "root_disp_s")  # every successful row
_V1_MEASURED = ("offset_s", "delay_s")                          # a successful v1 row has no raw times to recompute these from
TRUNCATED = "incomplete last line"


def _row_problem(row: dict) -> str | None:
    """Why a parsed row cannot be loaded, or None. Names fields, never values.

    Nothing a run is judged on may come from a default: a row must say where and when it was
    (`_ALWAYS`), and a successful row must carry its quality fields and, for schema v1, its
    recorded offset and delay. Types are exact (an integer is not a float, a boolean is neither)
    and leap and stratum must be values a packet can hold."""
    for key in _ALWAYS:
        if key not in row:
            return f"row without {key}"
    if type(row["ok"]) is not bool:
        return "ok is not a boolean"
    for key in _STRINGS:
        if key in row and type(row[key]) is not str:
            return f"{key} is not a string"
    if not row["server"]:
        return "server is empty"
    for key in _INTEGERS:
        if key in row and type(row[key]) is not int:
            return f"{key} is not an integer"
    for key in _NUMBERS:
        if key in row and type(row[key]) not in (int, float):
            return f"{key} is not a number"
    if row["round"] < 0:
        return "round is negative"
    for key in _BRACKETS:
        if row.get(key, -1) < -1:
            return f"{key} is below -1"
    if not 0 <= row.get("leap", 0) <= 3:
        return "leap outside 0 to 3"
    if not 0 <= row.get("stratum", 0) <= 255:
        return "stratum outside 0 to 255"
    if row["ok"]:
        for key in _QUALITY + (() if row["schema"] == SCHEMA else _V1_MEASURED):
            if key not in row:
                return f"successful row without {key}"
    return None


def defects(warnings: list[str]) -> list[str]:
    """The warnings that make a run unfit to judge."""
    return [w for w in warnings if w.startswith("defect: ")]


def truncated(warnings: list[str]) -> bool:
    """True when the file ended in a line that does not parse: the write was interrupted."""
    return any(TRUNCATED in w for w in warnings)


def _replay_rejection(s: Sample) -> str | None:
    """Why capture would have rejected this successful row, or None: the same admission on replay."""
    if not 1 <= s.stratum <= 15:
        return "stratum outside 1 to 15"
    if s.leap == 3:
        return "server unsynchronized"
    if s.root_delay_s < 0 or s.root_disp_s < 0:
        return "negative root distance"
    if s.schema == SCHEMA:
        if s.t3_ns < s.t2_ns:
            return "server timestamps out of order"
        if (s.q4_ns - s.q1_ns) < (s.t3_ns - s.t2_ns):
            return "negative delay"
    elif s.delay_s < 0:
        return "negative delay"
    return None


def load_run(path: Path, data: bytes | None = None) -> tuple[list[Sample], list[str]]:
    """Read a run file. Returns (samples, warnings). With `data`, those bytes are parsed and the
    file is not read again: a caller that hashes the run hashes exactly what was judged.

    Schema v1 rows (no `schema` key) load with schema `wht/ntp-exchange-v1`; they carry no raw
    server times, so a successful one must hold its recorded `offset_s` and `delay_s`. Warnings
    starting `defect: ` (see `defects`) mean the file cannot be trusted:

    - a line that is not a JSON object (unless it is the last line and does not parse at all: a
      half-written tail, an ordinary warning that `truncated` reports), an unknown schema, two
      schemas in one file, a non-finite number;
    - a row `_row_problem` refuses: a required field missing, a value of the wrong JSON type, a
      leap or stratum no packet can hold;
    - a second row for one (server, interface, round), whether or not its time differs;
    - a successful v2 row missing a raw time, or whose stored offset_s / delay_s disagrees with
      the raw times (the recomputed value is loaded);
    - a row whose clock time (q1_ns for v2, t1_ns for v1) is more than 7 days from the median of
      the loaded rows (not loaded);
    - round numbers that do not follow the order of time.

    A successful row that capture would have rejected (stratum outside 1 to 15, leap 3, a
    negative root delay or dispersion, server times out of order, a negative delay) loads as
    failed with the warning `line N: rejected on replay: <reason>`. Defect warnings name the line
    number and never echo its content.
    """
    known = {f.name: f for f in fields(Sample)}
    text = Path(path).read_text(encoding="utf-8") if data is None else data.decode("utf-8")
    lines = [(n, line) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    last = lines[-1][0] if lines else 0
    samples: list[Sample] = []
    rows_at: list[int] = []      # the line number of each loaded sample
    warnings: list[str] = []
    schemas: set[str] = set()
    seen: dict[tuple, int] = {}  # (server, iface, round) -> t1_ns of the row holding that slot
    for n, line in lines:
        try:
            row = json.loads(line)
        except ValueError as exc:
            if n == last:
                warnings.append(f"{path}: line {n} skipped: {TRUNCATED} ({type(exc).__name__})")
            else:
                warnings.append(f"defect: line {n}: malformed line")
            continue
        if not isinstance(row, dict):
            warnings.append(f"defect: line {n}: malformed line")
            continue
        row.setdefault("schema", SCHEMA_V1)
        if row["schema"] not in (SCHEMA, SCHEMA_V1):
            warnings.append(f"defect: line {n}: unknown schema")
            continue
        schemas.add(row["schema"])
        if any(isinstance(v, float) and not math.isfinite(v) for v in row.values()):
            warnings.append(f"defect: line {n}: non-finite number")
            continue
        problem = _row_problem(row)
        if problem:
            warnings.append(f"defect: line {n}: {problem}")
            continue
        sample = Sample(**{k: v for k, v in row.items() if k in known})
        slot = (sample.server, sample.iface, sample.round)
        if slot in seen:
            what = "duplicate row" if seen[slot] == sample.t1_ns else "second row for one server, interface and round"
            warnings.append(f"defect: line {n}: {what}")
            continue
        seen[slot] = sample.t1_ns
        if sample.schema == SCHEMA and sample.ok:
            if any(getattr(sample, k) == 0 for k in _RAW_NS):
                warnings.append(f"defect: line {n}: successful row without all raw times")
                continue
        if sample.ok:
            reason = _replay_rejection(sample)
            if reason:
                sample.ok, sample.error = False, reason
                warnings.append(f"line {n}: rejected on replay: {reason}")
                samples.append(sample)
                rows_at.append(n)
                continue
        if sample.schema == SCHEMA and sample.ok:
            offset = ((sample.t2_ns - sample.t1_ns) + (sample.t3_ns - sample.t4_ns)) / 2e9
            delay = ((sample.q4_ns - sample.q1_ns) - (sample.t3_ns - sample.t2_ns)) / 1e9
            for name, stored, value in (("offset_s", row.get("offset_s"), offset), ("delay_s", row.get("delay_s"), delay)):
                if stored is not None and abs(stored - value) > 1e-6:
                    warnings.append(f"defect: line {n}: stored {name} disagrees with the raw times")
            sample.offset_s, sample.delay_s = offset, delay
        samples.append(sample)
        rows_at.append(n)
    if len(schemas) > 1:     # already unfit to judge; its two kinds of clock time are not comparable
        warnings.append("defect: both schemas present in one file")
    else:
        samples = _drop_far_times(samples, rows_at, warnings)
        placed = sorted((s for s in samples if _clock_ns(s) > 0), key=lambda s: (_clock_ns(s), s.round))
        if any(a.round > b.round for a, b in zip(placed, placed[1:])):
            warnings.append("defect: round numbers do not follow the order of time")
    return samples, warnings


def _clock_ns(s: Sample) -> int:
    """The time a row is placed by: q1_ns for schema v2, t1_ns for v1."""
    return s.q1_ns if s.schema == SCHEMA else s.t1_ns


def _drop_far_times(samples: list[Sample], rows_at: list[int], warnings: list[str]) -> list[Sample]:
    """Leave out, as a defect, every row whose clock time is more than MAX_TIME_FROM_MEDIAN_NS
    from the median of the loaded rows' clock times: one wild time would otherwise imply an
    unbounded number of windows."""
    if not samples:
        return samples
    times = sorted(_clock_ns(s) for s in samples)
    m = len(times) // 2
    median = times[m] if len(times) % 2 else (times[m - 1] + times[m]) // 2
    kept = []
    for n, s in zip(rows_at, samples):
        if abs(_clock_ns(s) - median) > MAX_TIME_FROM_MEDIAN_NS:
            warnings.append(f"defect: line {n}: time far outside the run")
        else:
            kept.append(s)
    return kept
