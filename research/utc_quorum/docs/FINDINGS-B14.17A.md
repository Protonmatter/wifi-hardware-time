# B14.17A • How long can the station clock support an application?

19 December 2026 · [Plan](EXPERIMENT-B14.17.md) · [Derivation and reproduction](ANCHORS-B14.17A.md) · [UDP control](FINDINGS-B14.17B.md)

**Keeping unexpired observations helps at ±500 µs. A strict ±100 µs causal guarantee is impossible at every exposed tick under the tested simultaneous model, even without a phase step.** The stronger [terminal-rate result](#stronger-result-after-reviewing-the-one-narrow-observation) changes the conclusion from one about a particular estimator to one about what these observations can distinguish.

## A1 and A4 • What an application could have seen

Replay of five already studied sessions, 7,906 operations, 7,902 timely observations, four revocations, 194 skipped slots, 14 extras and 18 epochs. A receipt Q includes all mandatory records. The three-second lifetime starts at submission. Drop each older observation independently and rebuild from the surviving original brackets. An expired anchor cannot narrow the answer through a saved fit. With no added delay the 7,902 windows split into 15,782 pieces. At a fixed 1 ms validation delay there are 15,756 pieces. The old answer stops at the new receipt in either case.

Fractions below count all 10 MHz sampler ticks, including startup, skips, gaps and revocation. All use the simultaneous TSF/SoC model, a 200 ppm base-rate cap, a 25 µs phase-difference allowance J and a one-count TSF bin. Q is an ideal availability comparison. “Full” keeps every earlier observation in the same epoch as a sensitivity check. It violates the proposed individual age rule.

| Hour | Strict radius | Latest at Q | Unexpired at Q | Full at Q | Unexpired at Q + 1 ms | Longest refusal at Q, unexpired |
|---|---:|---:|---:|---:|---:|---:|
| Idle | 250 µs | 39.637353% | 48.456527% | 50.467959% | 48.357029% | 3.0604165 s |
| Loaded | 250 µs | 36.571066% | 45.483768% | 47.821897% | 45.384851% | 5.5366269 s |
| Idle | 500 µs | 97.403668% | 99.794690% | 99.836711% | 99.695081% | 2.0801589 s |
| Loaded | 500 µs | 96.441986% | 99.570327% | 99.727006% | 99.470939% | 4.0291235 s |

The loaded 1 ms result would rise to 99.627618% with full retention. That apparent pass depends on admitting expired influence. All five timing models, all three retention choices and both delays give zero ticks with radius strictly under 100 µs. The conditional widths measure information available in this model. There is no independent station or UTC error measurement.

## Additional sensitivity • What is the actual delay margin?

We specified a [second calculation](DEADLINE-B14.17A.md) after seeing the 1 ms result. Below is the last **fixed** receipt-to-validation delay that still credits 99.5% of all sampler ticks under strict ±500 µs. The second number includes an extra 0.5 µs guard for rounding a midpoint to whole microseconds. Each finite entry passes, and adding 100 ns fails. The three short sessions miss even at Q.

| Conditional model | Idle, µs (midpoint / guarded) | Loaded, µs (midpoint / guarded) |
|---|---:|---:|
| Host brackets alone, J=25 | misses at Q | misses at Q |
| Simultaneous, J=25 | 2,958.4 / 2,947.3 | **707.6 / 683.5** |
| Either endpoint, three-count relaxation, J=25 | 2,912.1 / 2,899.6 | 538.5 / 515.3 |
| Signed ±10 µs skew, J=25 | 2,888.7 / 2,877.6 | 440.9 / 416.7 |
| Simultaneous, J=0 | 3,490.9 / 3,482.6 | 1,730.4 / 1,711.5 |

Host brackets alone credit 98.745832% idle and 98.186329% loaded at Q. The 707.6 µs result therefore depends on a relationship between the two counters. It gives a useful benchmark for a future replay with actual per-event completion marks. It is neither a dispatch percentile nor a future deadline guarantee.

## A2 and A3 • Can a smoother clock solve the 100 µs problem?

At each query we exhibit two admissible histories with identical observations through that query. They need not share later observations. Each historical segment admits continuous base-rate constructions at K=800 ppm/s, capped at 200 ppm. Compare their station times at the same QPC tick. A separation ≥200 µs precludes a common estimate with error strictly below 100 µs. An equality leaves only a midpoint at exactly 100 µs. We use exact comparisons and reduce each verified translation by 1 ps.

| Alternative continuations after the last observation | Exposed ticks that preclude the guarantee | Share of 80,922,360,524 |
|---|---:|---:|
| Nominal rates, J=0, translated capture instants alone | 78,492,017,458 | 96.996698% |
| Opposite capped ramps at K=800, J=0 | 80,869,473,119 | 99.934644% |
| Same ramps with one admissible +25 µs step | 80,922,360,524 | 100% |

The first comparison was added after review. Seventeen epochs allow at least 200 µs common translation. The remaining loaded epoch has 243 observations, 198.299999 µs shift and 2,430,343,066 exposed ticks. The ramps exclude another 2,377,455,661 of those ticks. The 52,887,405 ticks left open do **not** have a demonstrated ±100 µs solution. The exposure denominator omits 181,629,778 unavailable ticks from the total 81,103,990,302. The witness is a pointwise limit on any causal estimator using just the specified inputs and assumptions. It does not predict how often a real clock will be wrong.

With J=25, the necessary lower limits on K from adjacent averages are 87.218069 and 140.983695 ppm/s (idle and loaded). Constructive sufficient values round up to 470 and 711 ppm/s. The gap is unresolved. With J=0 a constant-rate fit also fails in both hours. Nominal extension after a sample is a different hypothesis from nominal rate throughout the past. Neither K=800 nor 1,600 improves any tested coverage count over the unexpired estimator. A generated word that reads 70 µs low can still pass a consistency check and exclude truth for 222.5 ms. Correct identity and freshness remain prerequisites.

### Stronger result after reviewing the one narrow observation

The [terminal-rate supplement](TERMINAL-B14.17A.md) closes the open ticks above without a phase change. In the exceptional epoch the first 203 observations still admit 217.399999 µs of translation. Observation 204 reduces this to 198.299999 µs. For each of the remaining 40 prefixes, including that observation, two possible continuous rates vary within the last measured interval but integrate to the same counter increment. They end at +50 and −50 ppm and continue from their own event times. The exact minimum separation at receipt is **200.24580371995 µs**. It increases afterwards.

All 40 modified interval pairs preserve their integrals. Their peak absolute rate and slew are bounded by 113.191994 ppm and 331.684508 ppm/s. All earlier unchanged segments stay within the original 200 ppm and 800 ppm/s assumptions. This is a Lipschitz rate with corners. The [derivation](ANCHORS-B14.17A.md#the-last-observed-interval-can-hide-a-different-terminal-rate) and independent rational check agree. For each of the **80,922,360,524 exposed ticks** there is now a pair that rules out a strict ±100 µs guarantee under J=0. The result also applies to the subset exposed after validation. No single pair is asserted to work for every tick.

## A5 • What observation would change the result?

An independently identified event must constrain **absolute placement** and be available early enough to replace the last event. Under ±25 µs placement, J=25, a 0.5 µs bin radius, K=800 and 23 ms total delivery plus validation, these are illustrative design budgets on a 100 ns grid.

| Independent initial rate bound | Last usable age | Largest spacing charged through delivery | Spacing for one missed event | Extra events inside 1 s / 2 s |
|---|---:|---:|---:|---:|
| ±200 ppm | 247.4999 ms | 224.4999 ms | 112.2499 ms | 4 / 8 |
| ±25 ppm | 343.2031 ms | 320.2031 ms | 160.1015 ms | 3 / 6 |
| Exactly nominal | 372.4999 ms | 349.4999 ms | 174.7499 ms | 2 / 5 |

The 432 generated scenarios retain the strict tick, loss and spacing rules. With perfect placement and no extra frequency evidence, the 200 ppm model still runs out at 372.4999 ms. Even a clean 2 Hz stream cannot continuously cover the intervening half second with this single-event rule. Keep the present acquisition ceiling. Seek an independently timed, same-event reference with calibrated phase and generation identity before spending effort on a faster estimator for ±100 µs. A native implementation remains a separate testable opportunity at ±500 µs.

## Reproducibility and disposition

The parent B14.16A generated and historical reports reproduced exactly. Independent calculations matched 450 triples of support, guard and longest refusal, 120 exclusion totals, 120 smoothness comparisons and 50 delay records. All primary results survived the supplemental calculation. No policy change, actual publication of time, capture, service change, AP qualification, UTC qualification or experimental hold release.

- Generated SHA-256 `71b7cf8379ca9cebdd7e463c112957f002df3a6e58149c612284e9e32bc9b9d7`
- Historical SHA-256 `cf6bfd6ffc16f5caddbc36cd066546dd289796682706e71b2a59531639fa010c`
