"""Deterministic virtual evidence. It is never a physical time input."""

from __future__ import annotations

from fractions import Fraction as F
from clock_observer.application import Exchange, NS

ROSTER = {f"op{i}.example": f"192.0.2.{i+1}" for i in range(4)}
INTERVAL = 5 * NS
WARM = 32


def truth(q: int, ppm: int = 20) -> int:
    return 1_800_000_000 * NS + q + round(F(q * ppm, 1_000_000))


def packets(
    index: int, cut: int, ppm: int = 20, bias: int = 0, delay: int = 200_000
) -> tuple[Exchange, ...]:
    rows = []
    for i, (host, ip) in enumerate(ROSTER.items()):
        q4 = cut - (3 - i) * (delay + 50_000_000)
        q1 = q4 - delay
        remote = truth((q1 + q4) // 2, ppm) + bias
        rows.append(Exchange(host, ip, q1, q4, remote, remote, 21000, q4))
    return tuple(rows)
