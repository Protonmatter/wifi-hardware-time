# B14.18A • How much of the application clock budget does the native fit consume?

19 December 2026 · [Protocol](EXPERIMENT-B14.18.md) · [Build and replay](REPLAY-B14.18.md) · [Independent event study](FINDINGS-B14.18B.md)

**The compiled fit is fast enough in this replay to retain the conditional ±500 µs opportunity.** With the slowest of three measured costs charged separately to each observation, the guarded fraction is 99.7929135% idle and 99.5672862% loaded. The loaded hour can absorb 677.0 µs of additional common delay in a retrospective calculation. The longest unsupported span remains 4.0291366 s. No strict ±100 µs live result is available.

## A1 • What runs natively

[anchor18.cpp](../verification/anchor18.cpp) is a standalone C++17 application-clock kernel with no network, device or clock-setting path. Its input is already joined evidence, ordered by the last mandatory receipt Q. A query interval is expressed as two affine endpoints. The kernel determines a new interval at Q and precomputes the distinct projections after each individual expiry. The replay front end shifts that plan to actual readiness and clips it at the next receipt. Knowledge of the next event's value cannot enter the current projection.

- Host time is a 10 MHz tick. H already includes the one-tick adjustment. Preserve the TSF/SoC words as unsigned 64-bit values. A zero quartet encodes revocation. Bound host ticks, derived deadlines and ready marks by the signed 63-bit maximum. The replay accepts 1–10,000 receipts and at most 16 live raw brackets at a receipt.
- Match the Python [rate law](../clock_observer/progression.py) over checked signed base-10⁹ arithmetic with six limbs. Each endpoint is picoseconds scaled by 4,999,999,800,000,000. Differences and comparisons stay integral. Overflow, inconsistent prefixes and invalid stream shapes refuse the stream.
- Reuse a compact prefix closure solely to detect contradictions. Refit surviving original observations at each cut. The prefix cannot tighten a published answer. An arriving receipt ends the old output immediately, even when the new worker is late. A completion tied with receipt, expiry or end gets no credit. Prior work still consumes serial time. A completed job can never retroactively fill a gap.
- The host-only case omits SoC edges. The simultaneous case uses the original 1,000,037–1,000,039 ps/count interval. The either-endpoint and ±10 µs models relax that assumption. J is the permitted phase difference over an interval. The primary case uses ±200 ppm and J=25 µs.

## A2 • Exact cross-checks

The [reference auditor](../clock_observer/validation18.py) reconstructs every active ID, both scaled endpoints, range and all six upper-exclusive crossing counts with [Python Law](../clock_observer/progression.py). Fixed slopes determine the full piece from those endpoints. Strict ±M at the exact midpoint requires width below 2M. A sufficient whole-µs guard requires width below 2M−1 µs. Longest gaps include startup and tail. Stale-at-receipt, explicit revocation, supersession, own expiry and session end have distinct counters. The first blocking edge decides, with session end before receipt before expiry at an exact tie.

The original [B14.17A](FINDINGS-B14.17A.md) data comprised 7,906 receipts, 7,902 timely observations, four revocations, 194 skips, 14 extra groups and 18 epochs. The same five sessions and all 81,103,990,302 sampler ticks are retained. At zero and 1 ms validation, all five models reproduced every earlier unexpired support, guard, piece count, exact-midpoint refusal and gap metric. That comparison includes **157,690 interval pieces** across repeated model cells. Additional generated cases stress signed endpoints, near-maximum words, ties, invalid dimensions, queue buildup, changed suffixes, contradictory and superseded observations. Historical admission is conditional on the upstream join. This comparison does not independently verify the physical capture.

## A3–A4 • Cost at each observation

Three fresh release-mode replays processed each recording in the same order. For a serial worker at receipt i, charge

~~~text
ready[i] = max(Q[i], ready[i−1]) + ceil(elapsed_ns[i] / 100) + 1
~~~

A new receipt can invalidate an in-flight answer. It cannot erase compute time already charged. Each run's measured completion vector was independently recomputed and fed back through the deterministic native and Python paths. Use the maximum elapsed time for each ID across the three runs as a fourth sensitivity, not a measured fourth pass or upper bound for future work.

The steady counter surrounds event validation, state preparation, the prefix consistency check, surviving-bracket fits and planning future expiry changes. Tokenization, process startup, data collection, original join, output formatting, admission scoring, cutoff counts, publication and downstream consumers are outside. The workload names describe the original recordings. No load was imposed on the tablet to recreate those conditions. Work percentiles use valid observations. The serial charge includes revocations.

| Original hour | Run | Fit p50 | p95 | p99 | Maximum | Guarded ±500 µs |
|---|---|---:|---:|---:|---:|---:|
| Idle | 1 | 5.4 µs | 6.5 µs | 9.8 µs | 70.0 µs | 99.7929873% |
| Idle | 2 | 5.9 µs | 7.0 µs | 9.5 µs | 242.4 µs | 99.7929652% |
| Idle | 3 | 5.1 µs | 6.2 µs | 9.3 µs | 51.1 µs | 99.7930279% |
| Idle | Per-ID maximum | 6.1 µs | 8.5 µs | 16.1 µs | 242.4 µs | **99.7929135%** |
| Loaded | 1 | 6.0 µs | 6.3 µs | 10.5 µs | 79.1 µs | 99.5673290% |
| Loaded | 2 | 5.8 µs | 6.3 µs | 9.4 µs | 170.2 µs | 99.5673559% |
| Loaded | 3 | 5.2 µs | 6.2 µs | 9.1 µs | 90.1 µs | 99.5673790% |
| Loaded | Per-ID maximum | 6.0 µs | 6.8 µs | 16.5 µs | 170.2 µs | **99.5672862%** |

No historical job queued or was superseded. A generated 1.05 s pause forces both behaviors. The three short sessions at the per-ID maxima credit 73.6016254%, 97.3596802% and 98.9642188%. The two hours clear the 99.5% threshold. They cannot establish a general pass across workloads. At strict ±250 µs with the guard, the hours reach 48.2071170% and 45.2358252%. Without a simultaneous relationship, the host-only guarded ±500 µs opportunity already falls to 98.7312572% and 98.1703054% at ideal receipt.

### Retrospective remaining delay

After inspecting the results we subtracted a common additional delay from each contiguous ±500 µs guarded support prefix in the per-ID maximum run. At every positive cutoff and its next tick the extra charge is shorter than the shortest gap to a subsequent receipt or end. No work is lost and no queuing is introduced at those values. Rerunning both paths at the boundary confirms the last pass and first miss against 199/200 of all ticks.

| Hour | Extra delay | Last pass, ticks | One tick later, ticks | Total ticks |
|---|---:|---:|---:|---:|
| Idle | 2,940.6 µs | 35,840,790,438 | 35,840,786,850 | 36,020,893,580 |
| Loaded | 677.0 µs | 35,860,369,352 | 35,860,365,770 | 36,040,572,023 |

The 683.5 µs earlier loaded allowance covered the whole common charge after Q. The new figure is **additional** time after the modeled fit. Neither is a latency percentile or service guarantee. With no added delay, only 2.425 seconds of loaded coverage remain above target across the hour. Validate the actual handoff and refusal distribution before advancing the operational clock.

## A5 • A separate fixed-lag consumer

[lag18.py](../clock_observer/lag18.py) issues an estimate for t at t+lag. It requires two adjacent admitted, unexpired samples in the current epoch around t. Intersect host time with SoC elapsed-time constraints. Project the earlier TSF forward and the later TSF backward, including bin and phase uncertainty. Intersect those bands. A new receipt still pending at issue, a known contradiction, an expired earlier bracket, a missing neighbor or a tail beyond the recording gives no answer. A later same-epoch point may veto the answer without tightening the pair. An exact zero-width bracket tie goes to the earlier pair. There were no such ties in the archive.

Each recording uses two 40 Hz grids. The primary grid starts at the sampler origin. The second starts 12.5 ms later. Keep every grid point including unsupported tails and charge the per-ID maximum schedule. Extra delayed-consumer cost is unmeasured. These are grid fractions, distinct from all-tick live coverage.

| Lag | Idle guarded ±250 µs | Loaded guarded ±250 µs | Idle guarded ±500 µs | Loaded guarded ±500 µs |
|---|---:|---:|---:|---:|
| 0 ms | 0% | 0% | 0% | 0% |
| 250 ms | 22.083646% | 21.826682% | 22.375142% | 22.350395% |
| 500 ms | 45.885039% | 45.016405% | 47.260626% | 47.169523% |
| 1,000 ms | 93.841787% | 91.866152% | 97.006607% | 96.806393% |
| 1,500 ms | **96.254962%** | **94.164938%** | 99.554427% | 99.284837% |

All 100 combinations of recording, phase law, lag and grid offset have zero **guarded** ±100 µs passes. The exact midpoint has a single pass, on the shifted loaded grid at 1.5 s with J=0, out of 144,162 queries in that cell. A 1.5 s wait helps ±250 µs substantially. It does not resolve physical phase. The zero-lag row requires two bracketing observations by design. The live estimator has no such future-neighbor requirement.

## Reproduction and limitations

An early three-pass timing set retained the same coverage decisions but failed clean binary identity. MSVC varied the generated name of an exception type in an anonymous namespace with the temporary build path. After naming the namespace, three independent builds matched. We retained the initial results separately and repeated all three measurements. Only the reproducible image is used above. Neither study changes the underlying station policy, hardware or application publication status.

- ARM64 executable SHA-256 `809b54ba85034c3f46adb064a2c97254a57a7383e78b6bba50bef637ea1dc5c5`
- Per-operation cost ledger SHA-256 `06d2f01aea004cc1aadc14b89edc33d52d74789c96204a99592a396ee278c611`
- Historical study SHA-256 `be5413ef99556919e1812ab71178149b512c8f3f550da1b8e67fa2e97c866978`
