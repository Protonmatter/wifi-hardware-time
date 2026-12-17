"""Being a good client: per-destination spacing, collision-safe run ids, argument checks.

Spacing is measured per resolved address from a mark taken after each query has
returned, so the mark is never earlier than the moment the packet left: the next
packet leaves at least the spacing after the previous one, however long the query
spent before sending, and however a round was reordered. An address can be given
a longer spacing than the default (a NIST host: 256 s) and never a shorter one.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

from .quorum import operator

NIST_POLL_S = 256.0   # NIST asks clients to poll no faster than this, besides its 4 s hard limit; enforced


class Pacer:
    def __init__(self, min_spacing_s: float = 4.0, clock=time.monotonic, sleep=time.sleep):
        self.min_spacing_s = min_spacing_s
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}
        self._spacing: dict[str, float] = {}

    def require(self, address: str, spacing_s: float) -> None:
        """Keep at least `spacing_s` between queries to `address`. It can only lengthen: a later,
        smaller requirement changes nothing, and nothing shortens the default."""
        self._spacing[address] = max(self._spacing.get(address, 0.0), spacing_s)

    def spacing_for(self, address: str) -> float:
        """The spacing kept for `address`: its own when that is longer than the default."""
        return max(self.min_spacing_s, self._spacing.get(address, 0.0))

    def wait(self, address: str) -> float:
        """Sleep until `spacing_for(address)` after the last mark for `address`; return the
        time slept. Call `sent` once the query has returned."""
        slept = 0.0
        last = self._last.get(address)
        if last is not None:
            while True:
                remaining = last + self.spacing_for(address) - self._clock()
                if remaining <= 0:
                    break
                self._sleep(remaining)
                slept += remaining
        return slept

    def sent(self, address: str) -> None:
        """Mark `address` as queried no later than now. Called after the query returns, so the
        mark is at or after the real send and the next gap can only be longer than asked."""
        self._last[address] = self._clock()


def reserve_run(runs_dir: Path, stamp: str) -> str:
    """Create `<id>.jsonl` exclusively and return the id: `stamp`, else `stamp-2`, `stamp-3`, ..."""
    runs_dir = Path(runs_dir)
    n = 1
    while True:
        run_id = stamp if n == 1 else f"{stamp}-{n}"
        try:
            with open(runs_dir / f"{run_id}.jsonl", "xb"):
                return run_id
        except FileExistsError:
            n += 1


def argument_problem(*, period: float, timeout: float, prewake_ms: float, rounds: int) -> str | None:
    """Why a run may not start, as one line, or None. Checked before any DNS lookup or file creation."""
    for name, value in (("period", period), ("timeout", timeout)):
        if not math.isfinite(value) or value <= 0:
            return f"--{name} {value!r} must be a finite number above zero"
    if not math.isfinite(prewake_ms) or prewake_ms < 0:
        return f"--prewake-ms {prewake_ms!r} must be a finite number, zero or more"
    if rounds < 1:
        return f"--rounds {rounds!r} must be 1 or more"
    return None


def nist_refusal(names: list[str], period_s: float) -> str | None:
    """The one-line refusal when a NIST host would be polled faster than NIST's requested once
    per 256 s (the first such name is named), else None. There is no override (spec decision D7)."""
    if period_s >= NIST_POLL_S:
        return None
    for name in names:
        if operator(name) == "nist.gov":
            return (f"refused: NIST asks clients to poll no faster than once per {NIST_POLL_S:g} s; "
                    f"{name} would be polled every {period_s:g} s (spec decision D7)")
    return None
