"""Independent QPC application clock. No Windows wall, adjustment or witness inputs."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from fractions import Fraction as F
import re
import threading

from utc_quorum.estimate import endpoint, host_key, operator, smeared, ADDRESS_OPERATOR
from utc_quorum.quorum import region

VERSION = "wht/application-clock-v1"
NS = 1_000_000_000
CAP = 400_000
PPM = 100
MAX_RATE = F(PPM, 1_000_000)
U64 = 2**64 - 1
HISTORY = 10
Piece = tuple[int, int]


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def number(x: object) -> bool:
    return type(x) is int and 0 <= x <= U64


@dataclass(frozen=True)
class Domain:
    session: str
    boot: str
    epoch: int
    hz: int
    kind: str

    def __post_init__(self) -> None:
        require(
            all(
                type(v) is str and 0 < len(v.strip()) <= 128
                for v in (self.session, self.boot)
            )
            and number(self.hz)
            and self.hz >= 1_100_000
            and number(self.epoch)
            and self.epoch > 0
            and self.kind in ("synthetic", "archive", "external"),
            "invalid clock domain",
        )


@dataclass(frozen=True)
class Exchange:
    host: str
    address: str
    q1: int
    q4: int
    t2: int
    t3: int
    allowance: int
    available: int
    stratum: int = 1
    leap: int = 0
    ok: bool = True

    def validate(self, cut: int) -> None:
        require(
            all(
                number(v)
                for v in (
                    self.q1,
                    self.q4,
                    self.t2,
                    self.t3,
                    self.allowance,
                    self.available,
                    self.stratum,
                    self.leap,
                )
            )
            and type(self.ok) is bool
            and 0 < self.q1 <= self.q4 <= self.available <= cut
            and self.stratum <= 16
            and self.leap <= 3,
            "invalid observation or availability",
        )
        if self.ok:
            require(
                0 < self.t2 <= self.t3
                and self.q4 - self.q1 >= self.t3 - self.t2
                and self.allowance >= 1000
                and 1 <= self.stratum <= 15
                and self.leap == 0,
                "unsupported protocol or leap state",
            )

    @property
    def midpoint(self) -> int:
        return (self.q1 + self.q4) // 2

    @property
    def offset(self) -> int:
        return (self.t2 + self.t3) // 2 - self.midpoint

    def endpoints(self, at: int) -> Piece:
        require(number(at) and self.ok and at >= self.available, "early observation")
        return self.t3 - self.q4 - self.allowance - growth(
            at - self.q4
        ), self.t2 - self.q1 + self.allowance + growth(at - self.q1)


def growth(age: int) -> int:
    require(number(age), "negative or non-integer age")
    return (age * PPM + 999999) // 1_000_000


def guard(radius: int, rate: F, age: int) -> int:
    return (
        radius
        + growth(age)
        + (abs(rate.numerator) * age + rate.denominator - 1) // rate.denominator
    )


def lifetime(radius: int, rate: F) -> int:
    """First invalid ns for monotone envelope; the ceiling steps are independent."""
    require(
        number(radius) and isinstance(rate, F) and abs(rate) <= MAX_RATE,
        "invalid guard",
    )
    if radius > CAP:
        return 0
    left, right = 0, 4 * NS + 1
    while right - left > 1:
        mid = (left + right) // 2
        if guard(radius, rate, mid) <= CAP:
            left = mid
        else:
            right = mid
    return right


def median(xs: list[F]) -> F:
    values = sorted(xs)
    require(bool(values), "no points")
    return (values[(len(xs) - 1) // 2] + values[len(xs) // 2]) / 2


def slope(samples: deque[Exchange]) -> F | None:
    if len(samples) < 3 or samples[-1].midpoint - samples[0].midpoint < 120 * NS:
        return None
    n = len(samples)
    x = sum(s.midpoint for s in samples)
    y = sum(s.offset for s in samples)
    return F(
        n * sum(s.midpoint * s.offset for s in samples) - x * y,
        n * sum(s.midpoint**2 for s in samples) - x * x,
    )


@dataclass(frozen=True)
class Snapshot:
    domain: Domain
    generation: int
    state: str
    cut: int
    anchor: int = 0
    first_endpoint: int = 0
    latest_support: int = 0
    offset: int = 0
    rate: F | None = None
    pieces: tuple[Piece, ...] = ()
    radius: int = 0
    expiry: int = 0
    voters: int = 0
    agreeing: int = 0
    forecast_error: int | None = None
    revision: int | None = None


@dataclass(frozen=True)
class Projection:
    offset: int
    utc: int
    pieces: tuple[Piece, ...]
    radius: int
    guard: int


def project(s: Snapshot, event: int) -> Projection:
    """Diagnostic arithmetic even after expiry. Only Board may serve a reading."""
    if s.rate is None or not s.pieces or not number(event) or event < s.anchor:
        raise ValueError("missing model or past event")
    age = event - s.anchor
    displacement = round(F(s.rate.numerator * age, s.rate.denominator))
    offset = s.offset + displacement
    extra = growth(age)
    pieces = tuple((lo - extra, hi + extra) for lo, hi in s.pieces)
    radius = max(offset - pieces[0][0], pieces[-1][1] - offset)
    charge = guard(s.radius, s.rate, age)
    require(0 < event + offset <= U64 and 0 <= radius <= charge, "invalid projection")
    return Projection(offset, event + offset, pieces, radius, charge)


class Clock:
    """One bounded estimator per continuous session. An invalid epoch is terminal."""

    def __init__(self, domain: Domain, roster: dict[str, str]):
        require(
            3 <= len(roster) <= 12 and len(set(roster.values())) == len(roster),
            "shared or missing endpoint",
        )
        for name, ip in roster.items():
            require(
                isinstance(name, str)
                and name == host_key(name)
                and len(name) <= 253
                and bool(re.fullmatch(r"[a-z0-9.-]+", name))
                and not operator(name).startswith(ADDRESS_OPERATOR)
                and not smeared(name)
                and isinstance(ip, str)
                and bool(ip)
                and endpoint(ip) == ip,
                "bad identity",
            )
        require(
            len({operator(k) for k in roster}) >= 3,
            "insufficient independent operators",
        )
        self.domain = domain
        self.roster = dict(roster)
        self.by_host: dict[str, deque[Exchange]] = {
            name: deque(maxlen=HISTORY) for name in roster
        }
        self.anchors: deque[tuple[int, int]] = deque(maxlen=HISTORY)
        self.counts = dict.fromkeys(roster, 0)
        self.current = Snapshot(domain, 0, "acquiring", 0)
        self.round = -1
        # Consistency across the entire prefix, in millionths of a ns.
        # This state may veto a model but never narrows a published bound.
        self.reachable: tuple[Piece, ...] = ()
        self.last_vote = 0

    def advance(
        self,
        domain: Domain,
        index: int,
        cut: int,
        rows: tuple[Exchange, ...],
        *,
        continuous: bool = True,
    ) -> Snapshot:
        try:
            require(
                self.current.state != "invalid"
                and domain == self.domain
                and continuous is True
                and number(index)
                and index == self.round + 1
                and number(cut)
                and cut > self.current.cut
                and type(rows) is tuple
                and len(rows) <= len(self.roster),
                "lost continuity or round",
            )
            new = self._update(index, cut, rows)
        except Exception:
            self.current = Snapshot(
                self.domain, self.current.generation + 1, "invalid", self.current.cut
            )
            raise
        self.round = index
        self.current = new
        return new

    def _update(self, index: int, cut: int, rows: tuple[Exchange, ...]) -> Snapshot:
        old = self.current
        # Freeze the prediction before the cohort can influence the fit.
        prior = (
            project(old, cut).offset if old.rate is not None and old.pieces else None
        )
        seen = set()
        fresh = []
        for s in rows:
            s.validate(cut)
            require(
                s.host not in seen
                and self.roster.get(s.host) == s.address
                and s.q1 > old.cut,
                "repeated observation or changed roster",
            )
            seen.add(s.host)
            if s.ok and s.stratum <= 2:
                self.counts[s.host] = min(3, self.counts[s.host] + 1)
                history = self.by_host[s.host]
                # Ten consecutive five-second replies span only 45 s.
                # Thin the rate history alone, never the fresh vote.
                if not history or s.midpoint - history[-1].midpoint >= 15 * NS:
                    history.append(s)
                fresh.append(s)
        gen = old.generation + 1
        if not fresh:
            if old.state in ("tracking", "holdover", "stale"):
                return replace(
                    old,
                    generation=gen,
                    cut=cut,
                    state="holdover" if cut < old.expiry else "stale",
                    forecast_error=None,
                    revision=None,
                )
            return Snapshot(self.domain, gen, "acquiring", cut)
        # New voting support must come entirely from this cohort.
        choices: dict[str, tuple[int, str, Exchange, Piece]] = {}
        for s in fresh:
            if self.counts[s.host] < 3:
                continue
            lo, hi = s.endpoints(cut)
            key = operator(s.host)
            candidate = (hi - lo, s.host, s, (lo, hi))
            if key not in choices or candidate[:2] < choices[key][:2]:
                choices[key] = candidate
        reps = [choices[k] for k in sorted(choices)]
        if len(reps) < 3:
            return Snapshot(self.domain, gen, "acquiring", cut, voters=len(reps))
        pieces = tuple(region([r[3] for r in reps], len(reps) // 2 + 1))
        if not pieces:
            return Snapshot(self.domain, gen, "invalid", cut, voters=len(reps))
        # Earliest deepest closed overlap. Quorum pieces remain distinct.
        edges = sorted({r[3][0] for r in reps})
        members = max(
            ([r[2] for r in reps if r[3][0] <= x <= r[3][1]] for x in edges), key=len
        )
        if len(members) < 3:
            return Snapshot(
                self.domain,
                gen,
                "invalid",
                cut,
                voters=len(reps),
                agreeing=len(members),
            )
        pivot = max(r[2].q4 for r in reps)
        scaled = tuple((lo * 1_000_000, hi * 1_000_000) for lo, hi in pieces)
        if self.reachable:
            widen = PPM * (cut - self.last_vote)
            intersections = [
                (max(lo, a - widen), min(hi, b + widen))
                for lo, hi in scaled
                for a, b in self.reachable
                if lo <= b + widen and hi >= a - widen
            ]
            scaled = tuple(region(intersections, 1)) if intersections else ()
            if not scaled or len(scaled) > 256:
                return Snapshot(self.domain, gen, "invalid", cut)
        self.reachable = scaled
        self.last_vote = cut
        rates = [r for s in members if (r := slope(self.by_host[s.host])) is not None]
        fit = median(rates) if len(rates) >= 3 else None
        if fit is not None and abs(fit) > MAX_RATE:
            return Snapshot(self.domain, gen, "invalid", cut)
        observed = round(
            median(
                [F(s.offset) + (old.rate or F(0)) * (cut - s.midpoint) for s in members]
            )
        )
        error = observed - prior if prior is not None else None
        # Each raw offset is referenced to its own midpoint, not to batch
        # arrival. Keep one robust anchor per formed cohort.
        correction = fit or F(0)
        center = round(
            median([F(s.offset) + correction * (cut - s.midpoint) for s in members])
        )
        self.anchors.append((cut, center))
        point = round(
            median([F(value) + correction * (cut - at) for at, value in self.anchors])
        )
        radius = max(point - pieces[0][0], pieces[-1][1] - point)
        expiry = cut + lifetime(radius, correction)
        state = (
            "acquiring"
            if index < 5 or fit is None
            else "tracking"
            if expiry > cut
            else "stale"
        )
        return Snapshot(
            self.domain,
            gen,
            state,
            cut,
            cut,
            min(r[2].q1 for r in reps),
            pivot,
            point,
            fit,
            pieces,
            radius,
            expiry,
            len(reps),
            len(members),
            error,
            None if prior is None else point - prior,
        )


@dataclass(frozen=True)
class Publication:
    snapshot: Snapshot
    published: int


@dataclass(frozen=True)
class Reply:
    status: str
    event: int
    publication: Publication | None = None
    value: Projection | None = None


class Board:
    def __init__(self, domain: Domain):
        self.domain = domain
        self.lock = threading.Lock()
        self.current: Publication | None = None
        self.visible = 0
        self.closed = False

    def revoke(self) -> None:
        with self.lock:
            self.closed = True
            self.current = None

    def publish(self, state: Snapshot, now: Callable[[], int]) -> Publication:
        with self.lock:
            try:
                previous = self.current
                require(
                    number(state.generation)
                    and state.generation > 0
                    and number(state.cut)
                    and state.state
                    in ("invalid", "acquiring", "tracking", "holdover", "stale"),
                    "bad envelope",
                )
                if state.state in ("tracking", "holdover"):
                    require(
                        isinstance(state.rate, F)
                        and abs(state.rate) <= MAX_RATE
                        and 0
                        < state.first_endpoint
                        <= state.latest_support
                        <= state.anchor
                        <= state.cut
                        < state.expiry
                        and state.voters >= state.agreeing >= 3
                        and bool(state.pieces)
                        and state.radius
                        == max(
                            state.offset - state.pieces[0][0],
                            state.pieces[-1][1] - state.offset,
                        )
                        and state.expiry
                        == state.anchor + lifetime(state.radius, state.rate),
                        "untrusted arithmetic",
                    )
                    if previous is not None and state.state == "holdover":
                        old = previous.snapshot
                        require(
                            old.state in ("tracking", "holdover")
                            and state
                            == replace(
                                old,
                                cut=state.cut,
                                generation=state.generation,
                                state="holdover",
                                forecast_error=None,
                                revision=None,
                            ),
                            "renewed holdover",
                        )
                stamp = now()
                require(
                    not self.closed
                    and self.domain == state.domain
                    and number(stamp)
                    and stamp >= state.cut
                    and (
                        previous is None
                        or (
                            previous.snapshot.generation < state.generation
                            and previous.snapshot.cut < state.cut
                            and stamp >= self.visible
                        )
                    ),
                    "bad publication",
                )
                self.current = Publication(state, stamp)
                # The event must follow installation, even if the writer
                # was preempted after taking the initial publication stamp.
                self.visible = now()
                require(
                    number(self.visible) and self.visible >= stamp,
                    "publication reversal",
                )
                if state.state == "invalid":
                    self.closed = True
                return self.current
            except Exception:
                self.closed = True
                self.current = None
                raise

    def lookup(self, domain: Domain, event: int) -> Reply:
        require(number(event), "invalid event")
        if not self.lock.acquire(False):
            return Reply("busy", event)
        try:
            if self.closed:
                return Reply("revoked", event)
            if domain != self.domain:
                return Reply("domain", event)
            p = self.current
            visible = self.visible
        finally:
            self.lock.release()
        if p is None or event < visible:
            return Reply("unpublished", event)
        s = p.snapshot
        if s.state not in ("tracking", "holdover"):
            return Reply(s.state, event, p)
        if event >= s.expiry:
            return Reply("stale", event, p)
        value = project(s, event)
        require(value.guard <= CAP, "budget invariant")
        return Reply(s.state, event, p, value)

    def validate(self, reply: Reply, now: int) -> str:
        if reply.value is None:
            return reply.status
        if not self.lock.acquire(False):
            return "busy"
        try:
            if self.closed:
                return "revoked"
            if reply.publication is None or self.current is not reply.publication:
                return "replaced"
            if not number(now) or now < reply.event:
                return "reversed"
            return "expired" if now >= reply.publication.snapshot.expiry else "ok"
        finally:
            self.lock.release()
