"""Terminal station decisions, conditional on the existing archive screen."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
import math

from .inverse import Epoch, Event, Result, immediate, settled
from .station import Tsf

NS = 1_000_000_000


@dataclass(frozen=True)
class Decision:
    state: str
    at: int
    interval: Result | None = None


class Pending:
    """Feed all adjacent arrivals at a tick before processing its timeout."""

    def __init__(
        self, hz: int, first: int, event: Event, deadline_ms: int, wait_ms: int
    ):
        if not (
            type(deadline_ms) is type(wait_ms) is int
            and 0 <= wait_ms <= deadline_ms <= 3000
            and deadline_ms > 0
        ):
            raise ValueError("invalid age or wait")
        self.epoch = Epoch(hz, first, 2**64 - 1)
        if event.receipt < first:
            raise ValueError("early receipt")
        self.event = event
        self.last = event.receipt - 1
        self.timeout = event.receipt + wait_ms * hz // 1000
        self.deadline_ns = deadline_ms * 1_000_000
        self.supports: dict[int, Tsf] = {}
        self.terminal: Decision | None = None

    def tick(
        self, at: int, arrivals: tuple[Tsf, ...] = (), *, stop: bool = False
    ) -> Decision | None:
        if self.terminal is not None:
            return self.terminal
        if type(at) is not int or at <= self.last:
            raise ValueError("nonmonotone receipt batch")
        if at > self.timeout:
            self.terminal = Decision("timeout", self.timeout)
            return self.terminal
        e = self.event
        previous = e.sequence - 1
        following = e.sequence + int(not e.synthetic)
        for s in arrivals:
            if (
                s.sequence not in (previous, following)
                or s.sequence in self.supports
                or max(s.available_qpc, e.receipt) != at
            ):
                raise ValueError("wrong support sequence, duplicate or arrival")
            self.supports[s.sequence] = s
        self.last = at
        a, b = self.supports.get(previous), self.supports.get(following)
        if a is not None:
            # A late predecessor cannot be backdated to event receipt.
            guess = immediate(self.epoch, replace(e, receipt=at), a)
            if (b is None or at == e.receipt) and self.accept(guess, at):
                self.terminal = Decision(
                    "immediate" if at == e.receipt else "delayed_prior", at, guess
                )
            elif b is not None:
                result = settled(self.epoch, e, a, b)
                if self.accept(result, at):
                    self.terminal = Decision("settled", at, result)
        if self.terminal is None and (stop or at == self.timeout):
            self.terminal = Decision(
                "stream_end" if stop and at < self.timeout else "timeout", at
            )
        return self.terminal

    def accept(self, result: Result, at: int) -> bool:
        if result.state != "available" or result.lo > self.event.receipt:
            return False
        radius, _, _ = result.metrics(self.epoch.hz)
        age = math.ceil((at - result.lo) * NS / self.epoch.hz)
        return radius <= 300_000 and age <= self.deadline_ns


def run(
    clock: Epoch,
    event: Event,
    neighbors: tuple[Tsf, ...],
    deadline_ms: int,
    wait_ms: int,
) -> Decision:
    """Offline event driver. The policy learns a stop only when it occurs."""
    state = Pending(clock.hz, clock.first, event, deadline_ms, wait_ms)
    if event.receipt > clock.end:
        return Decision("outside", event.receipt)
    batches: dict[int, list[Tsf]] = {
        event.receipt: [],
        state.timeout: [],
        clock.end: [],
    }
    for sample in neighbors:
        batches.setdefault(max(event.receipt, sample.available_qpc), []).append(sample)
    for tick in sorted(batches):
        value = state.tick(tick, tuple(batches[tick]), stop=tick == clock.end)
        if value:
            return value
    raise ValueError("no terminal decision")


def wait_ns(result: Decision, e: Event, hz: int) -> int:
    return math.ceil(Fraction((result.at - e.receipt) * NS, hz))
