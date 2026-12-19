# B14.4B • Can host latency locate the Qualcomm timestamp?

18 December 2026 · [Design](EXPERIMENT-B14.4B.md) · [Replay procedure](PHASE-B14.4B.md) · [Supplemental bound](PHASE-BOUND-B14.4B.md) · [B14.3](FINDINGS-B14.3.md)

**Keep the sub-100 µs claim on hold.** The recorded command-to-report width helps explain changes in a timing proxy. It cannot identify the instant of the hardware read. A second limitation remains even if the read were known. Halfway between the typical one-second observations, the current v3 interval calculation would still be too wide at most events under the tested clock model.

The study reused the five October 10 sessions, including 7,902 accepted reports from 7,906 submissions on one Surface Pro 11. Four late reports remained rejected. It issued no hardware requests. The data are familiar from earlier studies. The new comparisons are exploratory, with weights frozen before testing on later observations.

## What actually took time

These times are measured at the host. Each cell is median / nearest-rank p95 in µs. Only the first four rows form one serial chain. Completion and receipt can run alongside it. Medians of individual stages do not generally add to the median of the total.

| Host interval | Idle hour | Loaded hour |
|---|---:|---:|
| Submission → command log | 30.9 / 47.0 | 29.7 / 37.3 |
| Command log → report log | 224.6 / 579.3 | 243.7 / 595.0 |
| Report log → first receipt | 22,888.3 / 34,406.6 | 22,798.1 / 34,077.0 |
| First receipt → final delay receipt | 150.4 / 219.7 | 150.5 / 231.6 |
| Submission → observed I/O completion | 4,096.0 / 6,084.8 | 4,229.8 / 5,632.6 |
| I/O completion → controller receipt | 5,299.1 / 6,013.0 | 5,400.2 / 6,052.5 |
| Submission → original counter pair available | 23,310.8 / 34,861.4 | 23,245.5 / 34,518.3 |
| Submission → complete diagnostic data | 29,738.0 / 41,213.9 | 29,695.7 / 41,030.7 |

Every accepted report log preceded observed I/O completion. In 54 cases across five recordings the final delay receipt came after the schedule processing mark. Waiting for complete inputs matters. Even a faster ETW delivery path would leave the location inside the original capture window unresolved. Of 7,902 command-to-report intervals, 214 were under 200 µs and none were under 150 µs.

## What the models learned

The target is a **change** in command-to-capture delay estimated from successive SoC increments and command times. It assumes simultaneous sampling and a conversion range of +37 to +39 ppm over nominal. The association between changing width and this proxy can partly reflect a shared command timestamp. A coefficient is not a physical capture fraction.

| Session by requests | Training / test triples | Fitted fraction | One fraction feasible across test changes? | Full model upper p95, µs |
|---|---:|---:|---|---:|
| 146 | 65 / 65 | 0.739299 | No | 40.295 |
| 289 | 140 / 143 | 0.779660 | No | 38.785 |
| 297 | 146 / 147 | 0.815904 | No | 33.310 |
| 3,589 idle | 1,790 / 1,792 | 0.775612 | No | 61.079 |
| 3,585 loaded | 1,785 / 1,787 | 0.773423 | No | 69.070 |

Each evaluation below uses the same targets for all models in that row. The full regression has eight predictors. Discrepancies include conversion and quantization sensitivity. All entries after the baseline are upper p95 / maximum in µs. Training on one recording and applying its weights to the other uses no shared clock origin. The transfer checks reuse the same evaluation targets.

| Train → test | Best fixed reference | Fixed | Full regression | Decision |
|---|---|---:|---:|---|
| Idle → idle | Midpoint | 116.926 / 915.591 | 61.079 / 1,214.448 | Maximum worsened |
| Loaded → loaded | Report | 109.362 / 366.372 | 69.070 / 245.539 | Passed this comparison |
| Idle → loaded | Report | 109.362 / 366.372 | 68.425 / 340.992 | Passed this comparison |
| Loaded → idle | Midpoint | 116.926 / 915.591 | 63.096 / 1,213.188 | Maximum worsened |

On the idle half, the full model reduced upper p95 by 47.8% but beat the fixed reference on just 807 of 1,792 changes. It lost on 985. A better 95th percentile can coexist with a worse maximum and more individual losses. The loaded half had 1,152 wins and 635 losses. No learned model satisfied the joint p95 and maximum rule across all four comparisons.

Omitting changing command-to-report width raised local upper p95 from 61.079 to 219.678 µs idle and from 69.070 to 290.883 µs loaded. Omitting delivery time gave 60.705 and 69.053 µs. The corresponding beacon omission gave 61.364 and 69.172 µs. Width supplied the strongest predictive information here. The cached beacon adds little in these two comparisons and has unknown age. All 734 in-range cache reads were compatible with both constructed histories under the one-sided sanity check. Five fell outside their common range.

## The missing absolute phase

The same inputs support different physical capture paths. In the two hours, B14.3's pair of feasible histories still differed by over 200 µs at 7,162 of 7,197 original grid points. Moving the hypothetical lower boundary to the driver command left 2,476. The regression cannot select which history occurred because every regressor, target proxy and recorded availability is identical in the two cases.

A stricter experiment held **every actual inter-capture increment identical** and translated an entire trajectory. The largest possible constant shift under the tested assumptions was 195.800 µs idle and 188.200 µs loaded. Using the command hypothesis left 169.564784 µs idle and 164.400 µs loaded. These are full differences between histories. The larger B14.3 ambiguity counts allow the increments to vary as well. These tests demonstrate different limitations.

Using only earlier constraints plus the current window, widening for the unknown counter bin and restarting on gaps, the conditional command-boundary model produced median station half-widths of 134.354 and 137.082 µs on the original grid. The corresponding submission-boundary medians were 149.234 and 151.975 µs. None of the 7,190 eligible points was strictly below 100 µs under either boundary. No firmware timing guarantee justifies changing the boundary.

## A second bottleneck at the existing cadence

**Question.** If an instrument supplied the exact QPC instant for every accepted tag, how narrow could the unchanged v3 calculation get? The original intersection over independent raw windows often returned an empty common interval. On the shifted grid it returned zero in 3,593 idle and 3,589 loaded cases. Those zeros are inconclusive. A synthetic regression exposed this limitation. The [additional derivation](PHASE-BOUND-B14.4B.md) was recorded before computing the coupled results below.

Under the simultaneous-tag and rate assumptions we can lower-bound the reported half-width for every possible placement. Give the estimator even the future samples of the same uninterrupted segment. A bound at or above 100 µs excludes a strictly smaller interval from that algorithm. A smaller lower bound is inconclusive. Each row excludes only points crossing segment boundaries.

| Recording and phase | Eligible / planned | Median lower bound, µs | p95 lower bound, µs | At least 100 µs |
|---|---:|---:|---:|---:|
| Idle, original | 3,596 / 3,598 | 28.514 | 31.134 | 10 |
| Loaded, original | 3,594 / 3,599 | 25.634 | 27.507 | 14 |
| Idle, +500 ms | 3,596 / 3,598 | 102.852 | 104.784 | 3,581 |
| Loaded, +500 ms | 3,592 / 3,598 | 103.036 | 104.925 | 3,577 |

At +500 ms this excludes 7,158 of 7,188 eligible events (99.58%). An additional exploratory sweep in 50 ms steps found median lower bounds above 100 µs in both hours at every tested offset from 400 through 600 ms. These offsets use the same records. This result concerns the v3 rate and phase allowances and these sampling times. It sets no general limit on the chip, other estimators or UTC accuracy.

## What would change the decision

First seek a fresh counter pair with a documented sampling point, bounded skew and a link to QPC on the same Surface. Require transaction identity, counter units, loss handling and reset semantics. Validate the relationship with an independently timed common event. A later software receipt or the derived delay word cannot supply that evidence.

Then budget observation age separately. With the same 200 ppm and 25 µs jump allowance, a hypothetical ±25 µs latch leaves **strictly less than 247.475 ms** of distance to a single anchor for a sub-100 µs interval. An ideal nearest-sample settlement could use gaps below 494.95 ms. Waiting for all diagnostic fields and subtracting the worst recorded submission-to-analysis delay leaves about 103.946 ms idle and 92.662 ms loaded per new observation for this illustrative causal budget. Those figures describe a sufficient design condition under the stated inputs. They are neither proven necessary nor demonstrated sustainable. This study did not change the polling rate.

Retain the current service, acquisition holds, uncertainty policy, station screen and application behavior. Keep the adjustment study separate. There was no measurement of AP, device-to-device or UTC accuracy.
