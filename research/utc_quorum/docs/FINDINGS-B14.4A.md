# B14.4A • How long should a Windows residual correction last?

18 December 2026 · [Frozen plan](EXPERIMENT-B14.4A.md) · [Procedure and arithmetic](PERSISTENCE-B14.4A.md) · [Earlier Windows study](FINDINGS-B14.2.md) · [Separate radio evidence](FINDINGS-B14.3.md)

**Retain the adjustment-only baseline in both modes.** Five-second exponential decay limited the large error that prompted this experiment. It did not beat the baseline consistently on the development recordings or on six reserved historical periods. No residual correction advanced. The complete development and validation commands each exited 0 for sufficient comparison coverage. Physical UTC accuracy and the oscillator's absolute drift remain unknown.

## The event that prompted the test

B14.2 selected a +1.673912 ppm residual rate at B8 passive slot 4,220. The earlier correction held this rate for a minute. B14.4A instead tested an initial contribution that decays exponentially toward zero. Over a minute its integrated contribution is at most 1.673912 × 5 = 8.369560 µs. All methods below received the same incoming Windows adjustment updates. Values are signed observed minus predicted movement in µs.

| Horizon | Adjustment only | B14.2 adaptive | Decay 5 s | Robust slope | Slow plus transient |
|---|---:|---:|---:|---:|---:|
| 5 s | −2.148 | −10.518 | −7.438 | −2.172 | −7.447 |
| 30 s | −4.295 | −54.511 | −12.644 | −4.440 | −12.765 |
| 60 s | −5.196 | −105.631 | −13.566 | −5.487 | −13.832 |

Decay removed 92.065 µs of the adaptive minute error. Its remaining error was 8.370 µs larger in magnitude than adjustment alone. The one-second and twenty-second sensitivity cases gave −6.870 and −37.008 µs respectively. This incident was selected after B14.2 and helped shape the design. It cannot choose the decay constant or serve as a separate validation.

## Did the signal persist?

For each eligible start we tested whether the last five seconds of residual movement excluded zero after the measurement allowances. Where the direction was resolved, we compared it with the next observed residual interval. The future uses adjustment telemetry as it became available. These counts concern Windows relative to QPC.

| Cohort | Horizon | Pairs | Past unresolved | Future unresolved after a resolved past | Same direction | Reversal |
|---|---:|---:|---:|---:|---:|---:|
| B1 and B8 | 5 s | 1,811 | 1,792 | 16 | 0 | 3 |
| B1 and B8 | 30 s | 1,586 | 1,572 | 2 | 2 | 10 |
| B1 and B8 | 60 s | 1,340 | 1,332 | 0 | 1 | 7 |
| Reserved B9 | 5 s | 510 | 492 | 17 | 0 | 1 |
| Reserved B9 | 30 s | 360 | 359 | 1 | 0 | 0 |
| Reserved B9 | 60 s | 180 | 179 | 0 | 0 | 1 |

Across the 2,321 five-second pairs only 37 starting directions were resolved. Of those, 33 ended unresolved and four reversed. No pair had a resolved continuation in the same direction. These are overlapping starts, often near the same adjustment change. Four reversals do not establish a general reversal law. At 100, 110 and 120 s all starting directions on eligible development pairs were unresolved. B8 had no worker support at those longer horizons.

The confirmation rule required two recent five-second rate intervals excluding zero with the same sign. It applied **zero corrections on the 8,781 scored pairs** and tied the baseline throughout. A separate raw-data check found one confirmation among 2,398 prepared starts, at the final slot of the sixth B9 period. No later observation was available there. The tie gives us no evidence of benefit from acting on a confirmed signal.

## Model selection and the reserved comparison

The B1 desktop, B1 worker-label and B8 passive recordings were already known. Their 1,858 pre-cut forecasts reproduced the three B14.2 decision digests. The new study fixed its choice on these data and wrote a development artifact. Before reading B9 the validation command regenerated that artifact and required exact byte agreement. The six B9 periods were previously collected for consumer latency and held out of B14.2 residual selection. They are historical, same-host evidence. No new load or acquisition ran.

Each cell compares one recording at 5 or 60 s on identical starts. Every candidate had to lower point p95, avoid worsening the upper p95 or maximum error, and record more paired wins than losses **in every cell**. The open forecast freezes adjustment information at the cut. Assisted reconstruction uses updates arriving during the window. Each mode chose its own fallback. No B9 result could replace that choice.

| Correction | Open development cells passed / 6 | Assisted development / 6 | Open B9 / 12 | Assisted B9 / 12 |
|---|---:|---:|---:|---:|
| Five-second decay | 0 | 0 | 2 | 0 |
| Median of 21 slopes | 2 | 0 | 3 | 0 |
| Robust slow rate plus transient | 0 | 0 | 1 | 0 |
| Two-block confirmation | 0 | 0 | 0 | 0 |

The B9 columns describe the predeclared methods after the baseline choice was locked. At the two decision horizons the five-second decay won 288 assisted comparisons and lost 402 on B9. In the open experiment it won 317 and lost 373. A few favorable cells cannot support a general selection.

### Minute-scale assisted discrepancies

Absolute point-error p95 in µs. All six B9 periods supplied 85, 60 and 30 comparisons at 5, 30 and 60 s respectively. Only B1 and B8 can supply the longer tests after training.

| Recording | Pairs | Adjustment only | B14.2 adaptive | Decay 5 s | Robust | Slow plus transient |
|---|---:|---:|---:|---:|---:|---:|
| B1 desktop | 390 | 0.909 | 1.913 | 0.953 | 1.453 | 1.638 |
| B1 worker label | 390 | 0.335 | 0.534 | 0.336 | 0.473 | 0.541 |
| B8 passive | 560 | 4.163 | 4.915 | 4.206 | 3.932 | 3.991 |
| B9 1 · idle | 30 | 0.185 | 0.363 | 0.179 | 0.342 | 0.362 |
| B9 2 · loaded | 30 | 1.832 | 1.902 | 1.855 | 1.841 | 1.977 |
| B9 3 · loaded | 30 | 3.972 | 5.412 | 4.092 | 4.974 | 4.864 |
| B9 4 · idle | 30 | 0.184 | 0.639 | 0.200 | 0.572 | 0.623 |
| B9 5 · idle | 30 | 0.152 | 0.417 | 0.154 | 0.353 | 0.406 |
| B9 6 · loaded | 30 | 4.383 | 4.570 | 4.399 | 4.532 | 4.551 |

The robust slope improved B8 point p95 from 4.163 to 3.932 µs. Its upper p95 rose from 5.784 to 5.868 µs and the maximum grew from 8.499 to 9.001 µs. On B9 period 3, decay reduced the B14.2 maximum from 12.108 to 4.657 µs, still above 3.980 µs for adjustment alone. The B9 periods are sequential, use a different read strategy and have overlapping windows. These differences cannot establish a causal effect of load.

## Holdover consequence

The empirical allowance uses six past blocks relative to the persistent rate and a 2 ppm minimum. It also charges the bounded contribution of a transient. For an illustrative 127.026 µs initial guard, the median last valid age of the baseline calculation was 136.487 s in every recording. The imposed floor drives that number. No live publication acquired that lifetime.

At 60 s all 1,340 development and 180 reserved assisted comparisons for decay fit the illustrative capacity and movement checks. Without incoming adjustment changes the same two checks were met on only 803 of 1,340 and 149 of 180 respectively. Each comparison concerns local Windows movement. Coverage of a past assisted residual does not justify an open UTC prediction.

In the hidden-future controls, the same visible +20 ppm history precedes a future clock at either −100 or +100 ppm. After five seconds the earlier constant fit misses by −600 or +400 µs. Five-second decay changes those errors to **−563.212 or +436.788 µs**. Both exceed the 400 µs application cap, even with an exactly correct initial timestamp. The estimate reduces one error while increasing the other. Decay cannot supply information about an invisible reference.

## Verification and next decision

- The 7,731 development pairs and 1,050 reserved pairs produced 158,058 method scores across nine laws and two modes. A separate 75-digit reconstruction from raw wall brackets and cumulative moments of adjustment changes reproduced every point-error median, absolute p95, maximum and directional count. The comparison used the original first seven B9 reads and excluded the eighth witness.
- Independent arithmetic covered 12,000 integration cases, 48,000 endpoint perturbations and 12,000 first-invalid boundaries. The 108 overlapping B14.2 method and horizon summaries matched. An altered development choice, a changed B9 receipt and an existing output were rejected. All 866 timing tests and 58 frozen regressions passed.
- Keep the existing 100 ppm nominal envelope, absolute fitted-motion charge, expiry, voting and Windows clock owner. Neither the inferred Windows rate nor a Qualcomm counter was used as UTC truth. The [B14.3 SoC findings](FINDINGS-B14.3.md) remain separate.

The scarce input is a repeated, independently resolved change. Before fitting more decay constants, design an observation that narrows the time at which a Windows adjustment became effective. A future study should freeze its parameters before collecting new data, separate the training and scoring periods, and use the [independent reference requirements](HARDWARE-B14.1.md) for any physical claim.
