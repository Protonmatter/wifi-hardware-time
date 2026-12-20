# B14.11A • Minimum supported producer and validation contract

[Results](FINDINGS-B14.11A.md) · [Equations](AVAILABILITY-B14.11A.md) · [Clock identity](DISCRIMINATION-B14.10A.md) · [Physical comparison](VERIFICATION-B14.8A.md)

**Design only.** No supported producer satisfying this contract has been established. Both holds remain. Start with existing documentation, supported interface descriptions and saved evidence. Any new acquisition requires a separate decision.

## Different deadlines answer different questions

A fresh sample available within a deadline requires a demonstrated bound on the actual sampling event and on the last required evidence reaching a validated consumer. A current estimate can also be projected from an older verified sample. A reader must check real elapsed time at use, including stalls, transport and validation. A report log is not a physical sample time. A pipe receipt precedes use.

In the declared single-anchor current-time model let p be placement half-width in µs, M the requested radius, and d the age from the verified placement center. A sufficient midpoint condition is

```text
p + 0.5 + 25 + 0.0002 d < M
```

The 0.5 µs is counter-bin radius and 25 µs the jump allowance. When publishing a whole-µs value reserve another 0.5 µs for uniform rounding or compute the actual outward radius. Do not round inward. This symmetric interval formula uses the placement center as the age origin. [B14.5](CADENCE-B14.5.md) additionally charges rate growth across the placement radius itself, yielding its more conservative 247.475 ms boundary at ±25 µs. Keep that policy unchanged.

| M for the midpoint | Assumed p | Maximum center age, strict | At 5 Hz, remaining delivery and use time |
|---|---:|---:|---:|
| 100 µs | 0 µs | 372.5 ms | <172.5 ms |
| 100 µs | 10 µs | 322.5 ms | <122.5 ms |
| 100 µs | 25 µs | 247.5 ms | <47.5 ms |
| 100 µs | 50 µs | 122.5 ms | No uninterrupted coverage from one anchor at this period |
| 250 µs | 25 µs | 997.5 ms | <797.5 ms |
| 500 µs | 25 µs | 2,247.5 ms | <2,047.5 ms |
| 1,000 µs | 25 µs | 4,747.5 ms | <4,547.5 ms before any stricter policy cap |

This illustration assumes regularly spaced centers with no missing observation. Also enforce serial service no longer than the period if requests cannot overlap, actual sample expiry, and the 3 s cutoff in the study. With uncertain timing use the maximum measured or justified spacing including skips. At ±25 µs and 5 Hz, one missed position gives a 400 ms gap, longer than the entire illustrative 100 µs allowance. Five hertz is a thought experiment. The current controller's maximum of 2 Hz is unchanged. No command to alter cadence is proposed.

## Smallest useful change

**One owned, coherent record.** Deliver the words and proofs through one supported interface with a final record-commit boundary. Reducing transport time alone cannot repair an unbounded sampling window. Merging three text lines into one cannot establish trigger ownership. Prefer a supported hardware cross-timestamp or timestamped event over another parsing optimization if the required linkage is available.

| Block | Minimum evidence | Fail closed when |
|---|---|---|
| Record and origin | Version, full validated size, producer identity and build, owned immutable bytes, ordering and loss counters, monotone publication sequence | Short, aliased, torn, reordered, missing, overwritten or unknown |
| Event | Unambiguous report class, unique command echo or autonomous token, generation, event meaning, independently bounded freshness and original acquisition time | Duplicate token, unexplained autonomous report, absent ownership or ambiguous lifetime |
| Clock | Source, MAC/link, bank, selected timer, validity, epoch, full words, signed offsets and scale, calibration and discontinuity history | Unsupported source, stale or mixed generation, unobserved reset or unbounded wrap |
| Mapping | Verified sample bracket or calibrated center and signed uncertainty, reference frequency, rate, step, quantization, effective and available times, expiration | Unbounded capture position or skew, circular reference, expired calibration or inconsistent bounds |
| Consumption | Immutable version pin, actual QPC use bracket, at-use projection, output rounding, liveness, revocation and consumer result | Version changes, deadline missed, invalidation, output at or outside the strict radius or late evidence |

Keep receipt, complete validation, application use and acknowledgement distinct. A provisional alert may block work or retain a diagnostic. It may never publish or advance the trusted reference. With a missing final field discard the pending group and report the fault. For the existing diagnostic stream require the residue check without granting independent identity to it. A race with another response can leave the same prefix on both histories. Only independently supported event identity or a documented, complete ownership boundary can resolve it.

## Minimum new timing marks

Use one monotone calibrated reference or bound every clock conversion. Preserve all brackets and clock-generation IDs. The minimum sequence for resolving the largest observed gap follows.

1. Physical capture interval and source event ID, firmware record commit and supported handoff to the driver.
2. Driver acceptance, producer emission and buffer commit/release marks. Include the exact buffer sequence, event loss counters and flush invocation/return.
3. Earliest callback entry, lock acquisition, timestamp formatting and first and last pipe write. Preserve queue ownership and every dropped or short record.
4. Reader ingress, final byte, enqueue, dequeue, completion of individual checks, validated publication and any revocation.
5. Actual application use bracket on the consuming thread, version recheck, expiration decision and any later acknowledgement. Treat delayed logging as a separate path.

A missing intermediate mark leaves a combined interval. Report both branches on overlapping paths. Never add independent p95 values or infer CPU time from an elapsed bracket. Unavailable instrumentation is an explicit measurement limit. Require calibrated measurement overhead and independently recorded event tokens before attributing a delay to one component.

## Acceptance and stop conditions

- First replay generated normal, missing, duplicated, competing and corrupted groups, tied delivery, loss, timestamp rollback and changed-generation cases. Exercise exactly-on-threshold expiry and reverse ordering of terminal and group receipt. Require full independent decision parity and no provisional grant.
- Under a future separately authorized protocol, distinguish no-trigger, trigger-only, automatic-event-only and concurrent arms. Keep clocks, reference uncertainty, operating states, missingness rules, monitor start/end and held-out blocks fixed in advance. Preserve every failed and censored attempt. Independently verify that the physical event belongs to the intended counter pair.
- Measure the two objectives separately on the same denominator, including gaps. One asks when an observation becomes usable. The other asks what uncertainty remains at each real query. A stated percentile cannot be promoted to a hard worst-case bound.
- Stop a qualifying segment on unsupported scope, unresolved trigger, incomplete generation history, unbounded uncertainty, record loss, hidden queue ownership, timebase discontinuity or calibration failure. Do not restart the trusted clock until a genuinely new verified generation or an independently justified recovery. No observed availability result changes AP or UTC requirements.
