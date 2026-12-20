# B14.26A • Lifetime of station clock evidence

[Plan](EXPERIMENT-B14.26.md) · [Design](DESIGN-B14.26.md) · [Model](../clock_observer/dependency26.py) · [Archived reader](../verification/dependency26.py) · [Reproduction](REPLAY-B14.26.md)

**A buffered timestamp needs evidence that remains valid across the full span used to calculate it.** The immutable record in this experiment retains every selected observation bracket and separate named witnesses of clock continuity. A notice received after the evidence cutoff can describe an earlier break. Its receipt time and effective time are checked separately before another owner uses the record.

## Generated authorization controls

The local record has a target x, a supporting observation bracket 90 ms after x, an earlier observation and a redundant selected observation. A continuity witness covers the closed span from the earliest bracket start to the latest bracket end. Its exact integer-picosecond interval, session, clock incarnation, support epoch, issue cursor and original expiration are part of the record digest.

| Generated outcome | Count |
|---|---:|
| Cases evaluated against an unlimited-history reference | 275 |
| Conditional approvals | 64 |
| Unsafe approvals relative to the reference | **0** |
| Safe refusals caused only by evicted history | 3 |

The controls include a break effective at x + 50 ms and received after C. It touches the span between x and the later observation, so reusing the original estimate is refused. A break at either closed boundary also refuses. Moving it one tick outside the span permits the generated record. Direct retraction of the redundant observation or the sole continuity witness refuses. A named unrelated observation or witness leaves this record supported. Missing identity, unknown applicability and known loss refuse. The test also checks equal receipt times, earlier effective times arriving later, a missing notice ordinal, a backward receipt, retention eviction, a changed owner, a changed operation, an old grant and exact expiration.

An issue proof asserts a complete relevant prefix through the issue cursor and binds the record digest. A separate trusted coverage assertion must cover the later suffix. The local ledger has a capacity, a first retained ordinal and a latest ordinal. Once the issue cursor falls below the retained floor, the owner refuses. Even an unrelated new notice stales a grant that was tied to the previous head. A fresh check can grant a new decision when its history remains complete and supported.

The generated source supplies the issue proof and completeness assertions. A SHA-256 digest binds the fixture record bytes, while the caller supplies source identity and trust. The model has no way to prove that an unsent notice does not exist. It does not implement durable duplicate suppression or an irreversible effect. A positive result is conditional at the final local observation.

## Original hour-grid geometry

The archived reader reconstructed the nominal READY population for every 20 Hz position in both recorded hour grids. It used represented Q receipts, the 25 ms nominal validation rule, three-second retirement, reset and epoch handling, the strict 999 µs full-width rule and the hard 500 ms delivery tail. The prior piece oracle independently checked population and integer endpoints. In one idle position, the prior oracle still supported a value in the 20 ms band between the 480 ms evidence cutoff and the 500 ms hard tail. The application rule correctly classified that position as tail.

| Archived source | Scheduled positions | Nominally eligible | Selected bracket after x | Hypothetical break at x + 50 ms touches selected span |
|---|---:|---:|---:|---:|
| Idle hour | 72,042 | 71,913 | 29,787 | 26,201 |
| Loaded hour | 72,082 | 71,776 | 29,729 | 26,151 |
| **Combined** | **144,124** | **143,689** | **59,516** | **52,352** |

The selected bracket's latest end lies as much as 444.1279 ms after x in the idle hour and 435.6882 ms after x in the loaded hour. Its 95th percentile lies 381.0071 and 381.9963 ms after x. A later observation therefore matters for a substantial portion of these conditional calculations. The hypothetical break counts describe span overlap. They are not observed clock breaks, a count of actual invalid labels or an estimate of physical error. The archive contains no complete retraction feed or trusted continuity witness, so it issues no current-use grants.

Changing a later observation beyond C leaves an earlier generated READY population and interval unchanged. Reset exactly at C enters the represented prefix. Reset one tick later does not change that historical calculation. This tests causal prefix handling without claiming that a later notice can never invalidate use.

## Decision

Carry dependency identity, clock-generation history and complete withdrawal coverage into any future application-clock consumer. Make the consumer evaluate a new grant against the full dependency span and its original expiry. Keep insufficient history and ambiguous applicability as explicit refusal reasons. The current result supports a versioned software model and archived geometry only. It does not establish that Qualcomm captures two hardware counters at one instant, that UTC is accurate or that any real withdrawal feed is complete.
