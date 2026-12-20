"""B10 research-only provider. An entry forecast uses the previous published rate."""

from __future__ import annotations

import ctypes as ct
from dataclasses import asdict, dataclass
from math import ceil, floor

from verification import compact as c
from .capture import Windows
from .consumer_evidence import Selected
from .model import Model, Observation, Point, SCALE

VERSION = "wht/local-provider-v1"
PATHS = ("reference", "compact")
MAX_ADJUST_NS = 5_000_000


def view(row: Observation, choice: c.Choice) -> Selected:
    """Keep the actual first start for v1's overlap check."""
    i, first, a, b, w = choice
    if not (
        all(type(x) is int for x in choice)
        and 0 <= i < 7
        and 0 <= first <= a <= b <= row.begin
        and 0 <= w < 2**64
        and (i != 0 or first == a)
    ):
        raise ValueError("invalid selected read")
    return Selected(
        row.slot,
        ((first, b, w),),
        row.begin,
        row.available,
        row.adjusted,
        row.nominal,
        row.disabled,
        row.power,
        row.unbiased,
        row.error,
        row.cpu_permille,
        a,
    )


def residual(a: Observation, b: Observation) -> dict[str, int]:
    """Conditional one-step check. A new adjustment cannot change this prediction."""
    rate = a.ratio
    center = (b.best[2] - a.best[2]) * SCALE - rate * ((b.q2 - a.q2) * (SCALE // 2))
    half = rate * (a.half_fs + b.half_fs)
    padded = half + (rate + 1) * 200 * SCALE
    return dict(
        center_fs=round(center),
        low_fs=floor(center - half),
        high_fs=ceil(center + half),
        padded_low_fs=floor(center - padded),
        padded_high_fs=ceil(center + padded),
    )


class State:
    """Push once, stamp the outer return, then allow the next forecast."""

    def __init__(self) -> None:
        self.model = Model()
        self.prior: Observation | None = None
        self.point: Point | None = None
        self.ready: int | None = None

    def predict(self, slot: int, event: int) -> int | None:
        p = self.prior
        if (
            p is None
            or self.point is None
            or self.ready is None
            or self.point.state == "invalid"
            or slot != p.slot + 1
            or not self.ready <= event < self.point.expiry_ns
            or p.available - p.begin > MAX_ADJUST_NS
        ):
            return None
        return p.best[2] * SCALE + round(p.ratio * ((2 * event - p.q2) * (SCALE // 2)))

    def push(self, row: Observation) -> Point:
        if self.point is not None and self.ready is None:
            raise ValueError("unacknowledged model return")
        point = self.model.push(row)
        self.prior = row
        self.point = point
        self.ready = None
        return point

    def returned(self, at: int) -> None:
        if (
            self.point is None
            or self.ready is not None
            or type(at) is not int
            or at < self.point.available_ns
        ):
            raise ValueError("inverted or repeated publication")
        self.ready = at


@dataclass(frozen=True)
class Update:
    entry: int
    forecast_fs: int | None
    forecast_ready: int
    choice: c.Choice
    row: Observation
    point: Point


def restore(data: dict) -> Observation:
    reads = tuple(c.expand(data["raw"], 0))
    row = Observation(
        data["slot"],
        reads,
        data["begin"],
        data["available"],
        data["adjusted"],
        data["nominal"],
        data["disabled"],
        data["power"],
        data["unbiased"],
        data["error"],
        data["cpu_permille"],
    )
    row.validate()
    return row


class Live:
    """Single consumer. Complete the deferred audit before the next acquisition."""

    def __init__(self, path: str, native: c.Compact):
        if path not in PATHS:
            raise ValueError("unknown provider")
        native.check()
        self.path = path
        self.native = native
        self.clock = Windows()
        c.check_hz(self.clock.hz)
        self.state = State()
        self.raw = (ct.c_uint64 * 27)()
        self.out = (ct.c_uint64 * 5)()
        self.pending: Update | None = None

    def _compact(self, slot: int) -> tuple[Observation, c.Choice]:
        w = self.clock
        adj, nom, off, awake = ct.c_uint64(), ct.c_uint64(), ct.c_int(), ct.c_uint64()
        power = w.power() or "unknown"
        self.native.check()
        if self.native.loop(0, self.raw, 27, self.out, 5, c.HZ, 1) != 1:
            raise OSError("B10 native read failed")
        begin = w.now()
        ok = w._adjust(ct.byref(adj), ct.byref(nom), ct.byref(off))
        available = w.now()
        error = 0 if ok else (ct.get_last_error() or 1)
        w._awake(ct.byref(awake))
        choice = self.out[0], self.out[1], self.out[2], self.out[3], self.out[4]
        meta = Observation(
            slot,
            (),
            begin,
            available,
            adj.value,
            nom.value,
            bool(off.value),
            power,
            awake.value * 100,
            error,
            w._utilization(),
        )
        return view(meta, choice), choice

    def read(self, slot: int, entry: int) -> Update:
        if self.pending is not None:
            raise ValueError("unread audit buffer")
        estimate = self.state.predict(slot, entry)
        issued = self.clock.now()
        if self.path == "reference":
            row = self.clock.sample(slot, 7)
            choice = c.choose(list(row.reads))
        else:
            row, choice = self._compact(slot)
        self.pending = Update(
            entry, estimate, issued, choice, row, self.state.push(row)
        )
        return self.pending

    def audit(self, result: Update, ready: int) -> dict:
        if self.pending is not result or self.state.ready != ready:
            raise ValueError("wrong publication")
        raw = (
            c.recover(list(result.row.reads))
            if self.path == "reference"
            else [self.raw[i : i + 3] for i in range(0, 21, 3)]
        )
        triples = c.expand(raw, 0)
        if not (
            result.entry <= result.forecast_ready <= triples[0][0]
            and triples[-1][1] <= result.row.begin
            and c.choose(triples) == result.choice
        ):
            raise ValueError("provider raw decision or order")
        data = asdict(result.row)
        data.pop("reads")
        data.pop("selected_start", None)
        data.update(
            path=self.path,
            raw=raw,
            choice=list(result.choice),
            entry=result.entry,
            forecast_fs=result.forecast_fs,
            forecast_ready=result.forecast_ready,
            point=asdict(result.point),
            ready=ready,
        )
        data["audit"] = self.clock.now()
        if data["audit"] < ready:
            raise ValueError("reversed audit")
        self.pending = None
        return data
