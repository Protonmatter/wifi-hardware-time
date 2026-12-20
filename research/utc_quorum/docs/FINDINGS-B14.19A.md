# B14.19A • Can the application use the station estimate in time?

19 December 2026 · [Protocol](EXPERIMENT-B14.19.md) · [Reproduction](REPLAY-B14.19.md) · [Physical evidence](FINDINGS-B14.19B.md)

**The native handoff retained the conditional ±500 µs opportunity in the two hour recordings.** In the final competing-reader trial, 7,170 first readers obtained a valid estimate and four explicit revocations withheld it. The loaded recording retained 99.566431% guarded time coverage and still had a 4.0291538 s gap. The protocol's original exclusive reader lock caused widespread refusals in stress. Two exploratory follow-ups separated reader contention from a race in invalidation.

## A1 • Scope of the measurement

The [C++17 harness](../verification/handoff19.cpp) integrates the [B14.18 station estimator](FINDINGS-B14.18A.md) with the board, domain, publication, nonblocking lookup and final-use checks from the [B13 contract](FINDINGS-B13.1.md). It has its own station time domain and makes no UTC claim. The Python application clock and operating defaults remain unchanged.

Five recordings retain 7,906 ordered receipts, 7,902 timely observations, four revocations, 14 extra groups, 194 skips and 18 epochs. Q is the last required receipt. H includes the extra upper tick. Maintain simultaneous readings, ±200 ppm rate, 25 µs net phase allowance, one-count bins and the same 1,000,037–1,000,039 ps per SoC count. A 0.5 µs rounding allowance means the strict ±500 µs test requires width below 999 µs. A change of counter relationship requires fresh scoring.

The timer starts at injection of each preloaded, joined observation on this ARM64 host. Native elapsed marks cover invalidation, consistency checking, exact fitting, planning every individual expiry, frame installation, notification, a separately awakened reader, lookup, validation and the caller's end mark. The final identity load and deadline comparison follow that mark. Appending output, waiting for an acknowledgement and preloading the next observation are outside. A condition variable wakes the consumer. The worker waits for the reader to finish before injecting another record.

These are actual local handoff durations on an accelerated replay. The original radio, physical event, OS-to-process delivery, decoding, upstream group join and an external consumer's action are outside. The idle and loaded labels describe historical recording conditions. No continuous on-air hour or deployment was attempted.

## A2 • Identity, expiry and validation

A generation contains a board identity, monotonic ID, station epoch and a set of owned affine intervals. Each earlier submission expires at L+3 s. At that tick the next recomputed suffix replaces the old one without waiting for a timer. A reply issued on the old suffix fails at the boundary even if the new suffix also qualifies. The board rejects cross-domain, stale, changed, reversed and tampered replies. An old producer cannot install over a newer generation.

The [Python auditor](../clock_observer/board19.py) independently reconstructs every band and strict crossing, active IDs, read-time projection, epoch, suffix and first failing guard. Each native elapsed mark maps to Q + ceil(ns/100) + 1 on the historical 10 MHz axis. No measured caller completion crossed the next original Q. The verifier refuses an incompatible trace rather than feeding an old result into a new generation. Each receipt truncates the preceding schedule. That is the offline scoring policy. The board itself cannot act before its generation transition.

Three measures answer distinct questions.

1. **Published** counts eligible ticks beginning at the post-install stamp inside the writer lock. A lock may still be held.
2. **After first call** also subtracts the measured once-per-generation time through the caller end, even on refusal. It is a timing sensitivity.
3. **First success required** additionally gives no credit to the entire generation if the first read failed. It assumes no retry. This conservative schedule does not claim a real reader succeeded on every credited tick.

Each counts all original ticks including startup, gaps and tail. The three-pass sensitivity uses the largest elapsed offset at each observation, and requires all three first reads to succeed for the final measure. Percentiles are nearest rank. Refusals have their own elapsed marks. A busy result can precede observation of a revocation.

## A3 • Primary result

| Original recording | End p95 across per-ID maxima | End maximum | Guarded published time | First success required | Longest refusal |
|---|---:|---:|---:|---:|---:|
| 146 requests | 23.4 µs | 118.8 µs | 73.601512% | 73.601128% | 2.1355095 s |
| 289 requests | 29.7 µs | 229.5 µs | 97.359378% | 97.358343% | 4.2852064 s |
| 297 requests | 45.1 µs | 226.4 µs | 98.963908% | 98.962894% | 1.9464156 s |
| Idle hour | 19.7 µs | 184.7 µs | 99.792728% | **99.792163%** | 2.0802044 s |
| Loaded hour | 19.6 µs | 1,119.1 µs | 99.567077% | **99.566401%** | 4.0291609 s |

The three active passes checked 47,346 projected pieces. The two hours clear 199/200, and all three shorter records miss. The earlier 677.0 µs figure applied to an **additional uniform delay** after the previous fit costs. A 1,119.1 µs individual outlier and a passing hour are consistent. Do not subtract the previous fit again. The loaded hour's conservative guarded ±250 µs support is 45.234945%. No guarded ±100 µs estimate passed.

A separate 100-event generated 200 ms quiet-interval control returned 100 usable replies. From injection to caller end, p50 was 130.9 µs, p95 299.0 µs, p99 996.3 µs and maximum 2,501.3 µs. It excludes the requested sleep and its scheduling lateness. The largest installation offset was 2,488.0 µs. This CPU-only check gives no cadence, radio or real-time scheduling guarantee.

## A4 • What failed under contention

An additional reader repeatedly looked up and validated the current board, yielding between attempts. It did not hold the notification lock. The ordinary reader made one attempt after each publication. With exclusive try-locks, availability of the publication diverged sharply from successful access. The original loaded stress run had 2,920 busy results, 663 successes and two observed revocations. Guarded published time was 99.564210%. Requiring the first read to succeed left **18.440805%**. An application might retry, but that behavior and its delay are unmeasured.

We then specified a [paired comparison](READERS-B14.19A.md). Only the frame synchronization policy and generated self-test changed. Readers share access. Writers remain exclusive. Each hour was run twice with order reversal.

| Contending hour | Exclusive busy | Shared busy | Exclusive first-success time | Shared first-success time |
|---|---:|---:|---:|---:|
| Loaded, block 1 | 2,922 | 0 | 18.445190% | 99.563141% |
| Idle, block 1 | 2,798 | 0 | 22.015304% | 99.787826% |
| Loaded, block 2 | 2,933 | 0 | 18.053999% | 99.562695% |
| Idle, block 2 | 3,089 | 0 | 13.856832% | 99.788715% |

Across 14,348 attempts per policy, exclusive access returned 11,742 busy results, 2,603 successes and three observed revocations. Shared access returned 14,340 successes and eight revocations. Every competing comparison passed the exploratory rule. The longest first-success refusal fell from 62.9914345 s to 4.0291498 s. Duration and count have different denominators.

## A5 • Invalidate before the frame lock

The shared run also exposed a safety issue. A 4.2754 ms publication spent 4.2674 ms before invalidation completed. The original writer could wait behind an existing reader before changing the generation. A previously validated reply could still complete successfully during that wait, while historical scoring already cut the old answer at Q.

The [ingress experiment](INGRESS-B14.19A.md) reproduced this ordering under a forced interleaving and moved the generation transition ahead of any frame-lock wait. A writer-only mutex serializes that transition with the final commit check. Readers reject a frame whose ID differs from the current generation. With an older frame pinned by another reader, the corrected variant refused lookup, validation and final use of the old generation. A superseded writer failed to commit. Recovery after release succeeded. The [implementation](../verification/ingress19.py) generates temporary variants from pinned source, preserving each earlier trial.

| Corrected board | First success / attempts | Generation p95 / max | Install p95 | Caller end p95 / max | Guarded first-success time |
|---|---:|---:|---:|---:|---:|
| Idle, active | 3,588 / 3,589 | 0.2 / 0.6 µs | 9.1 µs | 15.8 / 76.6 µs | 99.792319% |
| Loaded, active | 3,582 / 3,585 | 0.2 / 0.5 µs | 9.2 µs | 16.5 / 176.7 µs | 99.566636% |
| Idle, competing | 3,588 / 3,589 | 0.4 / 11.6 µs | 12.3 µs | 19.4 / 147.5 µs | **99.792144%** |
| Loaded, competing | 3,582 / 3,585 | 0.3 / 2.7 µs | 12.1 µs | 20.4 / 90.5 µs | **99.566431%** |

The new generation becomes authoritative at the atomic change. The generation column is an elapsed mark just after the transition. An old reply may still be visible between physical receipt and that change. The measurement harness cannot guarantee a bound on that interval. A successful call establishes validity through the observed end mark with an ensuing generation check. It gives no protection against replacement or expiry during an unrelated later action. The challenger reads were load generators, not a complete log of all interleavings. No fairness, lock-freedom or tail bound is established.

**Decision.** Carry the early generation change and shared-read approach into a continuous producer test. Measure preemption before ingress, real delivery cadence, multiple independently scheduled consumers, admission at use, consumer starvation and explicit gaps. Retain the previous path as a negative control. Do not qualify the station clock, Wi-Fi hop, AP or UTC from this result.
