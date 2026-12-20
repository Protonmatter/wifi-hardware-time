# B14.2 • Can past residuals improve holdover?

18 December 2026 · [Frozen plan](EXPERIMENT-B14.2.md) · [Operating guide and definitions](RESIDUAL-B14.2.md) · [Hardware study](FINDINGS-B14.1.md)

**Retain the current application clock and the adjustment-only Windows reconstruction.** The adaptive correction failed the predeclared advancement rule in all six primary comparisons in each Windows lane. The method could detect a recent rate change without predicting whether it would last. A synthetic control also shows why small past residuals cannot justify extending a live timestamp.

The sealed historical run returned **exit 3, insufficient aggregate support**. One short TSF recording had no continuous 30-position training history followed by a valid start. Its result stays empty. The three primary Windows recordings have support at all six horizons and can answer the local comparison question. There were zero independent UTC observations.

## Predicting the next minute versus reconstructing it

On the B1 desktop recording, freezing the latest adjustment gave a 60 s p95 absolute error of 1,041.467 µs. Integrating adjustment changes as their queries returned reduced the p95 to 0.909 µs on exactly the same windows. Adding the adaptive residual estimate to that reconstruction raised the p95 to 1.913 µs. A future adjustment change cannot be known from the last adjustment alone.

All errors in the next two tables are p95 absolute point discrepancies in µs. A start requires 30 units of eligible training and a previous adjustment, so the populations differ from B13.2. The command preserves all six horizons and each method in JSON. The tables show the predeclared decision points.

### Open-loop prediction from information available at the cut

| Recording | Horizon | Pairs | Last adjustment | Frozen correction | Rolling | Adaptive | Raw wall slope |
|---|---:|---:|---:|---:|---:|---:|---:|
| B1 desktop | 5 s | 445 | 16.252 | 16.264 | 16.411 | 16.411 | 79.865 |
| B1 worker label | 5 s | 445 | 11.964 | 11.975 | 11.977 | 11.977 | 49.956 |
| B8 passive | 5 s | 921 | 15.273 | 15.278 | 15.507 | 15.601 | 53.318 |
| B1 desktop | 60 s | 390 | 1,041.467 | 1,041.313 | 1,041.629 | 1,041.629 | 1,051.753 |
| B1 worker label | 60 s | 390 | 557.122 | 556.996 | 556.929 | 556.929 | 558.355 |
| B8 passive | 60 s | 560 | 603.161 | 603.020 | 604.047 | 604.047 | 568.778 |

At 60 s the B1 worker-label adaptive point p95 was slightly lower than the baseline. It tied rolling and its worst error increased from 1,523.346 to 1,523.524 µs. It therefore failed the rule. On the passive series a raw slope sometimes did better at longer horizons and much worse at 5 s. No open method dominated.

### Assisted reconstruction with adjustment returns during the interval

| Recording | Horizon | Adjustment only | Frozen | Rolling | Adaptive | Upper p95, baseline → adaptive | Paired adaptive wins / losses against baseline |
|---|---:|---:|---:|---:|---:|---:|---:|
| B1 desktop | 5 s | 0.214 | 0.221 | 0.264 | 0.264 | 3.485 → 3.494 | 192 / 253 |
| B1 worker label | 5 s | 0.169 | 0.161 | 0.170 | 0.170 | 1.529 → 1.548 | 191 / 254 |
| B8 passive | 5 s | 0.702 | 0.701 | 1.049 | 0.991 | 2.753 → 2.944 | 379 / 542 |
| B1 desktop | 60 s | 0.909 | 0.843 | 1.913 | 1.913 | 3.756 → 4.477 | 107 / 283 |
| B1 worker label | 60 s | 0.335 | 0.462 | 0.534 | 0.534 | 1.645 → 1.856 | 105 / 285 |
| B8 passive | 60 s | 4.163 | 4.022 | 4.804 | 4.915 | 5.784 → 6.519 | 181 / 379 |

The upper magnitude includes the stated time-placement and integration sensitivities. The Windows actuation instant remains unknown. The point and upper p95 both worsened in every assisted decision cell versus adjustment alone. The model labels, fits and uncertainty charge do not establish the absolute accuracy of Windows time.

### A specific switch that made the forecast worse

The adaptive selector chose the short fit at 19 of 958 ready B8 starts and at none of the 900 B1 starts. At five seconds on B8 it beat rolling 8 times, lost 11 times and tied on the other 902. At 60 s only three short choices had continuous held-out support and all three lost to rolling.

At passive slot 4,220, outside a worker interval, the slow correction was +0.280754 ppm. The latest five seconds suggested +1.673912 ppm. The model selected the short estimate and held it for 59.9998323 s. The adjustment-only discrepancy was −5.196 µs. Rolling produced −22.042 µs and adaptive produced **−105.631 µs**. That was the largest assisted adaptive error at 60 s. The worst baseline magnitude across all those starts was 8.499 µs. The switch passed its historical uncertainty test. What failed was persistence into the next minute.

## Long-duration coverage

| Horizon | B1 desktop pairs | B1 worker-label pairs | B8 worker / other pairs | Assisted adaptive p95, desktop / worker label / passive, µs |
|---|---:|---:|---:|---:|
| 5 s | 445 | 445 | 257 / 664 | 0.264 / 0.170 / 0.991 |
| 30 s | 420 | 420 | 182 / 564 | 1.240 / 0.330 / 5.016 |
| 60 s | 390 | 390 | 92 / 468 | 1.913 / 0.534 / 4.915 |
| 100 s | 350 | 350 | 0 / 348 | 3.302 / 0.913 / 5.221 |
| 110 s | 340 | 340 | 0 / 318 | 3.473 / 0.939 / 5.090 |
| 120 s | 330 | 330 | 0 / 288 | 4.030 / 1.055 / 4.981 |

The windows overlap. B1 workload labels describe separate recordings. B8 was divided into 11 segments using clock, power and actual worker boundaries. At 100, 110 and 120 s **no B8 worker window** survived the common warm-up and continuity requirements. Do not interpret that part of the table as a load-response curve.

## Does the proposed allowance protect the clock?

For every start, take the largest discrepancy between the adaptive estimate and six earlier five-unit blocks including their timing uncertainty. Apply a 2 ppm floor. This empirical rule characterizes recent history. At 60 s all 390, 390 and 560 assisted adaptive intervals respectively were contained at 2 ppm. A separate negative control used the empirical allowance against the open forecast without receiving adjustment changes. Respectively 170, 96 and 263 intervals were wholly outside it. An allowance for assisted reconstruction cannot be carried over to an open prediction.

### Released starts and actual expiry

The B13.3 recording contains three 65 s periods and a generated application clock. Each period supplied 138 prepared forecasts, 118 five-second pairs and 18 thirty-second pairs. It provided no 60 s or longer pair after warm-up. In each period, 45 of the 118 five-second starts had a released timestamp and 73 were stale. The 45 released starts had room for the proposed growth. **All 45 original publications had expired at the endpoint**, even though each endpoint had a successful lookup using a newer publication. Across all 118 endpoints the counts were 52 successful and 66 stale per period. All 18 thirty-second starts were stale.

B14.1 counted the starting budget of every earlier release. This study requires an actual future endpoint and sufficient prior history. Neither test authorizes holding a publication past the existing expiry.

### Indistinguishable future clocks

In a generated control the entire visible history suggests +20 ppm. The initial estimated time is exactly correct. Give the estimator the same visible data twice and let the true future rates be −100 and +100 ppm. The fitted rate and 2 ppm allowance are identical in both cases. After five seconds, truth minus forecast is −600 µs or +400 µs. The illustrative 127.026 µs starting guard has grown to only 137.026 µs. Both truths lie outside it. The negative branch first exceeds 400 µs at 3,333,333,334 ns, although the empirical rule would accept ages through 136,487,000,000 ns. The live guard already rejects five seconds in this example.

A second control uses a shift from −20 to +10 ppm. The short estimate is exact if the new rate persists. With the same history followed by a return to −20 ppm it misses by 150 µs after five seconds while the frozen estimate is exact. A simulated 40 ppm adjustment becoming available 25 µs after the cut caused 199,999 ns of open error and zero assisted error. The earlier forecast remained byte-equivalent in value. All of these are constructed tests.

## What the independent station series adds

The principal TSF recordings are separate historical hours. They measure the station clock relative to QPC under the existing 100 ppm freshness screen. None of the five station series chose the short rate. The point is therefore the rolling 30-position estimate. A lag below counts request positions. In the hour recordings the median actual elapsed time at lag 60 was 60.003 s to three decimals in both recordings.

| Session | Lag | Pairs | Frozen p95, µs | Adaptive p95, µs | Upper p95, µs | At 2 ppm, covered / unresolved / violated |
|---|---:|---:|---:|---:|---:|---:|
| Desktop | 5 | 3,516 | 143.466 | 141.323 | 627.922 | 0 / 3,516 / 0 |
| Worker | 5 | 3,438 | 155.387 | 154.649 | 680.549 | 0 / 3,438 / 0 |
| Desktop | 60 | 3,406 | 367.942 | 293.071 | 679.878 | 0 / 3,383 / 23 |
| Worker | 60 | 3,218 | 303.680 | 331.732 | 740.870 | 0 / 3,168 / 50 |
| Desktop | 120 | 3,286 | 676.909 | 570.468 | 891.419 | 18 / 3,089 / 179 |
| Worker | 120 | 2,978 | 527.704 | 640.633 | 965.584 | 3 / 2,777 / 198 |

At lag five no event pair in either hour resolved the 2 ppm question. The empirical allowances had medians of 77.585 and 84.886 ppm. With the illustrative starting guard they allow median ages of only 3.518 and 3.216 s. These quantities include placement sensitivity. They do not measure absolute oscillator instability or AP accuracy.

The 146-request session split into runs of 30, 15, 15, 30, 30, 15 and 11 observations. Six consecutive-request gaps exceeded three seconds. A 30-interval slope needs 31 observations and a separate start. This is the sole required support failure. The 289-request session also had one excessive gap and retained 227 forecasts. Keeping the elapsed-time check prevents training through unsupported intervals.

## Verification and next decision

| Severity | File and symbol | Reproduced behavior | Correction and regression |
|---|---|---|---|
| P1 · station support | `residual_series.station` | A continuous sequence could bridge an 11 s gap | Split above three seconds, reject a crossing target and require fresh training. Tested three seconds exactly and one tick beyond. |
| P2 · frozen state | `residual_series.prepare` | A single late delivery changed the supposedly frozen fit by 2,666,667 ppt | Skip that cut, preserve the initial value in the same segment and reset only on a new segment. |
| P2 · release counts | `residual_series.application_budget` | A withheld start hid the end state | Count all endpoint statuses before checking the start. Track expiry of the original publication separately. |
| P2 · support and age | `residual_series.horizon` and `run` | Missing worker groups and one-sided lifetime summaries concealed support | Report both methods of observation, zero-sized groups, last valid and first invalid ages. |

Astra 6.3 High reviewed the plan inputs, reproduced the edge cases and verified their corrections. All 66 recording-by-horizon cells balanced. The historical study scored 8,139 Windows and 41,191 station pairs, totaling 238,015 method scores. Independent 55-digit jump-moment integration reproduced all Windows point-error summaries. A separate station calculation reproduced the rolling point, upper and classification summaries. Coupling the two uses of elapsed time tightened the conservative station upper magnitudes by at most 101 ns. No classification changed. Independent checks of 12,000 synthetic spans, 48,000 rate corners and 12,000 expiry boundaries passed.

Keep the adjustment-only method for reconstructing Windows motion. Keep the live guard, the existing Windows clock owner and the station holds unchanged. Before any physical holdover claim, verify the [independent pulse and cross timestamp path](HARDWARE-B14.1.md) on the same host and predeclare a separate, blinded test. For further offline work, a useful question is whether allowing a correction to decay toward zero can reduce the worst error on new, separately reserved data. The current recordings have already informed that hypothesis.
