"""B7 passive Windows status. A reported AC flag cannot identify connector state."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
import ctypes as ct
from dataclasses import dataclass
from typing import Sequence

from .model import NS

PERIOD = NS // 4
MAX_SPAN = 25_000_000
MAX_GAP = NS // 2
MASK = (1 << 32) - 1


class PowerState(ct.Structure):
    """SYSTEM_BATTERY_STATE from winnt.h. Explicit byte fields, 32-bit DWORDs."""

    _fields_ = [
        ("online", ct.c_ubyte),
        ("present", ct.c_ubyte),
        ("charging", ct.c_ubyte),
        ("discharging", ct.c_ubyte),
        ("reserved", ct.c_ubyte * 3),
        ("tag", ct.c_ubyte),
        ("capacity", ct.c_uint32),
        ("remaining", ct.c_uint32),
        ("rate", ct.c_uint32),
        ("estimated", ct.c_uint32),
        ("alert1", ct.c_uint32),
        ("alert2", ct.c_uint32),
    ]


def rate_mw(bits: int | None) -> int | None:
    if bits is None:
        return None
    if type(bits) is not int or not 0 <= bits <= MASK:
        raise ValueError("invalid rate bits")
    if bits == 1 << 31:
        return None
    return bits if bits < 1 << 31 else bits - 2**32


@dataclass(frozen=True)
class Reading:
    slot: int
    begin: int
    status_end: int
    error: int
    line: int | None
    flags: int | None
    percent: int | None
    saver: int | None
    battery_begin: int
    battery_end: int
    ntstatus: int
    online: int | None
    present: int | None
    charging: int | None
    discharging: int | None
    capacity: int | None
    remaining: int | None
    rate: int | None

    def validate(self) -> None:
        nums = (
            self.slot,
            self.begin,
            self.status_end,
            self.battery_begin,
            self.battery_end,
            self.error,
            self.ntstatus,
        )
        if (
            any(type(v) is not int or not 0 <= v < 2**64 for v in nums)
            or not self.begin
            <= self.status_end
            <= self.battery_begin
            <= self.battery_end
            or max(self.error, self.ntstatus) > MASK
        ):
            raise ValueError("invalid status timing")
        for error, fields, maximum in (
            (self.error, (self.line, self.flags, self.percent, self.saver), 255),
            (
                self.ntstatus,
                (self.online, self.present, self.charging, self.discharging),
                1,
            ),
            (self.ntstatus, (self.capacity, self.remaining, self.rate), MASK),
        ):
            if error:
                if any(v is not None for v in fields):
                    raise ValueError("values on failed power call")
            elif any(type(v) is not int or not 0 <= v <= maximum for v in fields):
                raise ValueError("power field out of range")
        if not self.error and (
            self.line not in (0, 1, 255)
            or (self.percent is not None and 100 < self.percent < 255)
        ):
            raise ValueError("power enumeration")

    def state(self) -> tuple | None:
        if (
            self.error
            or self.ntstatus
            or self.line not in (0, 1)
            or self.flags == 255
            or self.saver not in (0, 1)
            or self.line != self.online
            or self.charging
            and self.discharging
            or self.status_end - self.begin > MAX_SPAN
            or self.battery_end - self.battery_begin > MAX_SPAN
            or self.battery_end - self.begin > MAX_GAP
        ):
            return None
        return (
            self.line,
            self.flags,
            self.saver,
            self.present,
            self.charging,
            self.discharging,
        )


class Reader:
    """Only GetSystemPowerStatus and the read-only SystemBatteryState level."""

    def __init__(self) -> None:
        from utc_quorum.conditions import _PowerStatus
        from utc_quorum.exchange import qpc_ns, QPC_HZ

        self.now = qpc_ns
        self.hz = QPC_HZ
        self._type = _PowerStatus
        if ct.sizeof(_PowerStatus) != 12 or ct.sizeof(PowerState) != 32:
            raise OSError("unexpected power ABI")
        self._line = ct.WinDLL("kernel32", use_last_error=True).GetSystemPowerStatus
        self._line.argtypes = [ct.POINTER(_PowerStatus)]
        self._line.restype = ct.c_int
        self._state = ct.WinDLL("powrprof").CallNtPowerInformation
        self._state.argtypes = [
            ct.c_int,
            ct.c_void_p,
            ct.c_uint32,
            ct.POINTER(PowerState),
            ct.c_uint32,
        ]
        self._state.restype = ct.c_uint32

    def sample(self, slot: int) -> Reading:
        a, b = self._type(), PowerState()
        q0 = self.now()
        success = self._line(ct.byref(a))
        err = 0 if success else (ct.get_last_error() or 1)
        q1 = self.now()
        q2 = self.now()
        status = self._state(5, None, 0, ct.byref(b), ct.sizeof(b))
        q3 = self.now()
        row = Reading(
            slot,
            q0,
            q1,
            err,
            a.ACLineStatus if success else None,
            a.BatteryFlag if success else None,
            a.BatteryLifePercent if success else None,
            a.SystemStatusFlag if success else None,
            q2,
            q3,
            status,
            b.online if not status else None,
            b.present if not status else None,
            b.charging if not status else None,
            b.discharging if not status else None,
            b.capacity if not status else None,
            b.remaining if not status else None,
            b.rate if not status else None,
        )
        row.validate()
        return row


def contiguous(a: Reading, b: Reading) -> bool:
    return b.slot == a.slot + 1 and b.battery_end - a.battery_end <= MAX_GAP


def epochs(rows: Sequence[Reading]) -> list[int]:
    result = []
    epoch = 0
    prev = None
    for r in rows:
        r.validate()
        if prev and (r.slot <= prev.slot or r.begin < prev.battery_end):
            raise ValueError("power samples out of order")
        if r.state() is None:
            result.append(0)
        else:
            if prev is None or not contiguous(prev, r) or prev.state() != r.state():
                epoch += 1
            result.append(epoch)
        prev = r
    return result


def coverage(
    rows: Sequence[Reading], labels: Sequence[int], start: int, stop: int
) -> bool:
    """Use a finished observation on the left and a new call on the right."""
    i = bisect_right(rows, start, key=lambda r: r.battery_end) - 1
    j = bisect_left(rows, stop, key=lambda r: r.begin)
    return (
        start <= stop
        and 0 <= i <= j < len(rows)
        and labels[i] > 0
        and labels[i] == labels[j]
        and rows[i].line == 1
        and start - rows[i].battery_end <= MAX_GAP
        and rows[j].begin - stop <= MAX_GAP
    )


def summary(rows: Sequence[Reading]) -> dict:
    labels = epochs(rows)
    transitions = []
    stale = 0
    for a, b in zip(rows, rows[1:]):
        if not contiguous(a, b):
            stale += 1
        elif a.state() is not None and b.state() is not None and a.state() != b.state():
            transitions.append(
                dict(
                    from_slot=a.slot,
                    to_slot=b.slot,
                    width_ns=b.battery_end - a.begin,
                    line_changed=a.line != b.line,
                )
            )
    values = [v for r in rows if r.present == 1 and (v := rate_mw(r.rate)) is not None]
    return dict(
        samples=len(rows),
        epochs=max(labels, default=0),
        invalid=labels.count(0),
        stale=stale,
        changes=len(transitions),
        line_changes=sum(x["line_changed"] for x in transitions),
        transitions=transitions,
        reported_ac=sum(r.line == 1 for r in rows),
        reported_battery=sum(r.line == 0 for r in rows),
        flags=dict(Counter(str(r.flags) for r in rows)),
        percent=dict(Counter(str(r.percent) for r in rows)),
        charging=sum(r.charging == 1 for r in rows),
        discharging=sum(r.discharging == 1 for r in rows),
        disagreements=sum(
            r.line in (0, 1) and r.online in (0, 1) and r.line != r.online for r in rows
        ),
        rate_samples=len(values),
        min_rate_mw=min(values, default=None),
        max_rate_mw=max(values, default=None),
        peak_line_ns=max((r.status_end - r.begin for r in rows), default=None),
        peak_battery_ns=max(
            (r.battery_end - r.battery_begin for r in rows), default=None
        ),
    )
