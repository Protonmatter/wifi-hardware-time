# B14.5 • Can faster sampling support a 100 µs station clock?

18 December 2026 · [Plan](EXPERIMENT-B14.5.md) · [Procedure and math](CADENCE-B14.5.md) · [Interpolation control](INTERPOLATION-B14.5.md) · [Previous findings](FINDINGS-B14.4B.md)

**Hold, exit 3.** No tested configuration clears every gate. A fresh capture placed within ±25 µs of a known QPC instant could make 5 Hz interesting. The existing recordings do not supply that guarantee, and the current controller accepts at most 2 Hz. Neither Windows clock behavior nor network time accuracy can be inferred from this station-clock experiment.

## What the recordings establish

Rechecked five sessions at 10 MHz with 7,906 requests, 7,902 accepted reports and four late returns. The shortest original host half-width was 99.150 µs. Even with the earlier prefix refinement, **zero of 7,902** individual observations meet the strict bound at zero age after charging the jump and quantization allowances. This is a sufficient single-observation test. An intersection of several observations can be tighter.

| Observed quantity | Idle hour | Loaded hour |
|---|---:|---:|
| Accepted / attempted | 3,588 / 3,589 | 3,582 / 3,585 |
| Recorded skipped slots / late returns | 11 / 1 | 15 / 3 |
| Smallest raw placement half-width | 102.950 µs | 99.150 µs |
| Smallest prefix half-width | 100.050 µs | 99.150 µs |
| Pair available, p95 from submission | 34.8862 ms | 34.5198 ms |
| Analysis available, p95 from submission | 41.2203 ms | 41.0370 ms |
| Maximum analysis service | 143.5286 ms | 154.8133 ms |

### Can we justify lowering the rate allowance?

For each session test all earlier/later pairs without crossing discontinuities. There are 5,992,543 pairs across the five recordings. Each interval includes one 25 µs pairwise jump and 1 µs for the difference between TSF bins. The numbers below are **necessary minima**, in ppm, rounded up to one part per trillion. A smaller allowance contradicts at least one pair under the stated model. A larger one still needs justification.

| Rate test | Idle hour | Loaded hour |
|---|---:|---:|
| Pairs | 3,801,867 | 2,121,339 |
| About nominal, original host brackets | 43.223200 | 42.901105 |
| About nominal, also assuming simultaneous SoC capture | 86.957165 | 114.321156 |
| Best common center, same SoC assumption | 43.549289 | 70.249558 |
| Pairs excluded by ±100 ppm about nominal with SoC assumption | 0 | 2 |

The host-only intervals admit a common fixed rate within each hour. Under simultaneous capture and a +37 to +39 ppm SoC conversion, even a freely chosen common center needs appreciable variation. Two loaded pairs conflict with 100 ppm about nominal. An incorrect pairing assumption, skew, timestamp identity, a larger jump or irregular motion could produce that disagreement. These overlapping pairs were already screened for freshness using a relative prior. They cannot independently calibrate the oscillator. Keep the existing 200 ppm allowance.

## What an ideal new timestamp would buy

With 25 µs placement, 25 µs jump, 0.5 µs quantization and 200 ppm, the final supported center distance is **247.4749 ms** at 100 ns resolution. At zero age the maximum whole-nanosecond placement half-width is 74,485 ns. Evaluate all 10 million phases of a steady-state second. Immediate queries must already have received the observation. Settled queries need a guaranteed bracket delivered within 500 ms.

| Frequency | Ideal immediate | Ideal settled | Maximum placement for full immediate coverage at 200 ppm | Maximum whole ppm for full immediate coverage at 25 µs |
|---:|---:|---:|---:|---:|
| 1 Hz | 24.745% | 24.74499% | None | 49 |
| 2 Hz | 49.490% | 98.97998% | None | 98 |
| 4 Hz | 98.980% | 100% | 24.490 µs | 197 |
| 5 Hz | 100% | 100% | 34.486 µs | 247 |
| 10 Hz | 100% | 100% | 54.478 µs | 494 |

The minimum tested ideal frequencies for full coverage are 5 Hz immediate and 4 Hz settled. At 2 Hz, any positive placement window leaves some event phases waiting more than 500 ms for a guaranteed later tag, even with no added delivery cost. Without the deadline the 2 Hz retrospective rate ceiling at 25 µs is 197 ppm. The signed 43 ppm controls also show why short gaps can hide an incorrect 2 ppm nominal assumption.

## What changes when delivery takes time

Replay the observed costs sequentially at virtual slot times with **hypothetical** 25 µs placement. The table gives the percentage of elapsed virtual time with sufficient support at 200 ppm, including startup, losses and tail. Each entry shows **immediate / settled**. The target is at least 99.5% for each value separately. Packed schedules retain the observed service and rejection sequence. The stress case additionally restores skipped slots. Rates were tested at 1, 2, 4, 5, 10, 15, 20 and 40 Hz.

| Full analysis service | Idle | Loaded |
|---|---:|---:|
| 2 Hz packed | 43.143 / 92.567 | 43.244 / 92.589 |
| 4 Hz packed | 86.286 / 99.916 | 86.488 / 99.805 |
| 5 Hz packed | **99.829 / 99.916** | **99.786 / 99.805** |
| 5 Hz with recorded skips | **99.480 / 99.333** | **99.313 / 99.000** |
| 10 Hz packed | 99.562 / 99.000 | 99.585 / 99.054 |
| 40 Hz packed | 1.098 / 0.056 | 0.656 / 0.014 |

- **5 Hz alone** clears both time targets for both packed hours under both the pair-only and full processing definitions. The full processing simulations last 717.8 and 717.0 seconds. Neither is a new hour of observation. Reinstating the original skips leaves no frequency that passes both hours. At 5 Hz the longest unsupported immediate interval under that stress is 243.1475 ms idle and 239.5138 ms loaded.
- The 5 Hz interval is 200 ms. Only 47.4749 ms remains for the next delivery to avoid a loss of immediate support in steady operation. The observed p95 costs fit. The maxima do not. A lost slot also breaks the epoch.
- At 10 Hz the full processing timelines encounter 11 and 9 busy slots. At 40 Hz, 3,521 and 3,545 services exceed 25 ms. Strict revocation at a missed slot sharply reduces coverage. Pair-only packed immediate coverage at 40 Hz is still only 53.706% and 64.762%. This is a sensitivity to serial service and reset policy. Physical throughput at these rates is unknown.

### Would denser software interpolation suffice?

The [supplement](INTERPOLATION-B14.5.md) evaluates two possible clock histories that agree with the recorded tags at their respective latent capture times. On a generated 40 Hz QPC grid their separation exceeds 200 µs at **143,336 of 143,840** eligible idle instants and **142,873 of 143,682** loaded instants. Median half-separation is 110.299 and 115.402 µs. Gaps are excluded. At those differing instants no one answer can be within 100 µs of both histories. This conditional ambiguity persists even in the no-jump construction. More output points alone cannot distinguish the histories.

## Decision and verification

Treat 5 Hz as a design question only. First establish a supported, fresh TSF and QPC event pairing with bounded skew, timestamp identity, loss and reset behavior. Then establish the rate bound and worst delivery gap separately. The [controller](../../acquisition/persistent_sampler.py) allows 0.5–60 s spacing. Its floor is a software constraint. Leave it, the single outstanding request rule and the unresolved-I/O safeguards intact. The archived observations do not demonstrate sub-100 µs station precision, absolute AP phase, sub-millisecond NTP agreement or UTC accuracy.

The analysis used independent event sweeps for 1,920 coverage results and independent integer comparisons for 95,880,688 pair and rate decisions. A zero-length interval initially split a continuous outage. Ignoring it now preserves the full outage length. Regression tests cover that boundary and the numerical results of both studies were unchanged. Reversing the original inputs reproduces the historical aggregate. Duplicate and modified inputs are rejected. The earlier B14.4B results replay unchanged. No acquisition, clock adjustment, service change or controller modification was performed.
