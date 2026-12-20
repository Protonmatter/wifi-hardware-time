"""B14.27A. Conditional finality supplied to the B14.26 consuming owner.

The caller verifies issuer authenticity and completeness outside this fixture.
A local hash or contiguous received sequence cannot establish either fact.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from . import dependency26 as prior
from .capture import encode, sha
from .station_handoff import require

VERSION = "wht/finality27-v1"


@dataclass(frozen=True)
class Assertion:
    record_digest: str
    session: str
    incarnation: str
    epoch: int
    issuer: str
    source: str
    notice_head: int
    observed_at: int
    final_effective_through: int
    observation_ids: tuple[str, ...]
    continuity_ids: tuple[str, ...]
    complete: bool
    version: str = VERSION

    def __post_init__(self) -> None:
        require(
            self.version == VERSION
            and type(self.record_digest) is str
            and len(self.record_digest) == 64
            and all(c in "0123456789abcdef" for c in self.record_digest)
            and all(prior._name(v) for v in (
                self.session, self.incarnation, self.issuer, self.source
            ))
            and all(prior._nat(v) for v in (
                self.epoch, self.notice_head, self.observed_at,
                self.final_effective_through
            ))
            and type(self.observation_ids) is tuple
            and type(self.continuity_ids) is tuple
            and len(self.observation_ids) <= 16
            and len(self.continuity_ids) <= 32
            and all(prior._name(x) for x in (
                *self.observation_ids, *self.continuity_ids
            ))
            and len(set(self.observation_ids)) == len(self.observation_ids)
            and len(set(self.continuity_ids)) == len(self.continuity_ids)
            and type(self.complete) is bool,
            "finality assertion",
        )

    @property
    def digest(self) -> str:
        return sha(encode(asdict(self)))


@dataclass(frozen=True)
class Result:
    supported: bool
    allowed: bool
    reason: str
    grant: prior.Grant | None = None


def assertion(record: prior.Record, ledger: prior.Ledger, issuer: str,
              observed_at: int, source: str | None = None) -> Assertion:
    """Construct a generated claim. Construction does not prove authenticity."""
    require(
        isinstance(record, prior.Record)
        and isinstance(ledger, prior.Ledger)
        and prior._name(issuer)
        and (source is None or prior._name(source))
        and prior._nat(observed_at),
        "finality construction",
    )
    return Assertion(
        record.digest, record.session, record.incarnation, record.epoch,
        issuer, issuer if source is None else source,
        ledger.head, observed_at, record.span[1],
        tuple(p.identity for p in record.observations),
        tuple(p.identity for p in record.continuity), True,
    )


def _matches(record: prior.Record, claim: Assertion) -> bool:
    return (
        claim.record_digest == record.digest
        and (claim.session, claim.incarnation, claim.epoch)
        == (record.session, record.incarnation, record.epoch)
    )


def _breach(record: prior.Record, ledger: prior.Ledger,
            claim: Assertion) -> bool:
    if claim.notice_head >= ledger.head or claim.notice_head < ledger.floor - 1:
        return False
    return any(
        prior._notice_effect(record, n) in ("retracted", "clock_break", "loss")
        for n in ledger.notices if n.ordinal > claim.notice_head
    )


def decide(
    record: prior.Record,
    ledger: prior.Ledger,
    issue: prior.IssueProof,
    coverage: prior.Coverage,
    claim: Assertion | None,
    trusted_issuers: frozenset[str],
    owner: str,
    operation: str,
    observed_at: int,
    observed_head: int,
    grant: prior.Grant | None = None,
) -> Result:
    """Authorize only when local state and external finality agree at use."""
    require(
        isinstance(record, prior.Record)
        and isinstance(ledger, prior.Ledger)
        and isinstance(issue, prior.IssueProof)
        and isinstance(coverage, prior.Coverage)
        and (claim is None or isinstance(claim, Assertion))
        and type(trusted_issuers) is frozenset
        and bool(trusted_issuers)
        and all(prior._name(name) for name in trusted_issuers)
        and prior._name(owner)
        and prior._name(operation)
        and prior._nat(observed_at)
        and prior._nat(observed_head)
        and (grant is None or isinstance(grant, prior.Grant)),
        "finality decision input",
    )
    local = (
        prior.authorize(
            record, ledger, issue, coverage, owner, operation,
            observed_at, observed_head,
        )
        if grant is None else prior.redeem(
            grant, record, ledger, issue, coverage, owner, operation,
            observed_at, observed_head,
        )
    )
    if claim is None:
        return Result(False, False, "missing_finality")
    if claim.issuer not in trusted_issuers or not claim.complete:
        return Result(False, False, "untrusted_finality")
    if not _matches(record, claim):
        return Result(False, False, "wrong_record")
    if claim.source != issue.source or claim.source != coverage.source:
        return Result(False, False, "wrong_source")
    if (
        claim.final_effective_through < record.span[1]
        or claim.observation_ids != tuple(p.identity for p in record.observations)
        or claim.continuity_ids != tuple(p.identity for p in record.continuity)
    ):
        return Result(False, False, "incomplete_finality")
    if (
        claim.observed_at > observed_at
        or claim.observed_at < record.cutoff
        or claim.final_effective_through > claim.observed_at
        or claim.notice_head < record.issue_cursor
    ):
        return Result(False, False, "stale_finality")
    if _breach(record, ledger, claim):
        return Result(False, False, "source_breach")
    if not local.allowed:
        return Result(local.supported, False, local.reason)
    if (
        claim.notice_head != ledger.head
        or claim.observed_at < ledger.last_receipt
    ):
        return Result(True, False, "stale_finality")
    return Result(True, True, "conditional", local.grant)


def indistinguishable(record: prior.Record, delivered: prior.Ledger,
                      withheld: prior.Notice) -> dict:
    """Two worlds share the exact bytes visible to any local consumer."""
    require(
        isinstance(record, prior.Record)
        and isinstance(delivered, prior.Ledger)
        and isinstance(withheld, prior.Notice)
        and withheld.ordinal == delivered.head + 1
        and prior._notice_effect(record, withheld)
        in ("retracted", "clock_break", "loss"),
        "indistinguishability control",
    )
    visible = sha(encode(dict(
        record=record.digest,
        head=delivered.head,
        notices=[asdict(n) for n in delivered.notices],
    )))
    return dict(
        delivered_world=visible,
        withholding_world=visible,
        different_truth=True,
        hidden_notice_kind=withheld.kind,
    )
