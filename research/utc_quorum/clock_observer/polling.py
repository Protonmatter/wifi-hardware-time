"""B4 causal rate-query policy. All public times are QPC nanoseconds."""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import NS

MS = 1_000_000
POLICIES = ("base", "ms50", "ms20", "ms10", "ms5", "adaptive")
MARGIN = MS // 2
PERIODS = {"ms50": 50, "ms20": 20, "ms10": 10, "ms5": 5}


@dataclass
class Schedule:
    policy: str
    previous: tuple[int, int] | None = field(default=None, init=False)
    last: int | None = field(default=None, init=False)
    origin: int | None = field(default=None, init=False)
    due: int | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        if self.policy not in POLICIES:
            raise ValueError("unrecognized cadence")

    def observe(self, when: int, nominal: int, adjusted: int, valid: bool = True) -> None:
        """A value can only change a future deadline after it is available."""
        if type(when) is not int or when < 0 or (self.last is not None and when < self.last):
            raise ValueError("availability reversed")
        if type(nominal) is not int or type(adjusted) is not int or type(valid) is not bool:
            raise ValueError("invalid query fields")
        self.last = when
        if self.policy == "base":
            return
        if self.policy in PERIODS:
            self.due = when + PERIODS[self.policy] * MS
            return
        if not valid or nominal <= 0 or adjusted <= 0:
            self.origin = None
            self.previous = None
        else:
            prev = self.previous
            if prev is not None and prev[0] * adjusted != nominal * prev[1]:
                self.origin = when
            self.previous = nominal, adjusted
        self.due = when + 50 * MS
        if self.origin is None:
            return
        for k in range(1, 5):
            center = self.origin + k * NS
            if when < center - 80 * MS:
                self.due = min(self.due, center - 80 * MS)
                return
            if when <= center + 40 * MS:
                self.due = when + 5 * MS
                return
        self.origin = None

    def target(self, wall: int) -> int:
        if self.due is not None and self.due < wall - MARGIN:
            return self.due
        return wall
