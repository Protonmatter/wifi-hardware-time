# B14.9A • Smallest supported observation that could change the decision

[Results](FINDINGS-B14.9A.md) · [Model and replay](SOURCES-B14.9A.md) · [Earlier physical protocol](VERIFICATION-B14.8A.md)

**Design only.** Both acquisition holds remain. This document authorizes no request, scan, collection, configuration, driver change, vendor contact or hardware experiment. Begin with existing documentation and retained evidence.

## A5 • Distinguishing the hypotheses

| Question | Observation that could decide it | Control that tests the distinction | Remaining limitation |
|---|---|---|---|
| Was this report solicited by this request? | Original event class and a unique, independently bound trigger and generation echoed through the result. Autonomous reports need their own event identity and sequence. | Overlapping synthetic scan and request timestamps with different tokens. Refuse a collision even when time agrees. | Class alone cannot date the sample. |
| Did the reported source change? | Build-specific validity and selector semantics for MAC, link, TSF bank and clock generation, carried on both report members. | Keep every numeric word fixed while flipping the independently witnessed bank. Then supply an invalid selector. | A stable label does not exclude remapping behind that label. |
| Did the mapping change? | Independently maintained before/after values for global and selected offsets with a coherent commit epoch, provenance, signed scale, quantization, rate and uncertainty. | Reproduce the same words by switching banks or by updating the offset. Hold the bank fixed and vary only the offset beyond its bound. | An offset reconstructed from the tested pair is circular. |
| Was a previous value returned? | An independently timed sampling event or monotone sample token bound to the original request, with unambiguous age and validity limits. | Return a valid prior sample after a fresh command. Reject the old generation and the stale event separately. | A new log timestamp does not imply a new sample. |
| Was the sampling edge shared? | Applicable hardware latch specification or separately timed physical read brackets with characterized channel errors. | Signed positive and negative skew, clock discontinuities and an accurate calculated counterpart without a second read. | Agreement at a common epoch and physical atomicity require different proof. |

**Why both offsets matter.** If `T = Q + D + O` then every choice of c gives an equivalent pair of offsets `D+c` and `O−c`. The TSF and QTimer words cannot tell which offset changed. An independent value for the sum can test the composite mapping. Discriminating the two components needs a separately sourced component or independently observed intermediate global clock.

The [generated discriminator](../clock_observer/source_discrimination.py) compares one synthetic claim to a previously identified event. It requires matching trigger/echo, report class, generation, independent provenance, a covering effective interval and evidence available by the decision time. It checks freshness before testing the bank or signed offset against a fixed reference. Unknowns remain unresolved. This logic assumes a unique token has already been established. It cannot authenticate a self-declared label, establish that a proposed bank exists, or resolve coincident mechanisms. The result never authorizes publication.

## A6 • Minimum useful evidence, in order

**First request documentation, without a new recording.** Obtain the supported contract for this exact build and mode. Determine whether scan-related timing reports share the private reply path, which fields select report class, how TSF banks are allocated during off-channel activity, how offsets become effective, and whether the named SoC word is a read, conversion or projection. Ask for the supported way to deliver the original validated record with its generation, coherent extent and event identity. No support follows from the existence of a diagnostic string.

**First useful additional record.** If an already authorized source exists, the smallest useful discriminator is one original report envelope on **each** side of a pair and on its preceding and following ordinary observations. A lone first report cannot show a reversal. Keep the following fields together.

| Block | Minimum fields |
|---|---|
| Provenance | Schema, length, build tuple including running firmware, producer, capture method, validity and loss counters, immutable digest and independent source ID. |
| Identity | Boot, reset, assignment and mapping generation, interface, link, MAC, bank, timer type and selection validity, report class, unique command echo or autonomous event token. |
| Event timing | Physical event meaning, full counter and converted words, sign, scale, rounding and wrap rules, event-time interval, issued-at and available-at marks, freshness and expiry. Preserve scan transport, callback and request fields separately. |
| Mapping | For each component, old and new signed offset, bank, generation, commit identity, effective-from and exclusive effective-until, observed-at, published-at, uncertainty and independent lineage. |
| Controls | Adjacent ordinary observations, complete no-trigger exposure, loss and gap history, health boundary and evidence of the pre-event source assignment. |

A matching source label with a verified intervening offset transition supports an update hypothesis. A verified change and restoration of source with stable independent mappings supports switching. If both change, retain both mechanisms. If neither changes, test old-value reuse, projection semantics and the rate assumptions. An observed value learned after the decision belongs in retrospective analysis only.

**Future validation design.** Any acquisition requires its own authority, a supported interface and a fresh plan. Predeclare a quiet comparison, request-only, scan-only and overlap arms with balanced phase, independently timestamped triggers, sample counts, missingness criteria and held-out epochs. The existing controlled trials remain failed under their four-second deadline. Design a separate diagnostic observation tail long enough for late callbacks. Never use it to change the acceptance deadline. Keep all scheduled attempts, failed operations, autonomous reports and censored tails in separate ledgers. No new tests are scheduled here.

Require one-to-one identity before any clock fit. Reject mixed epochs, invalid fields, guessed wrap, stale mappings, repeated tokens, incomplete ownership, loss and an offset inferred from the same pair. Stop a proposed continuous interval at the first unresolved source transition. Freeze calibration before validation. Verify both known clock branches, counter resets, old samples, delayed evidence, changed high words and trace-loss controls offline first.

A supported mapping may permit a **common-epoch** timestamp with a calculable error. An independent physical timing reference is still required for a signed skew claim unless an applicable design contract already supplies that bound. Use the [physical protocol](VERIFICATION-B14.8A.md) for a possible future test. The proposed ±5 µs pairing objective is unchanged. Host placement, delivery, station-to-AP transfer and independent UTC accuracy remain separate decisions.
