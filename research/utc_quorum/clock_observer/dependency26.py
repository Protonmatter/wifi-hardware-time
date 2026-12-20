"""B14.26A. Conditional evidence lifetime at a second application owner.

This pure model accepts externally asserted completeness and identity. A digest
binds fixture bytes. Neither a digest nor a local sequence authenticates a
source or establishes that a notice was never sent.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from .capture import encode, sha
from .station_handoff import require

VERSION = "wht/dependency26-v1"
KINDS = frozenset(("anchor", "witness", "break", "loss", "unknown"))
NOMINAL_DELAY_TICKS = 250_000


def _nat(value: object) -> bool:
    return type(value) is int and 0 <= value < 2**63


def _name(value: object) -> bool:
    return type(value) is str and 0 < len(value) <= 96 and value.isascii() and all(
        c.isalnum() or c in "-_." for c in value
    )


@dataclass(frozen=True)
class Observation:
    identity: str
    q: int
    lo: int
    hi: int
    epoch: int

    def __post_init__(self) -> None:
        require(
            _name(self.identity)
            and all(_nat(v) for v in (self.q, self.lo, self.hi, self.epoch))
            and self.lo <= self.hi <= self.q,
            "observation identity or bracket",
        )


@dataclass(frozen=True)
class Continuity:
    identity: str
    first: int
    last: int

    def __post_init__(self) -> None:
        require(
            _name(self.identity)
            and _nat(self.first)
            and _nat(self.last)
            and self.first <= self.last,
            "continuity witness",
        )


@dataclass(frozen=True)
class Record:
    session: str
    incarnation: str
    epoch: int
    x: int
    cutoff: int
    issue_cursor: int
    expires: int
    low_ps: int
    high_ps: int
    radius_us: int
    observations: tuple[Observation, ...]
    continuity: tuple[Continuity, ...]
    version: str = VERSION

    def __post_init__(self) -> None:
        require(
            self.version == VERSION
            and _name(self.session)
            and _name(self.incarnation)
            and all(
                _nat(v)
                for v in (
                    self.epoch,
                    self.x,
                    self.cutoff,
                    self.issue_cursor,
                    self.expires,
                    self.radius_us,
                )
            )
            and self.x < self.cutoff < self.expires
            and type(self.low_ps) is int
            and type(self.high_ps) is int
            and abs(self.low_ps) < 2**127
            and abs(self.high_ps) < 2**127
            and self.low_ps <= self.high_ps
            and 0 < self.radius_us <= 500
            and self.high_ps - self.low_ps < (2 * self.radius_us - 1) * 1_000_000
            and type(self.observations) is tuple
            and type(self.continuity) is tuple
            and 1 <= len(self.observations) <= 16
            and 1 <= len(self.continuity) <= 32
            and all(isinstance(p, Observation) for p in self.observations)
            and all(isinstance(w, Continuity) for w in self.continuity),
            "historical record",
        )
        identities = [p.identity for p in self.observations] + [
            w.identity for w in self.continuity
        ]
        require(len(set(identities)) == len(identities), "duplicate evidence identity")
        require(
            all(
                p.epoch == self.epoch
                and p.q + NOMINAL_DELAY_TICKS < self.cutoff
                for p in self.observations
            ),
            "observation outside represented epoch or cutoff",
        )
        require(
            all(a.q < b.q and a.hi < b.lo for a, b in zip(
                self.observations, self.observations[1:]
            )),
            "unordered evidence brackets",
        )
        start, stop = self.span
        cursor = start
        for w in sorted(self.continuity, key=lambda v: (v.first, v.last)):
            require(w.first <= cursor, "continuity gap")
            cursor = max(cursor, w.last)
        require(cursor >= stop, "incomplete continuity")

    @property
    def span(self) -> tuple[int, int]:
        return (
            min(self.x, *(p.lo for p in self.observations)),
            max(self.x, *(p.hi for p in self.observations)),
        )

    @property
    def digest(self) -> str:
        return sha(encode(asdict(self)))


@dataclass(frozen=True)
class Notice:
    ordinal: int
    receipt: int
    kind: str
    session: str | None
    incarnation: str | None
    epoch: int | None
    identity: str | None = None
    first: int | None = None
    last: int | None = None

    def __post_init__(self) -> None:
        require(_nat(self.ordinal) and self.ordinal > 0 and _nat(self.receipt), "notice order")
        require(self.kind in KINDS, "notice kind")
        require(
            self.session is None or _name(self.session), "notice session"
        )
        require(
            self.incarnation is None or _name(self.incarnation), "notice incarnation"
        )
        require(self.epoch is None or _nat(self.epoch), "notice epoch")
        require(self.identity is None or _name(self.identity), "notice identity")
        require(self.first is None or _nat(self.first), "notice start")
        require(self.last is None or _nat(self.last), "notice end")
        require(
            self.first is None or self.last is None or self.first <= self.last,
            "reversed break",
        )


@dataclass(frozen=True)
class Ledger:
    capacity: int
    head: int = 0
    floor: int = 1
    last_receipt: int = 0
    notices: tuple[Notice, ...] = ()

    def __post_init__(self) -> None:
        require(type(self.capacity) is int and 1 <= self.capacity <= 10000, "retention")
        require(all(_nat(v) for v in (self.head, self.floor, self.last_receipt)), "ledger bounds")
        require(self.floor == self.head - len(self.notices) + 1, "retention floor")
        require(
            type(self.notices) is tuple
            and len(self.notices) <= self.capacity
            and all(isinstance(n, Notice) for n in self.notices),
            "overfilled or invalid ledger",
        )
        require(
            all(
                n.ordinal == i
                for i, n in enumerate(self.notices, self.floor)
            )
            and all(
                a.receipt <= b.receipt for a, b in zip(self.notices, self.notices[1:])
            )
            and (not self.notices or self.notices[-1].receipt == self.last_receipt),
            "ledger chronology",
        )

    def append(self, notice: Notice) -> Ledger:
        require(
            isinstance(notice, Notice)
            and notice.ordinal == self.head + 1
            and notice.receipt >= self.last_receipt,
            "gap or backward receipt",
        )
        recent = (*self.notices, notice)[-self.capacity :]
        return replace(
            self,
            head=notice.ordinal,
            floor=notice.ordinal - len(recent) + 1,
            last_receipt=notice.receipt,
            notices=recent,
        )


@dataclass(frozen=True)
class IssueProof:
    record_digest: str
    through: int
    source: str
    complete: bool
    supported: bool
    from_ordinal: int = 1


@dataclass(frozen=True)
class Coverage:
    from_ordinal: int
    through: int
    source: str
    complete: bool


@dataclass(frozen=True)
class Grant:
    record_digest: str
    owner: str
    operation: str
    head: int
    observed_at: int
    expires: int


@dataclass(frozen=True)
class Decision:
    supported: bool
    allowed: bool
    reason: str
    grant: Grant | None = None


def _notice_effect(record: Record, notice: Notice) -> str | None:
    scope = (
        (notice.session, record.session),
        (notice.incarnation, record.incarnation),
        (notice.epoch, record.epoch),
    )
    if any(a is not None and a != b for a, b in scope):
        return None
    if any(a is None for a, _ in scope):
        return "unknown_scope"
    if notice.kind in ("unknown", "loss"):
        return notice.kind
    if notice.kind == "break":
        if notice.first is None or notice.last is None:
            return "unknown_scope"
        a, b = record.span
        return "clock_break" if notice.first <= b and a <= notice.last else None
    if notice.identity is None:
        return "unknown_scope"
    members = (
        record.observations if notice.kind == "anchor" else record.continuity
    )
    return "retracted" if notice.identity in {p.identity for p in members} else None


def authorize(
    record: Record,
    ledger: Ledger,
    issue: IssueProof,
    coverage: Coverage,
    owner: str,
    operation: str,
    observed_at: int,
    observed_head: int,
) -> Decision:
    """Check known evidence at this observation, conditional on trusted coverage."""
    require(
        isinstance(record, Record)
        and isinstance(ledger, Ledger)
        and isinstance(issue, IssueProof)
        and isinstance(coverage, Coverage)
        and _name(owner)
        and _name(operation)
        and _nat(observed_at)
        and _nat(observed_head),
        "authorization input",
    )
    if (
        issue.record_digest != record.digest
        or issue.through != record.issue_cursor
        or issue.from_ordinal != 1
        or not _name(issue.source)
        or type(issue.complete) is not bool
        or type(issue.supported) is not bool
        or not issue.complete
        or not issue.supported
    ):
        return Decision(False, False, "issue_unproven")
    if (
        not _nat(coverage.from_ordinal)
        or not _nat(coverage.through)
        or not _name(coverage.source)
        or type(coverage.complete) is not bool
        or not coverage.complete
        or coverage.source != issue.source
        or coverage.from_ordinal > record.issue_cursor + 1
        or coverage.through != ledger.head
    ):
        return Decision(False, False, "coverage_unproven")
    if record.issue_cursor < ledger.floor - 1 or record.issue_cursor > ledger.head:
        return Decision(False, False, "evicted_or_future_cursor")
    if observed_head != ledger.head or observed_at < ledger.last_receipt:
        return Decision(False, False, "stale_observation")
    for notice in ledger.notices:
        if notice.ordinal <= record.issue_cursor:
            continue
        problem = _notice_effect(record, notice)
        if problem:
            return Decision(False, False, problem)
    if observed_at < record.cutoff or observed_at >= record.expires:
        return Decision(True, False, "expired_or_early_use")
    return Decision(
        True,
        True,
        "conditional",
        Grant(record.digest, owner, operation, ledger.head, observed_at, record.expires),
    )


def redeem(
    grant: Grant,
    record: Record,
    ledger: Ledger,
    issue: IssueProof,
    coverage: Coverage,
    owner: str,
    operation: str,
    observed_at: int,
    observed_head: int,
) -> Decision:
    """Recheck the grant at its consuming owner immediately before a private effect."""
    require(isinstance(grant, Grant), "grant")
    if (
        grant.record_digest != record.digest
        or grant.owner != owner
        or grant.operation != operation
        or grant.head != ledger.head
        or grant.expires != record.expires
        or observed_at < grant.observed_at
    ):
        return Decision(False, False, "stale_grant")
    return authorize(
        record, ledger, issue, coverage, owner, operation, observed_at, observed_head
    )
