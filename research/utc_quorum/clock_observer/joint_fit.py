"""B14.12A. Pure two-counter inference in scaled integer picoseconds."""

from __future__ import annotations

from dataclasses import dataclass
from math import lcm

from .clock_closure import number
from .current_projection import TICK, US, floor_sum
from .station_handoff import require

PPM = 1_000_000
# Only needed for initially absent edges. A uint64 counter times a duration
# times the largest common denominator is under 2**128 in this domain.
INF = 1 << 240
Skew = tuple[int, int] | None


@dataclass(frozen=True)
class Policy:
    rate: int = 200  # symmetric TSF ppm about nominal
    skew_ns: Skew = (0, 0)  # SoC instant minus TSF instant
    soc_ps: tuple[int, int] = (1_000_037, 1_000_039)  # host ps per SoC unit

    def __post_init__(self) -> None:
        require(number(self.rate) and self.rate <= 10_000, "TSF prior")
        s = self.skew_ns
        require(
            s is None
            or (
                type(s) is tuple
                and len(s) == 2
                and all(type(x) is int for x in s)
                and -(10**9) <= s[0] <= s[1] <= 10**9
            ),
            "signed skew",
        )
        a = self.soc_ps
        require(
            type(a) is tuple
            and len(a) == 2
            and all(number(v) for v in a)
            and 1 <= a[0] <= a[1] <= 2 * US,
            "SoC conversion",
        )


@dataclass(frozen=True)
class Point:
    """Closed QPC bracket. hi already includes the extra upper tick."""

    lo: int
    hi: int
    tsf: int
    soc: int

    def __post_init__(self) -> None:
        require(
            all(number(x) for x in (self.lo, self.hi, self.tsf, self.soc))
            and self.lo <= self.hi,
            "capture",
        )


@dataclass(frozen=True)
class Envelope:
    """The two endpoints at the query tick are in ps times scale."""

    lo: int
    hi: int
    scale: int
    growth: int  # radius growth per tick, same scale

    def __post_init__(self) -> None:
        require(
            all(type(x) is int for x in (self.lo, self.hi, self.scale, self.growth))
            and self.lo <= self.hi
            and self.scale > 0
            and 0 <= self.growth < TICK * self.scale,
            "projected bounds",
        )

    def below(self, cap: int, n: int) -> int:
        # Strict comparison even at equality or zero growth.
        margin = cap - (self.hi - self.lo)
        if margin <= 0:
            return 0
        return n if not self.growth else min(n, 1 + (margin - 1) // (2 * self.growth))

    def counts(self, limit: int, n: int) -> tuple[int, int, int]:
        require(number(limit) and limit > 0 and number(n), "coverage")
        unit = US * self.scale
        cap = 2 * limit * unit
        mid = self.below(cap, n)
        guard = self.below(cap - unit, n)
        slow = TICK * self.scale - self.growth
        fast = TICK * self.scale + self.growth
        strip = mid - guard
        # On this strip at most one whole-us point lies strictly between
        # the two inward-shifted endpoints. Its presence can flicker.
        whole = guard + strip * (2 * limit - 1)
        whole -= floor_sum(strip, unit, -slow, -self.lo - guard * slow)
        whole -= floor_sum(strip, unit, fast, self.hi + guard * fast)
        if not guard <= whole <= mid:
            raise ArithmeticError("publication rounding")
        return mid, whole, guard


class Fit:
    """Project all earlier pairs onto the four extrema and host origin.

    d[i][j] bounds F_j - E_i, where E_0=F_0=0. The other E's are
    maxima of t-a*C and F's are minima of t-b*C. Only these nine
    directed distances can lie on a path through the old constraints.
    """

    def __init__(self, policy: Policy, *, centers: bool = False):
        require(isinstance(policy, Policy) and type(centers) is bool, "model")
        r = policy.rate
        self.rate = r
        self.centers = centers
        d = self.denom = lcm(PPM - r, PPM + r)
        self.tick = TICK * d
        self.a = (US * PPM * d // (PPM + r), policy.soc_ps[0] * d)
        self.b = (US * PPM * d // (PPM - r), policy.soc_ps[1] * d)
        self.slack = (0, 0) if centers else (26, 1)
        s = policy.skew_ns
        self.xy = INF if s is None else s[1] * 1000 * d
        self.yx = INF if s is None else -s[0] * 1000 * d
        self.last: Point | None = None
        self.failed = False
        self.dist = [[0, INF, INF], [INF, INF, INF], [INF, INF, INF]]

    def advance(self, p: Point) -> bool:
        """Add one observed pair. A conflict latches until a new fit is made."""
        require(not self.failed, "infeasible prefix")
        self.failed = True
        prev = self.last
        require(
            isinstance(p, Point)
            and (
                prev is None
                or (prev.hi < p.lo and prev.tsf < p.tsf and prev.soc < p.soc)
            ),
            "overlap, reset or ambiguous order",
        )
        low = -p.lo * self.tick
        high = p.hi * self.tick
        word = (p.tsf, p.soc)
        e = (self.a[0] * word[0], self.a[1] * word[1])
        f = (-self.b[0] * word[0], -self.b[1] * word[1])
        # New instant -> old E, and old F -> new instant.
        back = (self.a[0] * self.slack[0] - e[0], self.a[1] * self.slack[1] - e[1])
        forward = (self.b[0] * self.slack[0] - f[0], self.b[1] * self.slack[1] - f[1])
        old = self.dist
        # Rows 3,4 are the new TSF and SoC instants. First enter and
        # leave the *old* graph. New extrema are terminal ports only.
        m = [row[:] for row in old]
        for i in range(2):
            m.append([min(low + old[0][j], back[i] + old[i + 1][j]) for j in range(3)])
        for row in m:
            row.extend(
                (
                    min(row[0] + high, row[1] + forward[0]),
                    min(row[0] + high, row[2] + forward[1]),
                )
            )
        for i in range(2):
            m[i + 1][i + 3] = min(m[i + 1][i + 3], e[i])
            m[i + 3][i + 1] = min(m[i + 3][i + 1], f[i])
        m[3][4] = min(m[3][4], self.xy)
        m[4][3] = min(m[4][3], self.yx)
        if m[3][3] < 0 or m[4][4] < 0 or m[3][4] + m[4][3] < 0:
            return False
        # Only the two new instants can be internal vertices here.
        for k in (3, 4):
            via = m[k]
            via[k] = 0
            for row in m:
                step = row[k]
                for j in range(5):
                    cost = step + via[j]
                    if cost < row[j]:
                        row[j] = cost
        if m[0][0] < 0:
            return False
        self.dist = [row[:3] for row in m[:3]]
        self.last = p
        self.failed = False
        return True

    def bound(self, q: int) -> Envelope:
        require(
            not self.failed
            and self.last is not None
            and number(q)
            and self.last.hi <= q,
            "unavailable prefix",
        )
        t = q * self.tick
        scale = self.denom * PPM
        low, high = (US // 2, US // 2) if self.centers else (-25 * US, 26 * US)
        return Envelope(
            (t - self.dist[0][1]) * (PPM - self.rate) + low * scale,
            (t + self.dist[1][0]) * (PPM + self.rate) + high * scale,
            scale,
            TICK * self.denom * self.rate,
        )
