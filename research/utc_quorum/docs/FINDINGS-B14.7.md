# B14.7 • Native handoff under active and quiet conditions

18 December 2026 · [Plan](EXPERIMENT-B14.7.md) · [Quiet-period supplement](QUIET-B14.7.md) · [Runbook](HANDOFF-B14.7.md) · [Capture identity](FINDINGS-B14.6A.md) · [Delivery](FINDINGS-B14.6B.md)

**Software controls passed. Historical hold, exit 3.** The offline ARM64 worker returned a complete generated transaction in 6.6 µs at p95 in the back-to-back test. After a deliberate 200 ms quiet period the p95 was 102.8 µs. All 7,920 historical report groups remained ineligible. These are separate questions about software latency and physical evidence. No station-clock or UTC accuracy was measured.

## What was built

The [native worker](../verification/station_handoff.cpp) accepts copied events through a bounded condition-variable queue. It tracks one operation at a time, joins the controller and diagnostic branches and requires a final gate and a current read. [The Python reference](../clock_observer/station_handoff.py) uses exact integers. The two implementations must agree on status, unresolved ownership, center, placement radius and uncertainty numerator. No live acquisition, firmware command, OS time adjustment, clock board or application publication path was added.

B14.6A showed why the handoff must preserve more than a timer value. Even when every SoC sample time was fixed, modeled TSF origins differed by 195.800 µs idle and 188.200 µs loaded. The new model requires signed TSF-minus-SoC skew, calibration allowance, source and timer identity, a matched full-width token and affirmative fresh-event evidence. An incrementing counter, the low-word residue and rapid delivery cannot supply these properties.

B14.6B found that the processing mark preceded arrival of the last timing record 54 times. The new owner accepts either order and waits for both. It never treats the reader's arrival stamp as a completed validation. A processing stamp, a successful controller response and an observed firmware sample remain distinct facts.

## Replay of the original five recordings

The [replay](../verification/handoff_study.py) reused the pinned verifier, checked byte identity and timing order, and matched the original report tick to the complete group. Extra groups entered the refusal test without a permit. The historical origin is independent of any synthetic proof flags. No host sequence was treated as a firmware echo.

| Source | Scheduled | No hardware proof | Late | Unassigned | Last record after processing | Eligible |
|---|---:|---:|---:|---:|---:|---:|
| Short idle 1 | 146 | 146 | 0 | 0 | 3 | 0 |
| Short idle 2 | 289 | 289 | 0 | 0 | 3 | 0 |
| Short idle 3 | 297 | 297 | 0 | 0 | 1 | 0 |
| Idle hour | 3,589 | 3,588 | 1 | 6 | 27 | 0 |
| Loaded hour | 3,585 | 3,582 | 3 | 8 | 20 | 0 |
| **Total** | **7,906** | **7,902** | **4** | **14** | **54** | **0** |

All 7,906 responses still contain 100 zero bytes. The 7,902 scheduled observations that passed the earlier offline sample screen lack the physical evidence required here. The replay also reproduced 29 pair-receipt and 40 full-processing misses at the 47.475 ms sensitivity across the two hours. Original skips and late observations were preserved. No new tag was inserted. The earlier 99.333250% and 98.999875% settlement ceilings still apply to those virtual 5 Hz schedules with their recorded gaps.

## Differential verification

- 4,312 generated traces were evaluated in both synthetic and archive modes. The synthetic model accepted 627, declined 3,685 and reported 170 unresolved ownership states across the test population. No injected trace succeeded in archive mode. These are constructed controls, not rates of occurrence.
- Every one of the 120 permutations of the five tied branch events was tested. Ten preserve both required internal orders. Further cases include a 2³² low-word alias, all 15 individually missing proof bits, one-nanosecond placement boundaries, the last permitted age tick, deadline equality, loss, cancellation, late terminal, reversal, mismatched epochs, replaced generation, duplicate entries and saturation.
- The first differential run disagreed on four refusal reasons after a trailing fault. Both sides refused. The native worker now checks the complete submitted envelope before returning a decision, with a dedicated regression for each case. A separate rational test corrected an odd-width comparison to charge the farther endpoint of a rounded interval.
- Final parity covered 8,624 generated decisions and 7,920 archive decisions with zero mismatches. The control has a successful path without making operational credentials available. A failed operation with no verified terminal remains pending. Each generated case is isolated, so the test cannot establish recovery or token uniqueness across a real device lifetime.

## Native timing on this Surface

The first 10,000 active handoffs measured 4.2 µs median, 6.6 µs p95, 11.3 µs p99 and 80.9 µs maximum. That loop can keep both threads runnable. We froze a [supplement](QUIET-B14.7.md) and repeated the active measurement with the final executable, then measured another 300 operations after deliberate inactivity using that same build. The original and final decision outputs matched after accounting for source and protocol fingerprints.

All times below are **microseconds**. The active and quiet populations are separate. The worker receives eight generated events, performs the checks and returns a synthetic result. Dispatch starts immediately before handing the first event to the channel. Each column is computed directly from elapsed measurements.

| Final build, dispatch to | Count | Median | p95 | p99 | p99.9 | Maximum | Over 100 µs | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Active, first handling | 10,000 | 0.4 | 3.2 | 4.6 | 8.0 | 23.2 | 0 | 0 |
| Active, decision complete | 10,000 | 4.9 | 6.2 | 7.0 | 20.1 | 32.5 | 0 | 0 |
| Active, result returned | 10,000 | 5.2 | 6.6 | 10.6 | 24.9 | 63.8 | 0 | 0 |
| Quiet, first handling | 300 | 13.9 | 39.8 | 82.0 | 203.1 | 203.1 | 3 | 0 |
| Quiet, decision complete | 300 | 25.7 | 79.9 | 140.9 | 404.5 | 404.5 | 6 | 0 |
| Quiet, result returned | 300 | 40.5 | 102.8 | 218.3 | 568.0 | 568.0 | 18 | 0 |

Each active batch included 100 warmups and 2,000 measured calls. Each quiet batch included five warmups and 60 measured calls. The quiet return p95 values were 98.0, 138.1, 93.4, 95.3 and 91.3 µs. All five batches contained at least two returns over 100 µs. The pooled p95 uses all 300 observations. At this sample size p99.9 is the maximum.

### Producer wake-up was a different delay

The quiet test scheduled a target 200 ms after the preceding return. It waited on the producer, then measured actual dispatch and the final return. The intentional wait is excluded from both metrics below. This is a relative quiet-period test without cadence catch-up.

| Quiet producer timing | Median | p95 | Maximum | Over 2 ms |
|---|---:|---:|---:|---:|
| Target to actual dispatch | 2.0925 ms | 14.8907 ms | 15.4492 ms | 161 of 300 |
| Target to returned result | 2.1264 ms | 14.9509 ms | 15.4936 ms | 165 of 300 |

The slowest target-to-return case paired 15.4492 ms of producer lateness with just 44.4 µs after dispatch. The slowest handoff after dispatch was another case with 568.0 µs of handoff and 3.3537 ms of prior lateness. The recorded endpoints distinguish these paths. They cannot identify the timer policy, scheduler, power state or cause. No system timing settings were changed.

## Decision

Keep the native worker as an offline reference for further integration testing. All final post-dispatch calls were below 2 ms in this sample. A claim of reliably sub-100 µs handoff after inactivity would contradict 18 of the 300 measurements. A claim of sub-100 µs physical station accuracy or independent UTC accuracy would require external evidence.

The software trial receives preformed events and declared proof bits. It excludes live device submission, I/O completion, clock acquisition, ETW transport, decoding, proof establishment, persistent logging, application-clock publication and independent timing validation. Its synthetic clock coordinate does not advance with real CPU execution. No portion of this measured duration can simply be subtracted from a B14.6B request or directly compared to a different B13 lookup.

The next useful offline experiment would separate a sleeping, periodic producer from an already available notification source, instrument publication and consumption on the same live host counter, and test realistic evidence validation, loss and backpressure. Hardware use remains conditional on the [B14.6A evidence requirements](IDENTITY-B14.6A.md) and existing acquisition holds.
