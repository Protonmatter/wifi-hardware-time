# B14.27A • What would make historical evidence final?

[Plan](EXPERIMENT-B14.27.md) · [Method](DESIGN-B14.27.md) · [Model](../clock_observer/finality27.py) · [Source audit](../verification/finality27.py) · [Reproduction](REPLAY-B14.27.md)

**A complete local sequence cannot prove that a source withheld no relevant withdrawal.** The generated two-world control gives the consuming owner the same record, notice head and locally delivered bytes in both worlds. One world has no additional notice. The other withholds a break effective between the target and a selected later observation. The consumer's local input is identical while the record's historical support differs.

## Conditional assertion

The new `wht/finality27-v1` assertion binds the B14.26 record digest, session, clock incarnation, support epoch, evidence source, issuer, complete notice head, assertion time, final effective-time watermark and exact lists of selected observations and continuity witnesses. An allowed issuer and the issue and coverage source must match the configured trust relationship. The watermark must reach the last instant in the closed dependency span. The assertion must have been observed after the record cutoff and no later than the consumer's use.

The B14.26 gate still checks the original expiration, retained history floor, notice suffix, current head, owner and operation. A later direct retraction or overlapping clock break contradicts an earlier complete and otherwise valid finality claim and is reported as a source breach. A one-tick-short claim is classified as incomplete before considering a breach. An unrelated new notice stales the claim until the source issues a new one. The previously calculated numerical interval is retained as historical data after refusal.

The caller supplies issuer trust and notice completeness to this model. The assertion has a byte digest for reproducibility. Its strings and digest do not establish a signature, delivery guarantee or hardware truth.

## Generated controls and capability audit

| Generated outcome | Count |
|---|---:|
| Complete-history cases | 105 |
| Conditional approvals | 24 |
| Unsafe approvals against the separate truth rule | **0** |
| Safe refusals on complete generated input | 0 |

Positive controls include a complete and current assertion, a proven unrelated notice and an issuer distinct from the evidence source under an explicitly configured trust set. Negative controls include a selected anchor retraction, continuity-witness retraction, break touching either span boundary, a one-tick-short watermark, missing identity, wrong session or epoch, wrong source, stale head, loss of retained history, an expired original record and an old grant. The two-world control is reported separately because one of its worlds violates the externally supplied completeness assertion.

The source audit reviewed these repository interfaces.

| Interface | Facts available in this repository | Required fact still absent |
|---|---|---|
| [Windows adjustment observer](../clock_observer/capture.py) | QPC brackets, wall reads, adjustment values and availability marks | Station evidence identity and a final notice watermark |
| [Archived station reader](../verification/study18.py) and [epoch reconstruction](../clock_observer/joint_replay.py) | Hashed input roster, accepted observations, missing records and derived epochs | Authenticated later retractions and effective-time finality |
| [Local receiver fixture](../verification/receiver25.cpp) | Process-local withdrawal and known-loss ordering | Durable external delivery and station-source finality |
| [UTC quorum](../utc_quorum/windows.py) | Conditional independent time votes and conservative bounds | Radio clock generation or Qualcomm capture certification |

This is a source-contract finding for the code inspected. It does not establish what a device or external vendor service could supply. The archived B14.26 hour geometry replays unchanged in the private result and issues zero real finality assertions.

## Decision

Require a trusted source to state both the complete notice head and effective-time finality across the selected observation span, including every named observation and continuity witness. Treat this as an acquisition and protocol requirement for any later application-clock consumer. The current software can test such a statement conditionally. It cannot create the missing source guarantee itself. No production publication is authorized by the generated assertion.
