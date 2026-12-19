"""Immutable, single-producer B11 local wall forecasts. No UTC discipline."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import threading
from typing import cast

from verification.native_lookup import Native
from .model import Observation, Point, SCALE
from .provider import MAX_ADJUST_NS, State

VERSION = "wht/snapshot-v1"
PATHS = ("python", "native")


@dataclass(frozen=True)
class Snapshot:
    identity: str
    generation: int
    prior: Observation
    point: Point
    ready: int


class Board:
    """Nonblocking reads. A retained immutable object outlives any replacement."""

    def __init__(self, identity: str):
        self.identity = identity
        self.lock = threading.Lock()
        self.current: Snapshot | None = None
        self.visible = 0
        self.last = -1
        self.closed = False

    def revoke(self) -> None:
        with self.lock:
            self.closed = True
            self.current = None

    def publish(self, row: Observation, point: Point, now: Callable[[], int]) -> int:
        with self.lock:
            if self.closed or row.slot <= self.last or point.slot != row.slot:
                raise ValueError("invalid publication identity")
            timestamp = now()
            if timestamp < row.available:
                raise ValueError("publication predates adjustment")
            self.last = row.slot
            self.current = Snapshot(self.identity, row.slot + 1, row, point, timestamp)
            self.visible = now()
            if self.visible < timestamp:
                self.current = None
                raise ValueError("publication clock reversed")
            return self.visible

    def acquire(
        self, identity: str, slot: int, event: int
    ) -> tuple[Snapshot | None, str]:
        if not self.lock.acquire(False):
            return None, "busy"
        try:
            s = self.current
            if s is None:
                return None, "unavailable"
            if s.identity != identity or s.prior.slot != slot:
                return None, "generation"
            if self.visible > event:
                return None, "unpublished"
            if (
                s.point.state != "tracking"
                or s.prior.available - s.prior.begin > MAX_ADJUST_NS
            ):
                return None, "invalid"
            if event >= s.point.expiry_ns:
                return None, "expired"
            return s, "ok"
        finally:
            self.lock.release()

    def finish(self, s: Snapshot, at: int) -> str:
        if not self.lock.acquire(False):
            return "busy"
        try:
            if self.current is not s:
                return "replaced"
            return "expired" if at >= s.point.expiry_ns else "ok"
        finally:
            self.lock.release()


def python_value(s: Snapshot, event: int) -> int:
    # Run the real unmodified B10 method on the three immutable fields
    # it reads. Never share the writer's mutable model with the consumer.
    value = State.predict(cast(State, s), s.prior.slot + 1, event)
    if value is None:
        raise ValueError("unusable Python forecast")
    return value


def lookup(
    board: Board,
    identity: str,
    slot: int,
    event: int,
    path: str,
    native: Native,
    now: Callable[[], int],
) -> dict:
    """Both paths include state access, conversion and validation before use."""
    if path not in PATHS:
        raise ValueError("unknown lookup")
    start = now()
    snap, state = board.acquire(identity, slot, event)
    checked = None
    value = None
    generation = None
    if snap is not None:
        generation = snap.generation
        if path == "native":
            r = snap.prior
            a, b, w = r.best
            value = w * SCALE + native.project(event, a, b, r.nominal, r.adjusted)
        else:
            value = python_value(snap, event)
        checked = now()
        state = board.finish(snap, checked)
    ready = now()
    if snap is not None and state == "ok" and ready >= snap.point.expiry_ns:
        state = "expired"
    if not event <= start <= ready:
        raise ValueError("lookup reversal")
    return dict(
        path=path,
        start=start,
        ready=ready,
        checked=checked,
        generation=generation,
        state=state,
        wall_fs=value if state == "ok" else None,
    )
