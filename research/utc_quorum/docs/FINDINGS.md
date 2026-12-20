# What the clocks measured

**17 December 2026 · Exploratory measurements · Windows on ARM64**

Windows rate adjustment tracked about 13 milliseconds of local clock movement
over six minutes with peak midpoint discrepancies under 3.5 microseconds.
The comparison used QPC as its local time axis. An independent UTC reference
was absent. The tests below took place at different times.

## Windows adjustment observer v1

Each AC trial ran for 360 seconds at 4 Hz, with seven bracketed reads per
point. The first used the existing desktop workload. The second added one
bounded CPU worker. Both completed without missing slots or resetting an
epoch. No controlled change in power state took place.

| Quantity | Ordinary desktop | One added CPU worker |
|---|---:|---:|
| Samples / predicted intervals | 1,441 / 1,440 | 1,441 / 1,440 |
| Changes in sampled rate | 262 | 232 |
| Observed Windows movement vs QPC (µs) | −13,627.250 | −12,851.450 |
| Predicted movement (µs) | −13,630.442 | −12,852.484 |
| Final signed residual (µs) | +3.192 | +1.034 |
| Absolute midpoint residual p95 (µs) | 3.197 | 1.813 |
| Absolute midpoint residual peak (µs) | 3.411 | 3.391 |
| Peak including read-bracket sensitivity (µs) | 6.480 | 4.291 |
| Residual intervals excluding zero | 384 | 341 |

The largest adjacent changes in cumulative residual were −1.679 µs and
+3.530 µs. Both coincided with a change in sampled adjustment. A rate
query tells us when the sample became available. It cannot identify when
the new rate took effect. Read brackets cover only one source of uncertainty.
The two trials ran sequentially and cannot establish a benefit from load.

## Network and station observations

* In the earlier system-clock hour, 59 of 59 windows formed. Only 54 were
  within 1 ms. The maximum span was 2.460 ms and the widest voter bias range
  was 1.112 ms. Three criteria failed. The conditional radius had a median
  of 7.235 ms. The profile was declared after collection started.
* The separate QPC pilot received 40 valid replies. Three 200 s acquisition
  windows had spans of 5.050, 8.083 and 3.868 ms. None of ten complete
  60 s windows formed at the slow cadence. This pilot tested instrumentation.
* The station reader checked five archived recordings. Two historical hours
  supplied 3,588 of 3,589 and 3,582 of 3,585 screened samples. These are
  screening counts only. Neither the access point nor UTC was independently
  measured.

## What has been joined

A synthetic simultaneous session exercised the comparison. Manipulating
the adjustment changed only the local prediction. Attempting to align the
real, unrelated recordings was rejected. No live four-channel session has
been demonstrated. A live test needs concurrent producer lifetimes,
witnessed start records, consistent QPC frequency and per-window coverage.
A useful local residual cannot shrink the independent network interval.

The [model](LOCAL-CLOCK.md) defines the mathematics. The [campaign design](NEXT-EXPERIMENT.md)
describes how common network delay can escape an agreement test. The
[specification](SPEC.md) preserves the revision history of the original
standalone project. Its historical commit identifiers refer to that project.
Only code, synthetic fixtures, methods and aggregate measurements are published.

## Experiment B1 • Paired one-second prediction

10 Hz is the slowest rate that met the follow-up rule. The [predeclared design](EXPERIMENT-B1.md) was recorded before collection. Both runs used 40 Hz acquisition for 480 s on AC. Retaining every tenth, fourth, second or first point tested cadence within the same trace. A native lower-rate collector may have different read and scheduling costs.

| Recording | Desktop | One added CPU worker |
|---|---:|---:|
| Recorded points | 19,201 | 19,201 |
| Matched one-second blocks | 480/480 | 480/480 |
| Blocks with a sampled rate change | 213 | 117 |
| Missed slots | 0 | 0 |
| Epochs | 1 | 1 |
| Full-run signed residual at 40 Hz (µs) | 0.810 | 0.586 |
| Full-run peak absolute residual at 40 Hz (µs) | 1.745 | 0.875 |
| Full-run peak with read placement at 40 Hz (µs) | 4.768 | 3.771 |

The worker used 476.17 CPU seconds over 480.15 elapsed seconds. Its recorded lifetime covered the second run. The desktop also ran ordinary development and test processes. The arms were sequential. No causal comparison of workload effects is intended.

### Paired replay

Both arms had to retain at least 95% of scheduled seconds. Each faster rate had to reduce the 95th percentile of absolute one-second error and keep the peak at or below the 4 Hz peak in both arms. The table gives **microseconds**. Every row reuses the same endpoints. The final adjustment reading never predicts the preceding interval.

| Retained rate | Desktop p95 | Desktop peak | Worker p95 | Worker peak |
|---|---:|---:|---:|---:|
| 4 Hz | 0.208 | 4.541 | 0.180 | 4.427 |
| 10 Hz | 0.180 | 1.340 | 0.155 | 1.303 |
| 20 Hz | 0.171 | 1.340 | 0.154 | 0.988 |
| 40 Hz | 0.163 | 1.340 | 0.153 | 0.410 |

All three faster rates met the rule. Retaining 10 Hz lowered the one-second p95 by 13.3% on the desktop and 13.9% with a worker. We selected 10 Hz for a separate native recording comparison.

### What the read brackets allow

After inspecting the first arm, we added a separate exact calculation. Rounding each term of a constant rate can produce differences of a few femtoseconds between cadences. Exact arithmetic restored every unchanged-rate tie. This check has no effect on the original one-second scores or selection rule.

At the exact midpoints, 10 Hz had smaller absolute error than 4 Hz in 147 seconds, larger error in 102 and equal error in 711. We then moved each shared read instant within its QPC bracket.

| Comparison with 4 Hz | Strictly smaller for all placements | Strictly larger for all placements | Equal for all placements | Unresolved |
|---|---:|---:|---:|---:|
| 10 Hz | 1 | 0 | 711 | 248 |
| 20 Hz | 1 | 0 | 709 | 250 |
| 40 Hz | 1 | 0 | 672 | 287 |

All three rates had just one unambiguous improvement, in the same second of the loaded run. Between 82 and 83 s, the signed residual intervals, rounded outward, were [−5.277, −3.576] µs at 4 Hz and [−1.838, −0.137] µs at 10 Hz. The 10 Hz error magnitude is smaller throughout those intervals. In unresolved seconds a tie or reversal remains possible. These counts describe sensitivity to read placement. They cannot establish a physical timing advantage at every instant.

These observations motivated the [B2 native cadence protocol](EXPERIMENT-B2.md). The results appear below.

### Simultaneous observation status

The synthetic rehearsal formed eight complete 60 s windows. Five were acquiring. Three supported two consecutive changes. Changing the adjustment left the network and station series byte-identical. The rehearsal withheld the affected changes in the presence of a station gap, delayed receipt, invalidation, simulated power change or missing witness. Synthetic station samples entered after screening. All five historical station recordings were replayed separately and refused as unrelated joins.

The acquisition preflight returned a hold. No public query, hardware activation or physical power transition was part of B1. Independent UTC and AP accuracy remain unmeasured. See the [commands and error conventions](LOCAL-CLOCK.md#experiment-b1).

## Experiment B2 • Native sampling at 4 Hz and 10 Hz

**Native 10 Hz failed the repeatability rule in each workload.** The 4 Hz default remains unchanged. This was one Windows ARM64 session on AC. It tested local prediction, without a live radio session or public time queries.

The [B2.1 protocol](EXPERIMENT-B2.md) fixed the order, inclusion and decision rules before collection. Each of eight pairs contained two separate 60 s recordings. Within each workload, each rate went first twice. Desktop and one-worker pairs alternated. All loaded pairs had one worker active throughout both recordings. B1 reused a single trace per workload. These native recordings saw different Windows adjustments.

### Native results

We retained 960 of 960 scheduled seconds from 6,736 observation points and 47,152 bracketed wall-clock reads. A smaller p95 means a smaller 95th percentile of the absolute one-second prediction error. Each prediction used only the preceding adjustment. The p95 range varies the position of each Windows read within its QPC bracket.

| Workload | Rate | Eligible seconds | p95 error (ns) | Peak error (µs) | p95 range (µs) | p95 bracket width (µs) |
|---|---:|---:|---:|---:|---:|---:|
| Desktop | 4 Hz | 240/240 | 208.1 | 0.650 | 0.000–3.272 | 4.5 |
| Desktop | 10 Hz | 240/240 | 201.0 | 1.021 | 0.000–3.471 | 3.9 |
| Worker | 4 Hz | 240/240 | 200.6 | 0.320 | 0.000–1.174 | 1.1 |
| Worker | 10 Hz | 240/240 | 201.0 | 1.737 | 0.000–1.201 | 1.1 |

The p95 fell at 10 Hz in **2 of four desktop pairs** and **2 of four worker pairs**. Each workload needed three wins, a lower pooled p95 and no increase in either the peak error or missed slots. Every recording needed at least 57 eligible seconds.

| Pair | Workload | Rate order (Hz) | 4 Hz p95 (ns) | 10 Hz p95 (ns) | Change (ns) |
|---|---|---|---:|---:|---:|
| 1 | Desktop | 4 → 10 | 198.2 | 198.9 | +0.7 |
| 2 | Worker | 10 → 4 | 188.6 | 147.4 | -41.3 |
| 3 | Desktop | 10 → 4 | 187.2 | 156.7 | -30.5 |
| 4 | Worker | 4 → 10 | 159.5 | 212.4 | +52.9 |
| 5 | Desktop | 10 → 4 | 184.6 | 241.2 | +56.5 |
| 6 | Worker | 4 → 10 | 200.6 | 251.9 | +51.3 |
| 7 | Desktop | 4 → 10 | 219.5 | 195.2 | -24.2 |
| 8 | Worker | 10 → 4 | 204.2 | 146.6 | -57.6 |

Changes are 10 Hz minus 4 Hz, calculated before rounding. Negative values favor 10 Hz. With desktop activity, the pooled p95 fell by 7.1 ns but the peak increased by 0.372 µs. With a worker, the pooled p95 increased by 0.4 ns and the peak rose by 1.417 µs. The read-placement ranges overlap substantially. They describe sensitivity to where a reading falls inside its bracket. They do not quantify hidden adjustment transitions, confidence levels or absolute UTC error.

**Exploratory order check.** The first recording had the lower p95 in all four loaded pairs, regardless of which rate went first. On the desktop the first recording was lower twice. The workload pairs have too few repetitions to identify an order effect. A future comparison should separate warm-up and elapsed-load effects from cadence, while retaining counterbalanced order.

### What acquisition cost

| Workload | Rate | Missed slots | Collector CPU (ms/min) | Availability delay p95 (µs) | Observations (KiB) |
|---|---:|---:|---:|---:|---:|
| Desktop | 4 Hz | 0 | 11.72 | 50.7 | 834.3 |
| Desktop | 10 Hz | 0 | 136.72 | 45.7 | 2082.7 |
| Worker | 4 Hz | 0 | 15.62 | 18.1 | 833.9 |
| Worker | 10 Hz | 0 | 250.00 | 18.4 | 2082.3 |

Collector CPU includes file writes and completion. The worker ran in a separate process. Process CPU readings advanced in coarse increments and showed zero in 2 of 16 recordings. A zero increment cannot establish zero work. Availability delay runs from the selected bracket's beginning through return of the adjustment query.

#### Supplementary process cycles

After the first two pairs exposed coarse CPU readings, we specified an additional cost check before pair 5. This check has no part in the primary decision. For pairs 5–8 an external reader queried the running collector's [process cycle counter](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryprocesscycletime) about every 430 ms. We used only reads inside the central 56 s of each recording. Each retained span had to cover at least 54 s with no gap over one second and a counter-read bracket below 10 ms.

| Pair | Workload | 4 Hz cycles/s | 10 Hz cycles/s | 10 Hz / 4 Hz |
|---|---|---:|---:|---:|
| 5 | Desktop | 8,355,034 | 17,924,316 | 2.15× |
| 6 | Worker | 4,244,781 | 9,912,176 | 2.34× |
| 7 | Desktop | 8,439,971 | 16,726,999 | 1.98× |
| 8 | Worker | 4,083,277 | 11,399,020 | 2.79× |

The median ratio across 4 eligible pairs was 2.24×. These counts measure aggregate process cycles per elapsed QPC second. Processor scheduling, frequency and activity at the edges of the interval can affect them. Do not treat them as elapsed CPU time, power or battery use.

### The one second where read placement did not explain the error

The signed residual interval contained zero in 959 of 960 seconds. The exception was pair 6, seconds 44–45 of the loaded 10 Hz recording. Its signed residual was −1.737 µs. The interval was [−2.687, −0.786] µs, rounded outward. The adjustment moved from −35.7 to −86.7 ppm between two observations about 100 ms apart.

**Exploratory explanation.** Assume the clock continued without a jump and changed rate exactly once. All 77 bracketed wall readings fit that model when the rate changes 18.1–47.5 ms before the new adjustment first became available. Allowing an additional ±100 ns of uncertainty per wall reading widens this to 14.2–51.4 ms. Both displayed ranges are rounded outward. The extra tolerance is a sensitivity check. The API does not report the effective change time.

For a measured wall value W, ratio f and possible QPC position [a,b], a line W = f q + c permits an intercept c in [W − f b, W − f a]. Intersect those ranges separately for the observations before and after the rate change. A continuous clock requires the two lines to meet. The inferred switch coordinate is (c_after − c_before) / (f_before − f_after). The calculation used relative times, exact fractions and all seven reads in each of 11 groups. It also verified feasible placements at both ends of the switch interval.

The [offline transition check](../verification/transition.py) used later evidence to explain a past residual. It cannot be used to improve the original prediction retroactively. Other histories remain possible, and the identity of the component that changed the rate is unknown.

### Limits and reproduction

The independent verifier recomputed all 960 admitted one-second scores and checked the read-placement extrema with exact fractions. The [native runbook](LOCAL-CLOCK.md#experiment-b2) separates capture from file-only replay. No local output participates in selecting network voters, transporting conservative endpoints or deciding UTC acceptance.

The two native rates did not observe the same updates. Eight pairs on one host cannot establish the effect of cadence under other clocks, workloads or power states. A physical comparison with an independent UTC reference is still outstanding.

## Experiment B3 • Observing changes in the Windows adjustment

**Earlier rate observations reduced the midpoint error in both workloads. Keep the standard 4 Hz wall reader. Leave the extra rate queries opt-in.** Both algorithms used the same wall readings in the same recordings. Neither supplies a measurement of UTC accuracy.

The [B3.1 design](EXPERIMENT-B3.md) fixed the schedule and decision before collection. Eight one-minute recordings alternated between ordinary desktop activity and one CPU worker. Each workload used two direct starts and two starts after 20 seconds of preconditioning. There were 1,928 native groups, 13,496 bracketed wall readings, no missed native slots and one continuous epoch per run.

### Estimates using information available by the target

The 4 Hz estimate applied a new ratio when the sparse adjustment query returned. The other estimate also consumed the additional queries. Neither used a future fitted switch time. Of 480 one-second blocks, 471 passed all checks. Seven were excluded for query brackets over 5 ms and two for gaps over 20 ms. No adjustment API failures were found. Coverage was at least 58 of 60 in every recording.

| Workload | Eligible | 4 Hz p95 | Extra-query p95 | 4 Hz peak | Extra-query peak | Lower p95 with extra queries |
|---|---:|---:|---:|---:|---:|---:|
| Desktop | 236/240 | 205.4 ns | 165.9 ns | 2.955 µs | 0.289 µs | 4/4 runs |
| One worker | 235/240 | 199.0 ns | 183.0 ns | 0.380 µs | 0.308 µs | 3/4 runs |

Absolute one-second midpoint p95 decreased by 19.2% and 8.0%, respectively. The predeclared rule required lower pooled p95, no larger peak, and a lower p95 in at least three runs per workload. Both workloads met it. In the 471 scored seconds the extra-query estimate had a smaller absolute midpoint error in 169, the same in 198 and a larger one in 104.

A supplementary shared-read sensitivity check found 198 exact ties and 273 unresolved orderings. No individual advantage held for every modeled placement within the two endpoint brackets. This check evaluated the signs of the sum and difference of the two affine residuals at the four shared endpoint corners. It was added after scoring and had no part in the primary decision.

The first half had a lower sparse p95 in one of two runs in each workload and warm-up combination. B2's first-recording pattern did not recur in this continuous 30 s versus 30 s comparison. With only two repeats per combination and a different boundary, there is no causal warm-up conclusion.

### How much timing information is present?

[GetSystemTimeAdjustmentPrecise](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimeadjustmentprecise) reports frequencies and state without an effective-change time. The installed Windows Time operational channel was enabled. No time-set or rate-change events were found during this trial. [Microsoft documents throttling of rate-change events](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/windows-time-for-traceability). Missing events cannot establish a constant rate.

The separate stream recorded 91,098 extra queries. The median spacing between query returns was 5.274 ms. The v1 recording stream had 278 sampled ratio changes. Four of 48 ten-second spans had a single change, one had none and 43 had multiple changes. No hidden return to an unchanged sparse rate was detected in the adequately covered query intervals. Short-lived activity between queries remains unobservable.

| Conditional reconstruction | Read placement alone | With ±100 ns per wall value |
|---|---:|---:|
| Jointly feasible spans | 48/48 | 48/48 |
| Individually compatible withheld wall groups | 480/480 | 480/480 |
| Projected switches overlapping the faster query interval | 278/278 | 278/278 |
| Switches narrowed by wall observations | **3/278** | **3/278** |
| Median feasible switch width | 249.981 ms | 249.981 ms |
| Median interval between last old and first new query brackets | 5.312 ms | 5.312 ms |

The overlap count is weak evidence by itself. For 275 changes the fitted interval remained the entire allowed sparse observation gap. The three narrower projections had widths of 200.874, 47.731 and 91.183 ms at zero added tolerance. The additional query brackets locate changes in the **reported value** much more closely. They cannot identify the exact effective time in the Windows clock. Both streams share a source.

The independent checker recomputed all 471 admitted seconds and solved 192 difference-constraint graphs, checking 556 full-fit switch ranges over both tolerances. Repeated replay produced identical bytes. The new solver also reproduced the two B2 switch projections exactly. See the [B3 procedure](LOCAL-CLOCK.md#experiment-b3).

All recordings included the faster queries. Their incremental CPU and wake-up costs relative to an uninstrumented observer remain unmeasured. A separate overhead comparison and validation against tighter read placement would be needed before enabling them by default. The live station session remains held. The quorum, conservative endpoints and prior observer default are unchanged.

## Experiment B4 • Adjustment sampling cost

**Keep the standard 4 Hz wall reader. Adaptive sampling reduced overhead, but the trial did not qualify a new policy.** The [B4.1 protocol](EXPERIMENT-B4.md) was fixed before the first field capture. A single Windows ARM64 host on AC recorded 72 separate 15 s arms. Each policy appeared in every position once per workload. Every ordered policy pair occurred once within each workload. The six loaded blocks each had one bounded CPU worker. All wall readings stayed at 4 Hz.

The baseline made no extra adjustment queries. The four fixed policies added a guard before each wall group and polled between groups. Adaptive started at 50 ms. A reported rate change triggered 5 ms queries around each of the next four one-second anniversaries, from 80 ms before to 40 ms after each. Each subsequent change restarted the schedule. Those opportunities were based on the earlier B3 trace. No future time measurement was used to choose a query.

### Prospective measurements

The trial retained 1,076 of 1,080 seconds. There were 4,392 native groups, 30,744 precise time reads, 70,793 extra adjustment queries and no missed native slots. The p95 is the nearest-rank 95th percentile of absolute one-second prediction error. In each row the sparse estimate uses the native post-read adjustment only. The policy estimate also uses that row's extra queries as they return. Each pair shares its endpoints. Different rows span different Windows adjustments.

| Workload | Policy | Eligible | Sparse p95 (ns) | Policy p95 (ns) | Sparse peak (µs) | Policy peak (µs) | Lower p95 runs |
|---|---|---:|---:|---:|---:|---:|---:|
| Desktop | 4 Hz only | 90/90 | 250.5 | 250.5 | 4.519 | 4.519 | — |
| Desktop | 50 ms | 90/90 | 212.3 | 192.6 | 0.352 | 0.232 | 2/6 |
| Desktop | 20 ms | 89/90 | 210.6 | 191.7 | 0.254 | 0.254 | 3/6 |
| Desktop | 10 ms | 90/90 | 248.7 | 219.7 | 0.313 | 0.376 | 3/6 |
| Desktop | 5 ms | 90/90 | 204.6 | 204.6 | 0.308 | 0.294 | 2/6 |
| Desktop | Adaptive | 90/90 | 212.7 | 211.9 | 0.414 | 0.292 | 2/6 |
| Worker | 4 Hz only | 90/90 | 199.8 | 199.8 | 0.621 | 0.621 | — |
| Worker | 50 ms | 90/90 | 178.1 | 196.2 | 0.224 | 0.214 | 2/6 |
| Worker | 20 ms | 90/90 | 200.4 | 205.9 | 0.233 | 0.244 | 0/6 |
| Worker | 10 ms | 90/90 | 195.6 | 186.9 | 0.229 | 0.238 | 3/6 |
| Worker | 5 ms | 90/90 | 170.1 | 163.6 | 0.207 | 0.207 | 2/6 |
| Worker | Adaptive | 87/90 | 182.6 | 153.7 | 1.810 | 0.216 | 1/6 |

### Acquisition cost

Costs divide summed counts by measured QPC duration. The counting interval includes native output and in-memory query logging. Deferred serialization, replay and worker execution are separate. The baseline still measures its own waits. A software sleep return is a proxy for scheduling activity. It cannot establish a hardware wakeup or energy cost.

| Workload | Policy | Million cycles/s | Waits/s | CPU ms/min | Cycles vs 5 ms | Waits vs 5 ms | Report window median (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| Desktop | 4 Hz only | 9.39 | 4.0 | 124.9 | 26.7% | 2.1% | — |
| Desktop | 50 ms | 13.55 | 20.0 | 187.3 | 38.6% | 10.5% | 50.225 |
| Desktop | 20 ms | 17.93 | 51.9 | 312.2 | 51.1% | 27.2% | 20.374 |
| Desktop | 10 ms | 24.83 | 99.8 | 260.2 | 70.7% | 52.3% | 10.250 |
| Desktop | 5 ms | 35.11 | 190.8 | 791.0 | 100.0% | 100.0% | 5.259 |
| Desktop | Adaptive | 14.03 | 27.8 | 114.5 | 40.0% | 14.5% | 5.327 |
| Worker | 4 Hz only | 5.31 | 4.0 | 31.2 | 23.8% | 2.1% | — |
| Worker | 50 ms | 8.22 | 20.0 | 437.2 | 36.8% | 10.6% | 50.300 |
| Worker | 20 ms | 10.78 | 52.0 | 104.1 | 48.3% | 27.6% | 20.321 |
| Worker | 10 ms | 15.53 | 99.9 | 312.3 | 69.5% | 53.0% | 10.233 |
| Worker | 5 ms | 22.34 | 188.4 | 406.0 | 100.0% | 100.0% | 5.346 |
| Worker | Adaptive | 9.32 | 34.8 | 104.1 | 41.7% | 18.5% | 5.404 |

The report window covers the last old query start through the first new query return for one observed transition with consistent guards. It does not identify the effective Windows update time. Ambiguous changes, gaps and hidden excursions stay separate. Cycle counts are aggregate [collector process cycles](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryprocesscycletime). The CPU-time meter can be coarse.

### Decision

Each recording needed at least 13 of 15 eligible seconds, and each workload/policy combination needed at least 86 of 90. A policy needed a lower paired p95 in four of six arms, lower pooled p95 and no larger pooled peak in each workload. A lower-cost candidate also needed at most half of the 5 ms cycle and wait rates and no more missed slots than the baseline in each workload. Counts and comparisons used unrounded values.

**Evidence was insufficient for selection.** Three slow adjustment queries in the loaded adaptive recording of block 6 had brackets of 6.697, 17.030 and 7.596 ms. They exceeded the 5 ms limit and left 12/15 eligible seconds. The other excluded second came from the desktop 20 ms recording in block 9, with a 6.937 ms bracket. All four queries returned without an API error. These are observed call brackets, which can include scheduling stalls. We kept the original recordings and thresholds. Both replay programs returned the expected exit 3.

The active policies also fell short on consistency. No policy achieved four lower-p95 runs out of six in either workload. At 13–15 eligible seconds the nearest-rank p95 is the maximum, making the per-recording rule sensitive to single outliers. The pooled statistic uses all eligible seconds in that workload and policy.

**Adaptive reduced cost relative to fixed 5 ms sampling.** It used 40.0% of the cycles and 14.5% of the software waits on the desktop. Under load those figures were 41.7% and 18.5%. Fixed 50 ms also met both cost limits in both workloads. Fixed 20 ms met them only under load. These classifications survived varying the process-counter read times across their measurement brackets.

For adaptive, midpoint p95 decreased 0.4% on the desktop and 15.8% under load relative to the paired sparse calculation. Only one of the 177 eligible adaptive seconds had a smaller error at every shared read placement. There were 96 exact ties and 80 unresolved orderings. Across the 29 desktop and 53 loaded simple changes, the adaptive median report windows were 5.327 ms and 5.404 ms. Their p95 widths were 50.759 ms and 50.302 ms. Fixed 5 ms polling gave p95 widths of 5.739 ms and 5.765 ms on different recordings. The current comparison cannot establish a repeatable physical timing improvement.

### Replay and limits

The B3 replay retained 236 desktop and 234 loaded seconds common to all policies. Thinning real observations can test the schedule on common endpoints, but it cannot measure native CPU cost. It did not enter the field decision.

In an exploratory comparison of 272 simple transitions on common B3 seconds, adaptive retained the same first changed-rate query as the full stream in 247 cases. The p95 additional detection delay was 28.8 ms on the desktop and 16.1 ms under load. These are differences in when an observed value became available. B3 informed the adaptive rule and cannot serve as an independent field test.

The independent verifier re-derived policy deadlines, cost totals and coverage, checked 4,304 shared endpoint corners and reproduced the decision. A repeated full report was byte-identical. The optional external comparison preserved a synthetic common bias near 2 ms across all six policies and rejected a shared path. No qualified external UTC input was available. No live station sampling, public time query, settings change or change to the [UTC quorum](SPEC.md) was part of B4. See the [B4 procedure](LOCAL-CLOCK.md#experiment-b4).

## B5 • A local uncertainty budget

**Keep the 4 Hz wall reader. B5 met its local time and cost targets, but the evidence was insufficient to change policy.** Two loaded fixed 5 ms recordings fell below the coverage minimum. In the budget arm under load, overall local error p95 rose by 2.49 ns, which independently failed the frozen rule.

All 18 one-minute recordings finished on AC. The nine load workers completed normally. All 4,338 native groups and 30,366 bracketed reads were retained in 18 continuous epochs. Of 1,080 scheduled seconds, 1,060 were eligible and 551 showed a native rate change. Six seconds had a query wider than 5 ms and 14 had a late return. The two failing fixed 5 ms controls retained 53 and 56 seconds in runs 11 and 18. The minimum was 57 per recording. Every policy and workload had at least 57 eligible changed seconds against a minimum of 20.

The [frozen B5.1 design](EXPERIMENT-B5.md) kept the wall reader at 4 Hz.
B5 requests a new rate when its remaining local allowance would run out,
reserving 1 ms for dispatch. It keeps the B4 phase predictor and a 5 ms
minimum interval. Each adjustment return preserves accumulated uncertainty.
An accepted wall group can reset it. These assumptions are conditional on
a 100 ppm rate allowance, no hidden reversal or step and 100 ns per read.

### Paired local errors

The p95 and peak values below are absolute residuals in microseconds.
Each arrow starts with the four native rate intervals and ends with all
eligible adjustment returns for the **same** wall endpoints. A changed
second has at least two distinct rates among its five native post reads.
The last return can classify a second but cannot predict its preceding
time. Compare each pair within its own recording. Different policies ran
in separate one-minute periods.

| Workload and policy | Eligible | Changed | Overall p95 | Changed p95 | Stable p95 | Policy peak |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · B4 adaptive | 180/180 | 74 | 0.164 → 0.164 | 0.169 → 0.169 | 0.164 → 0.164 | 0.269 |
| Desktop · B5 budget | 180/180 | 108 | 0.208 → 0.187 | 0.239 → 0.196 | 0.150 → 0.150 | 0.271 |
| Desktop · Fixed 5 ms | 175/180 | 57 | 0.166 → 0.167 | 0.200 → 0.185 | 0.166 → 0.166 | 0.272 |
| Worker · B4 adaptive | 180/180 | 101 | 0.200 → 0.164 | 0.200 → 0.164 | 0.205 → 0.205 | 1.848 |
| Worker · B5 budget | 177/180 | 107 | 0.192 → 0.195 | 0.213 → 0.203 | 0.151 → 0.151 | 0.272 |
| Worker · Fixed 5 ms | 168/180 | 104 | 0.188 → 0.188 | 0.194 → 0.189 | 0.160 → 0.160 | 0.242 |

In B5 transition seconds the midpoint residual shrank in 60 of 108 desktop pairs and 62 of 107 loaded pairs. Allowing the shared read times to vary inside their QPC brackets left the direction unresolved for all 215 pairs. The data support a scheduling comparison under the declared assumptions. They cannot establish a physical accuracy improvement.

### Time and process cost

The time budget restarts on each valid wall anchor. The one-second score
does not. Late and unavailable time both count against coverage. Visible
rate breaches invalidate the affected interval. The maximum excess uses
only intervals with a computable allowance. Clipped counts refer to
proposals below the 5 ms floor in the common shadow calculation.

| Workload and policy | Unsupported | Late (ms) | Unavailable (ms) | Invalid anchors | Rate breaches | Max excess (µs) | Clipped |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · B4 adaptive | 10.3888% | 18699.72 | 0.00 | 0 | 0 | 1.732 | 14 |
| Desktop · B5 budget | 0.0143% | 25.79 | 0.00 | 0 | 0 | 1.160 | 19 |
| Desktop · Fixed 5 ms | 0.0343% | 0.00 | 61.65 | 0 | 0 | 0.000 | 105 |
| Worker · B4 adaptive | 9.9758% | 17956.36 | 0.00 | 0 | 0 | 1.638 | 17 |
| Worker · B5 budget | 0.1052% | 11.18 | 178.26 | 0 | 0 | 0.483 | 46 |
| Worker · Fixed 5 ms | 0.2817% | 5.42 | 501.57 | 0 | 0 | 0.460 | 234 |

| Workload and policy | M cycles/s | vs fixed | Waits/s | vs fixed | CPU ms/min | Gap p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · B4 adaptive | 11.22 | 42.7% | 34.1 | 18.0% | 171.8 | 50.534 |
| Desktop · B5 budget | 13.24 | 50.3% | 40.0 | 21.1% | 119.8 | 44.539 |
| Desktop · Fixed 5 ms | 26.31 | 100.0% | 189.5 | 100.0% | 234.3 | 5.570 |
| Worker · B4 adaptive | 11.17 | 40.1% | 37.0 | 19.7% | 156.2 | 50.517 |
| Worker · B5 budget | 14.45 | 51.8% | 41.1 | 21.9% | 140.6 | 44.150 |
| Worker · Fixed 5 ms | 27.87 | 100.0% | 187.4 | 100.0% | 1083.0 | 5.609 |

The rates include the collector process only. Worker, preconditioning,
offline analysis and deferred sidecar saving are outside that measurement.
Software wait returns cannot measure energy or hardware wakeups.

The desktop remained in use, including software validation during collection. This was one host in one session. One adaptive run recorded zero process CPU time despite positive cycle counts. The loaded fixed control had wide CPU-time variation. Use the prespecified cycle and wait ratios for cost. The difference between policies cannot be attributed to polling alone.

The result depends on the declared allowances. With the same timestamps and a 1 µs budget at 100 ppm, B5 would have lacked support for 82.46% of desktop time and 83.50% under load. At 5 µs and 50 ppm, those fractions were 0% and 0.099%. These are retrospective calculations with unchanged observations. They cannot establish a new cost or oscillator specification.

| B5 workload | Time supported | Paired errors | Recording cost | Runs lowering p95 |
| --- | ---: | ---: | ---: | ---: |
| Desktop | Pass | Pass | Pass | 2/3 |
| Worker | Pass | Fail | Pass | 2/3 |

Each workload needed at least 99% supported time, at most half the unsupported fraction of B4 adaptive, no visible breach over 100 ppm, and at most 60% of the fixed control’s cycle and wait rates with no extra missed slots. Both workloads passed those tests. The policy also had to lower transition p95, avoid raising overall p95 and lower overall p95 in at least two recordings per workload. The loaded overall p95 went from 192.114 to 194.599 ns. That difference fails the numerical rule even though its physical direction remains unresolved.

### Read placement and consistency

In B5 with ±100 ns per read, intersecting the seven constraints reduced the p95 width of the residual interval from 3.100 to 2.900 µs on the desktop and from 2.800 to 2.700 µs under load. The absolute center residual p95 fell from 186.8 to 112.3 ns and from 194.6 to 114.6 ns respectively. This changes how both endpoints are placed. It does not establish which center is closer to an external clock.

An exploratory check specified during acquisition allowed each observed rate change to have started anywhere from the earlier query start to the later return. The projected interval overlapped the next wall interval for all 4,314 testable adjacent pairs, including 559 with visible changes. Six pairs had an invalid query. Overlap does not establish when a change took effect or exclude hidden excursions.

| Workload and policy | With changes | Stable | Declined | Worst gap (µs) |
| --- | ---: | ---: | ---: | ---: |
| Desktop · B4 adaptive | 0/74 | 0/646 | 0 | 0.00000 |
| Desktop · B5 budget | 0/108 | 0/612 | 0 | 0.00000 |
| Desktop · Fixed 5 ms | 0/57 | 0/662 | 1 | 0.00000 |
| Worker · B4 adaptive | 0/101 | 0/619 | 0 | 0.00000 |
| Worker · B5 budget | 0/108 | 0/611 | 1 | 0.00000 |
| Worker · Fixed 5 ms | 0/111 | 0/605 | 4 | 0.00000 |

The numerators count disjoint intervals, and the denominators count
tested pairs. Here a change is visible in **any** query within the pair.
The check is supplementary. It cannot change the frozen verdict.

### Reproduction and limits

The independent verifier reconstructed 95,271 wait deadlines from 99,634 adjustment observations, checked 4,240 shared endpoint corners across 1,060 eligible seconds and matched the six exposure scenarios and decision. A second replay produced identical report bytes. Both the primary report and the independent check returned exit 3 for insufficient evidence.

A synthetic comparison with a +2 ms common Windows bias and a ±50 ns reference produced an error interval of 1,999,750 to 2,000,250 ns during a second with zero local prediction residual. No concurrent calibrated external reference was available. UTC and AP accuracy remain unqualified. Both acquisition holds were preserved. The archived evidence still contains nine closed requests and eleven report groups, including two without an assignment. B5 made no live station request, public time query or forced power transition. See the [B5 procedure](LOCAL-CLOCK.md#experiment-b5).

A useful next test would hold the rate stream fixed and compare the two wall placements against a same-boot independent reference with a documented QPC transfer uncertainty. Keep the coverage minimum and collect a new complete series. Replacing only the two failed controls would bias the comparison.

## B6 • Clock placement with a held-out Windows read

**Keep the single-read default. The seven-read starting estimate lowered held-out p95 by 1.20% on the desktop and 17.58% with a worker.** Both workloads met the evidence minimum. The desktop improvement fell short of the 5% threshold, and neither comparison resolved a physical accuracy advantage.

B6 kept the adjustment history fixed within each comparison. An adaptive rate query schedule used earlier rate returns only. The estimator first used the midpoint of the narrowest of seven QPC brackets, then the center of their intersection. Neither could choose the separate eighth reading. At the end of a second, both predicted the same eighth timestamp without correcting from the intervening wall readings.

The [B6.1 protocol](EXPERIMENT-B6.md) was hashed before collection. It
requires at least 114 eligible seconds per two-minute recording and at
least 30 changed and 30 stable seconds in each workload. A local signal
requires at least 5% lower absolute held-out p95 in each workload, no
higher median and a strict p95 reduction in at least two of three runs
per workload. The separate comparison of p95 ranges asks a stronger
question. No outcome changes a default or a UTC bound.

All six recordings finished with 2,886 native groups and 23,088 bracketed wall reads. Of 720 scheduled seconds, 713 were eligible. Four failed the 5 ms query-width limit and three had late returns. All runs retained at least 118 seconds. There were 337 eligible seconds with observed native changes and 376 with steady native rates.

Two earlier attempts stopped when Windows no longer reported AC. The operator confirmed continuous physical connection. The status reports do not identify the physical cause. Neither partial attempt contributed an observation. The complete series used a fresh directory and the same protocol.

### Held-out local prediction

Each arrow compares the narrowest starting read with the seven-read
intersection. Both estimates predict at the midpoint of the same eighth
target read. Error values are absolute residuals in ns. Positive reduction
means a lower p95. Each row combines three recordings from one session.

| Workload | Eligible | Held-out p95 | Reduction | Median | Peak | Wins by run |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop | 357/360 | 355.82 → 351.53 | +1.20% | 84.32 → 62.72 | 2014.88 → 2014.88 | 2/3 |
| Worker | 356/360 | 183.07 → 150.89 | +17.58% | 56.29 → 49.08 | 444.87 → 494.90 | 3/3 |

The median fell in both workloads. With a worker all three recordings improved at p95, although the peak increased from 444.87 to 494.90 ns. Only two desktop recordings improved. The eighth-read bracket p95 was 1.3 µs in desktop run 1 and widened to 3.7 and 3.8 µs in runs 4 and 5. The worker runs were all 1.2 µs. These sequential periods cannot isolate a causal effect of load.

The following p95 ranges allow the target timestamp to move within its
QPC bracket with ±100 ns of wall allowance. A win or loss requires strict
ordering over the entire shared interval. Coincident predictions are equal.
Intervals containing a tie between distinct predictions are unresolved.

| Workload | S8 p95 range | I8 p95 range | I8 wins | I8 losses | Equal | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop | 0.00 to 1908.53 | 0.00 to 1989.86 | 0 | 0 | 15 | 342 |
| Worker | 0.00 to 835.16 | 0.00 to 800.07 | 0 | 0 | 11 | 345 |

The two predictions were identical on 26 seconds. On the other 687, the allowed eighth-read interval included the point where their relative ranking changes. Zero wins and zero losses were robust to every allowed placement. A smaller center residual alone cannot establish a smaller physical error.

### Starting estimate versus scoring target

S means the narrowest single read, I the center of the intersection of the first seven. The first letter is the starting method and the second is the scoring method. SS, IS, SI and II show absolute p95 in ns using the same rate returns. Positive gains indicate smaller p95. Each gain averages over both choices at the opposite endpoint.

| Workload | SS | IS | SI | II | Start gain | Target gain | Interaction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop | 202.35 | 170.32 | 171.59 | 152.57 | 25.52 | 24.26 | 13.01 |
| Worker | 196.14 | 149.18 | 152.16 | 111.04 | 44.04 | 41.06 | 5.84 |

Changing only the start reduced p95 by 32.03 ns on the desktop and 46.96 ns under load with a single-read scoring target. Averaging the two orders of substitution assigns 25.52 and 44.04 ns of the reduction to the starting estimate, and 24.26 and 41.06 ns to the target. The decomposition describes the statistic. It cannot assign a physical cause.

On the original B5 budget recordings, the scoring target accounted for 56.6% of the desktop p95 reduction and 53.1% of the loaded reduction under the same two-order decomposition. The original apparent improvement of about 40% combined both effects.

| B5 policy | Eligible | SS | IS | SI | II | Start gain | Target gain | Interaction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · budget | 180 | 186.79 | 161.35 | 151.52 | 112.30 | 32.33 | 42.16 | -13.78 |
| Worker · budget | 177 | 194.60 | 158.14 | 153.14 | 114.63 | 37.49 | 42.48 | -2.06 |

The B5 values use the earlier sealed seven-read inputs and their own
admission rules. This retrospective comparison cannot contribute any
held-out observations or qualify the B5 sampling policy.

### Trajectory consistency

There were 28,904 adjustment observations and 339 visible rate changes. The largest absolute rate change was 57.200 ppm rounded upward to 0.001 ppm. None exceeded the assumed 100 ppm. Seven rejected edges split the six recordings into 13 continuous segments. The retrospective check compared each group's constraints and the constraints propagated through each entire segment.

| Test | Count | Largest minimum (ns) | Fail at 0 ns | 50 ns | 100 ns | 200 ns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Seven reads | 1443 | 0.000 | 0 | 0 | 0 | 0 |
| Desktop · Eight reads | 1443 | 0.000 | 0 | 0 | 0 | 0 |
| Desktop · Whole segment | 6 | 0.000 | 0 | 0 | 0 | 0 |
| Worker · Seven reads | 1443 | 0.000 | 0 | 0 | 0 | 0 |
| Worker · Eight reads | 1443 | 0.000 | 0 | 0 | 0 | 0 |
| Worker · Whole segment | 7 | 0.000 | 0 | 0 | 0 | 0 |

All 13 segments admitted a trajectory with zero additional read allowance. The original nonzero QPC brackets remain in that calculation. Zero is only a lower bound under the relaxed switch-time model. It cannot show that read error is zero, that ±100 ns is calibrated, or that 100 ppm bounds an unseen excursion.

### Verification and limits

An independent implementation reconstructed all 26,011 waits and agreed on 4,278 signed errors, their ranks, the 13 segment bounds and the decision. A repeated replay produced identical bytes. The primary and independent B6 reports both returned exit 0. Evidence was sufficient for a negative decision.

A separate synthetic clock with a +2 ms common local offset, ±50 ns reference uncertainty and ±25 ns transfer uncertainty yielded I8 errors from 1,999,925 to 2,000,075 ns. S8 errors were 80 ns higher. No calibrated contemporaneous external reference was available. UTC and access point accuracy remain unqualified. Both original Qualcomm acquisition holds remain intact. No live station acquisition, external time request, clock adjustment, radio change or forced power transition was made.

A future test should fix an independent scoring target with a documented QPC transfer error small enough to distinguish differences of tens of nanoseconds. Measure the effect of read position separately. Repeating the same shared-clock comparison alone cannot resolve absolute timing accuracy. See the [private replay procedure](LOCAL-CLOCK.md#experiment-b6).

## B7 • Read order, spacing and passive power

**Keep consecutive clock reads and the narrowest starting read. The first bracket was wider than the later median in all 288 burst groups.** Requesting a 1 ms pause between target reads more than doubled the typical later bracket in both workloads. The seven-read starting estimate fell short of the 5% p95 requirement in all four comparisons.

The [frozen B7.1 protocol](EXPERIMENT-B7.md) assigned one scoring position
and gap setting per target in advance. Each 16-prediction block used all
16 settings exactly once. Each starting group and scoring group was used
for just one non-overlapping prediction. Within each pair the two
starting estimates shared the same rate returns and scoring observation.

The six completed recordings retained 2,886 wall groups and 23,088 bracketed reads. All 576 assigned targets contributed latency data. Of 570 eligible predictions, 286 were on the desktop and 284 with a worker. Two observations failed query-width checks, two had disagreeing guard and post rates, and two exceeded return deadlines. The minimum per run was 94/96 and the minimum per position, workload and spacing was 16/18. Coverage passed.

### What the read brackets showed

The table shows median first width, median of per-group later medians,
median paired excess and the count of strict first-read excesses. Later
means positions 2–8 in one group. These columns cover all retained targets.
The final columns show realized gap, group span and first-read start delay.

| Workload and spacing | First ns | Later ns | Excess ns | First wider | Gap ns | Span p95 ms | Start late p95 µs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Burst | 3200 | 1100 | 2100 | 144 (100.0%) | 1000 | 0.051 | 763.00 |
| Desktop · 1 ms | 3100 | 2500 | 1300 | 114 (79.2%) | 1520900 | 11.047 | 792.50 |
| Worker · Burst | 2900 | 1000 | 1900 | 144 (100.0%) | 800 | 0.019 | 767.20 |
| Worker · 1 ms | 2800 | 2400 | 600 | 105 (72.9%) | 1522900 | 11.294 | 717.50 |

In back-to-back groups the first bracket had a median width of 3.2 µs on the desktop and 2.9 µs with a worker. The corresponding medians for the later seven reads were 1.1 and 1.0 µs. The median within-group excess was 2.1 and 1.9 µs. All 144 groups in each workload showed a strict excess, clearing the 75% gate. A bracket includes the surrounding counter reads and possible interruptions.

| Workload | Burst ns | Spaced ns | Ratio | Minimum per position |
| --- | ---: | ---: | ---: | ---: |
| Desktop | 1100 | 2500 | 2.27× | 17 |
| Worker | 1000 | 2400 | 2.40× | 16 |

With 1 ms requested between calls the actual median gap was about 1.52 ms. Later bracket widths increased by factors of 2.27 and 2.40. Every one of the six recordings showed an increase. The 50% threshold passed in both workloads. The p95 duration of a spaced group exceeded 11 ms, compared with 51 µs or less for a burst. This is a property of the tested read and wait procedure.

The CPU columns compare the lower and upper quarters of the preceding
host utilization readings within each workload and spacing. Timing values
are p95 bracket widths. These observations are associations.

| Workload and spacing | Low CPU | High CPU | First p95 (µs) | Later p95 (µs) | Missing |
| --- | ---: | ---: | ---: | ---: | ---: |
| Desktop · Burst | 1.0–3.6% | 12.2–63.5% | 8.60 → 8.70 | 4.60 → 3.10 | 0 |
| Desktop · 1 ms | 0.5–4.1% | 12.4–33.3% | 8.10 → 5.70 | 6.10 → 5.80 | 0 |
| Worker · Burst | 8.9–10.8% | 18.7–52.5% | 5.60 → 6.50 | 1.10 → 1.20 | 0 |
| Worker · 1 ms | 8.3–10.9% | 18.2–66.0% | 4.40 → 6.90 | 4.00 → 8.90 | 0 |

Activity was observed in the group immediately before each scoring group. Higher prior utilization was associated with both narrower and wider brackets in different cells. For example, first-read p95 in the spaced desktop groups fell from 8.1 to 5.7 µs across the low and high quarters, while in the spaced worker groups it rose from 4.4 to 6.9 µs. These data do not isolate a CPU wake, cache, scheduler or firmware mechanism.

### Do seven starting reads improve prediction?

Each arrow compares the narrowest single starting read with the center
of the seven-read intersection at the same assigned target. Both errors
use the same observed frequency updates. Reductions use unrounded p95.

| Workload and spacing | Eligible | p95 (ns) | Reduction | Median (ns) | Peak (ns) | Runs lower |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Burst | 144/144 | 619.6 → 612.1 | +1.203% | 83.0 → 63.7 | 1799.5 → 1799.4 | 1/3 |
| Desktop · 1 ms | 142/144 | 3810.7 → 3810.5 | +0.004% | 441.3 → 452.9 | 68224.7 → 68224.9 | 1/3 |
| Worker · Burst | 143/144 | 600.1 → 586.1 | +2.334% | 74.1 → 59.6 | 887.7 → 837.6 | 3/3 |
| Worker · 1 ms | 141/144 | 3657.2 → 3607.2 | +1.368% | 457.3 → 460.8 | 25530.1 → 25479.9 | 1/3 |

The largest p95 reduction was 2.334% in worker bursts. Only that cell improved in three of three recordings. Both spaced cells had a higher median with the intersection. Neither workload met the placement rule. The largest midpoint residual was about 68.225 µs, in a spaced desktop target with a 145 µs read bracket. Its possible residual interval included zero.

One worker burst favored the intersection throughout the allowed target interval. There were 22 identical predictions, 547 unresolved orderings and zero strict losses. The single strict win concerns a shared Windows read under the declared placement assumptions. It does not demonstrate UTC accuracy.

### Power observations

The passive process retained 3,006 samples in one valid epoch. Both calls indicated external power throughout. Windows reported 80% charge in every sample with neither charging nor discharging flagged. The rate field ranged from 0 to 16 mW and was nonzero in 346 samples. No source disagreement, stale boundary or reported power transition occurred. The change-handling tests are synthetic.

No OS status flag establishes physical connector state or charging mode. Both calls use the same Windows reporting path. Changes shorter than a sampling interval can be missed. The passive observations can preserve natural transitions. The strict timing series still stops on a non-AC or unknown report.

### Resolution needed for an external comparison

The absolute separation between starting predictions had a median of 49.88 ns and p95 of 99.74 ns. For an outside time interval centered exactly on either prediction, strict separation requires a total half-width smaller than half their distance. A tie at an endpoint is unresolved.

Columns labeled ± count eligible predictions for which that symmetric
total half-width in ns would preserve a strict winner **if centered on
one prediction**. No external accuracy follows from this calculation.

| Workload and spacing | Median ns | p95 ns | ±0 | ±5 | ±10 | ±25 | ±50 | ±100 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Burst | 49.85 | 99.90 | 137 | 81 | 81 | 56 | 6 | 0 |
| Desktop · 1 ms | 49.80 | 50.36 | 134 | 83 | 83 | 45 | 5 | 0 |
| Worker · Burst | 49.93 | 99.97 | 139 | 91 | 91 | 52 | 7 | 0 |
| Worker · 1 ms | 49.92 | 50.16 | 138 | 89 | 89 | 51 | 4 | 0 |
| All | 49.88 | 99.74 | 548 | 344 | 344 | 204 | 22 | 0 |

A total ±10 ns would separate 344 of 570 pairs under that premise. At ±25 ns the count falls to 204, at ±50 ns to 22, and at ±100 ns to zero. After a hypothetical 5 ns calibration allowance, 344 pairs had room for a nonnegative whole-nanosecond transfer allowance. Among those pairs the median maximum was 20 ns. This depends on where the interval is centered and does not specify a universal UTC requirement.

A separate synthetic reference test used 5 ns of calibration uncertainty and 15 ns of transfer uncertainty. For predictions 80 ns apart, centered on one prediction, the largest additional integer transfer allowance was 34 ns. At 35 ns a tie became possible. The comparison also recovered a common +2 ms offset. No calibrated concurrent outside reference was available. Physical UTC and AP accuracy remain unqualified.

### Checks and interpretation

A separate raw-record audit matched all 576 assignments, 1,140 signed errors, 28,317 rate calls, 25,425 waits, 3,006 status samples and the decisions. The repeated report was byte-identical. The analysis and audit returned exit 0. Coverage was sufficient to evaluate all three questions. The first-read and spacing criteria passed. The placement criterion failed.

To isolate the first-call effect, randomize whether a sacrificial read immediately precedes the scored burst while holding the target and timing schedule fixed. Use a separately calibrated event path for any absolute accuracy claim. See the [private replay procedure](LOCAL-CLOCK.md#experiment-b7).

## B8 • Preliminary reads and the native clock path

**One preliminary wall read narrowed the next QPC bracket, but it did not pass the full adoption test. Keep the current default.** It beat the counter-only control in all 72 matched pairs. Loaded Python dispatch grew by 13.1%, and desktop Python first-target p95 rose from 1,069.6 to 2,208.9 ns.

The [frozen protocol](EXPERIMENT-B8.md) contrasts one or two discarded
wall reads with no preliminary call and a three-counter control. The
1 ms and 5 ms waits were requested after each kind of preliminary work.
A single C batch and Python performed the same set of operations.
The starting estimate and the first scored position stayed fixed.

All six periods completed with 2,886 groups and no missed slots. All 576 target batches contributed latency. Of 568 eligible forecasts, the smallest run retained 93 of 96 and the smallest condition retained 17 of 18. Three cases failed guard agreement, two were late, one had an invalid query and two crossed power-state boundaries. All coverage gates passed.

### First bracket and full caller time

All times in this table are medians in ns. The arrows show no preliminary
call followed by one discarded wall read. The best column selects the
narrowest of seven brackets. Full dispatch includes preliminary work,
the measured reads, return and conversion. Wins compare the first width
inside matched recording blocks.

| Workload and path | None | One | Reduction | Wins / 18 | Best of 7 | Full dispatch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Python | 3300 | 1100 | 66.7% | 17 | 1000 → 900 | 24800 → 23600 |
| Desktop · ARM64 C | 600 | 0 | 100.0% | 18 | 0 → 0 | 25300 → 26300 |
| Worker · Python | 2400 | 1100 | 54.2% | 18 | 900 → 900 | 19900 → 22500 |
| Worker · ARM64 C | 600 | 0 | 100.0% | 18 | 0 → 0 | 22200 → 24100 |

A single wall read narrowed the next bracket in 71 of 72 matched comparisons with the untreated baseline. Python median width fell by 66.7% on the desktop and 54.2% with a worker. In native code the median went from 600 ns to zero ticks in both workloads. Exactly 18 of the 36 native one-read cases had equal bracketing counter values. The counter ticks every 100 ns. Zero indicates a resolution limit. It cannot establish instantaneous execution.

| Workload and path | QPC only | One wall | Reduction | Wins vs QPC / 18 | Two wall | Two vs one wins / 18 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Python | 3000 | 1100 | 63.3% | 18 | 1000 | 9 |
| Desktop · ARM64 C | 600 | 0 | 100.0% | 18 | 0 | 6 |
| Worker · Python | 2500 | 1100 | 56.0% | 18 | 1000 | 7 |
| Worker · ARM64 C | 500 | 0 | 100.0% | 18 | 100 | 4 |

The wall read beat three counter reads in 18 of 18 blocks in every workload and path. Both first-width criteria passed. A second wall read won only 26 of 72 first-width comparisons against one. This isolates a difference between the executed call sequences without identifying an underlying OS or processor mechanism.

### What changed with delay and execution path?

The actual gap starts at the end of the last preliminary bracket and
ends at the start of the first measured read. The last three columns
compare the wall and counter-only controls after the same requested wait.

| Workload and path | Request ms | Wall gap ms | QPC gap ms | Wall first ns | QPC first ns | Wall wins / 18 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Python | 1 | 5.192 | 6.994 | 6300 | 7800 | 11 |
| Desktop · Python | 5 | 13.698 | 10.611 | 7200 | 8900 | 11 |
| Desktop · ARM64 C | 1 | 7.874 | 11.768 | 600 | 800 | 13 |
| Desktop · ARM64 C | 5 | 11.888 | 12.739 | 800 | 800 | 10 |
| Worker · Python | 1 | 8.014 | 8.335 | 6200 | 6200 | 10 |
| Worker · Python | 5 | 8.517 | 12.052 | 3900 | 6300 | 12 |
| Worker · ARM64 C | 1 | 10.188 | 6.979 | 500 | 500 | 8 |
| Worker · ARM64 C | 5 | 13.232 | 11.476 | 400 | 700 | 12 |

After a requested 1 ms pause, median actual gaps ranged from 5.192 to 11.768 ms. The 5 ms requests gave medians from 8.517 to 13.698 ms. The immediate 72/72 advantage over the counter control fell to 42/72 after 1 ms requests and 45/72 after 5 ms requests. These overlapping achieved delays cannot identify a decay time.

The baseline rows below compare Python with native C in that order.
Widths and costs are medians in ns. The last columns count strict C
wins within the matched blocks.

| Workload | First width | Best of 7 | Dispatch | C first wins / 18 | C cost wins / 18 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Desktop | 3300 → 600 | 1000 → 0 | 24800 → 25300 | 18 | 7 |
| Worker | 2400 → 600 | 900 → 0 | 19900 → 22200 | 18 | 2 |

Without preliminary work, C gave a narrower first bracket in all 36 matched pairs. It finished the whole dispatch sooner in only 9 of 36. The native seven-read spans had medians of 1.2 µs on the desktop and 1.0 µs under load, but the Python-visible results took 25.3 and 22.2 µs. The difference includes dispatch, conversion, scheduling and data movement. It cannot isolate a pure interpreter cost.

### Decision and prediction

| Workload and path | Evidence | First | Wall-specific | Best | Cost | p95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Desktop · Python | Pass | Pass | Pass | Pass | Pass | Fail |
| Desktop · ARM64 C | Pass | Pass | Pass | Pass | Pass | Pass |
| Worker · Python | Pass | Pass | Pass | Pass | Fail | Pass |
| Worker · ARM64 C | Pass | Pass | Pass | Pass | Pass | Pass |

The first-read test requires at least a 25% reduction in the median and 13 strict wins in 18 block pairs against no preliminary work. Wall specificity separately requires 10% and 12 wins versus three counter calls. A candidate needs the first-read test, a best width no larger, no more than 10% extra median full dispatch and strictly lower first-target p95 in all four workload and implementation combinations. The specificity test informs interpretation separately.

Each arrow below shows the absolute one-second target residual without
preliminary work and with one discarded wall read. At this cell size
nearest-rank p95 equals the maximum.

| Workload and path | Median ns | p95 ns | Peak ns |
| --- | ---: | ---: | ---: |
| Desktop · Python | 498.6 → 66.3 | 1069.6 → 2208.9 | 1069.6 → 2208.9 |
| Desktop · ARM64 C | 188.7 → 67.6 | 411.7 → 213.7 | 411.7 → 213.7 |
| Worker · Python | 322.4 → 86.4 | 692.3 → 205.8 | 692.3 → 205.8 |
| Worker · ARM64 C | 140.9 → 47.7 | 399.9 → 137.6 | 399.9 → 137.6 |

Native C passed the individual criteria in both workloads. Median Python dispatch under load grew from 19.9 to 22.5 µs, exceeding the 10% limit. On the desktop the Python median residual improved, but p95 increased. Its 2.209 µs peak occurred in a 6.2 µs bracket. The residual interval included zero. The numerical failure does not establish a physical accuracy loss.

### Twenty-minute passive clock and power observation

The independent 20-minute observer paired 4,801 clock groups with 4,801 status samples. Both Windows sources reported external power throughout, with 80% charge and no stale observations or disagreements. The discharging indicator turned on twice and off twice. Those four boundaries produced five power epochs and 4,796 usable adjacent clock steps.

| Passive metric | Count | Median | p95 | Peak |
| --- | ---: | ---: | ---: | ---: |
| First width (ns) | 4801 | 3700.00 | 7900.00 | 286400.00 |
| Best width (ns) | 4801 | 900.00 | 2200.00 | 5200.00 |
| Post delay (µs) | 4801 | 14.50 | 31.80 | 185.70 |
| Schedule delay (µs) | 4801 | 404.70 | 747.40 | 5194.40 |
| Host CPU (%) | 4799 | 9.40 | 26.10 | 81.80 |
| Absolute rate change (ppb) | 4796 | 0.00 | 100.00 | 36899.00 |
| Absolute step residual (ns) | 4796 | 64.89 | 177.94 | 8398.10 |

Windows reported −24 mW throughout both discharge-flag periods, totaling 82 samples. The two periods spanned about 2.25 and 18.25 seconds between the observed state returns. The first affected two predictions in the last worker period. The second occurred after the controlled trial. All four before/after comparisons were usable. The one-step residual median increased at one discharge onset and decreased at the other. Two episodes cannot establish causation or diagnose charging mode.

### Two separate uncertainty budgets

The system design allocates 50 µs to a distinct Windows application handoff, 300 µs to station TSF-to-QPC, 400 µs to network UTC-to-QPC, 100 µs to external verification and 150 µs to margin. These are proposed ceilings. The arithmetic adds absolute residual bias and half-width for each applicable stage. No contemporaneous calibrated joint input was available. The measured overall bound stays unknown.

The estimator separation had a median of 49.82 ns and p95 of 99.97 ns. For a reference centered on one prediction, a total symmetric half-width of 10 ns would distinguish 326 of 568 forecasts. At 25 ns that count was 196, at 50 ns it was 25, and at 100 ns it was zero. This scenario cannot establish the accuracy of UTC.

The independent verifier agreed on 576 assignments, 568 forecasts, 24,270 rate observations, 21,377 wait deadlines, all 4,801 passive samples, all four power transitions and the decision. A second replay produced identical bytes. Both programs returned exit 0 because the evidence was sufficient to evaluate the hypotheses. First-read and wall-specific effects passed. The combined adoption rule failed.

This was one Windows ARM64 host and one session. No station sampling, time-server request, trace, power transition or clock change was initiated. Both original Qualcomm holds remain intact. The UTC vote and default observer were unchanged. Measure a native consumer that keeps the entire transaction in C and returns one selected timestamp plus its bracket. Retain all raw reads in a separate audit path and test the same controlled event against an independent reference.

See the [B8 procedure](LOCAL-CLOCK.md#experiment-b8) for commands and
evidence requirements.

## B9 • Timestamp consumption, station timing and network limits

The [B9 report](FINDINGS-B9.md) times the three implementations through a
common caller, checks tie semantics and batch age, and separates the
five station replays from the QPC pilot and the historical system hour.
See the [frozen design](EXPERIMENT-B9.md) and [runbook](LOCAL-CLOCK.md#experiment-b9).

## B10 • Integrated Windows provider, station inversion and network delivery

Read the [B10 results](FINDINGS-B10.md) for the complete provider latency,
conditional inverse intervals and offline network timing limits. The
[protocol](EXPERIMENT-B10.md) and [procedure](LOCAL-CLOCK.md#experiment-b10)
separate local experiments, held-out observations and virtual schedules.

## B11 • Published clock state and event-time delivery

The [B11 results](FINDINGS-B11.md) cover actual caller timing, unknown rate
transition times, deadline-aware station events and direct endpoint votes.
The [clock ownership assessment](CLOCK-OWNERSHIP.md) separates Windows
discipline from independent timing evidence. See the [runbook](LOCAL-CLOCK.md#experiment-b11).

## B12 • Independent application time and held-out comparison

The [B12 results](FINDINGS-B12.md) separate field service cost, historical
application availability, simulated controller rankings and the limits of a
[wired reference rehearsal](WITNESS-B12.md). See the [preregistered plan](EXPERIMENT-B12.md)
and [runbook](LOCAL-CLOCK.md#experiment-b12).

## B13.1 • Native application reader

The [B13.1 comparison](FINDINGS-B13.1.md) measures two readers sharing a
single event and immutable publication, including caller-side validation.
See the [plan](EXPERIMENT-B13.1.md), [range correction](EXPERIMENT-B13.1-RANGE.md)
and [runbook](LOCAL-CLOCK.md#experiment-b131).

## B13.2 • QPC stability and holdover

The [B13.2 results](FINDINGS-B13.2.md) compare Windows forecasts with
adjustment replay, quantify relative station rates and construct two
packet-compatible clocks at the same starting time. Keep the nominal rate
envelope unchanged. See the [plan](EXPERIMENT-B13.2.md) and
[reproduction procedure](LOCAL-CLOCK.md#experiment-b132).

## B13.3 • Independent reference and held-out holdover

The [findings](FINDINGS-B13.3.md) separate local Windows measurements from
generated predictions and synthetic hardware mapping. The [technical plan](EXPERIMENT-B13.3.md)
and [runbook](REFERENCE-B13.3.md) explain how to bind private captures
and why the physical verdict remains unavailable.

## B14.1 • Physical reference selection

The [findings](FINDINGS-B14.1.md) show what the Surface driver packages
actually declare and how many prior starts could fund a longer projection.
The [plan](EXPERIMENT-B14.1.md) and [equipment guide](HARDWARE-B14.1.md)
define the unresolved proof for each route. No hardware path is qualified.

## B14.2 • Residual frequency and adaptive holdover

The [findings](FINDINGS-B14.2.md) compare predictions made at a fixed
cut with the effect of updates arriving during the interval. Keep the
current guard. See the [plan](EXPERIMENT-B14.2.md) and
[procedure](RESIDUAL-B14.2.md) for coverage, expiry and the station gap.

## B14.3 • Qualcomm SoC and station clock mapping

The [findings](FINDINGS-B14.3.md) compare the optimistic whole-hour
fit against prior calibration with continuity resets. The [plan](EXPERIMENT-B14.3.md)
and [procedure](SOC-B14.3.md) explain why a precise counter translation
does not identify the corresponding Windows sampling instant.

## B14.4A • Windows residual persistence and decay

The [results](FINDINGS-B14.4A.md) retain the adjustment-only baseline.
The [plan](EXPERIMENT-B14.4A.md) and [procedure](PERSISTENCE-B14.4A.md)
separate development selection from validation on six historical periods.

## B14.4B • Qualcomm capture phase and latency

The [findings](FINDINGS-B14.4B.md) show why predicting changes in delay
cannot locate an absolute capture time. The [design](EXPERIMENT-B14.4B.md),
[procedure](PHASE-B14.4B.md) and [additional bound](PHASE-BOUND-B14.4B.md)
separate host delivery, feasible physical histories and sampling cadence.

## B14.5 • Sampling cadence and rate constraints

The [results](FINDINGS-B14.5.md) identify a hypothetical 5 Hz design that
loses support when the archived skipped slots are restored. No candidate
passes. See the [design](EXPERIMENT-B14.5.md), [procedure](CADENCE-B14.5.md)
and [interpolation control](INTERPOLATION-B14.5.md).

## B14.6A • Hardware capture identity

The [findings](FINDINGS-B14.6A.md) separate a matched diagnostic group
from a fresh, identified hardware sample. See the [design](EXPERIMENT-B14.6A.md),
[source and replay guide](IDENTITY-B14.6A.md) and [fixed-SoC control](IDENTITY-CONTROLS-B14.6A.md).

## B14.6B • Station delivery and missing observations

The [findings](FINDINGS-B14.6B.md) separate controller and observer costs.
Even instant delivery falls short with recorded gaps. See the
[design](EXPERIMENT-B14.6B.md), [procedure](DELIVERY-B14.6B.md) and
[upper bound](DELIVERY-CEILING-B14.6B.md).

## B14.7 • Native station handoff

The [results](FINDINGS-B14.7.md) distinguish active dispatch, wake-up after
inactivity and physical evidence. All historical groups remained ineligible.
See the [plan](EXPERIMENT-B14.7.md), [runbook](HANDOFF-B14.7.md) and
[quiet-period protocol](QUIET-B14.7.md).

## B14.8A • Qualcomm counter pairing

The [clock study](FINDINGS-B14.8A.md) rejects raw 19.2 MHz units for the
visible field under the stated model. Seven unmatched TSF values also
violate a conditional host timing test that uses no SoC term. The
[physical verification protocol](VERIFICATION-B14.8A.md) identifies what
would establish source identity, effective skew and a shared capture edge.

## B14.8B • Notification and wake-up

The [findings](FINDINGS-B14.8B.md) compare producer lateness, consumer
observation and complete return under a [balanced schedule](EXPERIMENT-B14.8B.md).
See the [runbook](NOTIFICATION-B14.8B.md) for measurement and replay.

## B14.9A • Station reports and scan activity

The [archived scan and source study](FINDINGS-B14.9A.md) links the
two-report pattern to scan activity. Source switching and temporary offset
updates can reproduce the same observations. The [evidence design](OBSERVABLES-B14.9A.md)
keeps hardware identity and acquisition approval separate.

## B14.10A • Alternate rates, offsets and receipt order

The [rate and phase results](FINDINGS-B14.10A.md) exclude a single constant
alternate rate under the declared model. A native warning recognized the
original extras on replay, after the tested short deadlines. The [additional
evidence](DISCRIMINATION-B14.10A.md) needed for admission remains unavailable.

## B14.11A • Evidence arrival and current station time

The [availability study](FINDINGS-B14.11A.md) separates the first possible
warning from complete receipt and current-time uncertainty. The [minimum
producer contract](PRODUCER-B14.11A.md) keeps early refusal separate from
timestamp admission. No evidence or acquisition policy changed.

## B14.12A • Joint station time and SoC transfer

Under assumed simultaneous readings the [joint study](FINDINGS-B14.12A.md)
supports a strict 500 µs midpoint radius through 99.84% idle and 99.73% loaded.
The [independent challenge](DIRECTION-B14.12A.md) identifies the physical
placement and progression evidence still needed. No hardware or UTC qualification.

## B14.13A • Station corrections and delayed radio events

The [motion study](FINDINGS-B14.13A.md) tests smooth correction bounds
and finds four temporary-looking deviations. A hypothetical past device
event is a separate target from current host time. See the [independent
reference design](REFERENCE-B14.13A.md). No policy or acquisition change.

## B14.14A • Four timing reversals and short-term placement

The [case study](FINDINGS-B14.14A.md) constructs several histories for
the same words and tests relative timing within selected host windows.
No absolute phase or event identity follows. The [ordered read design](PRODUCER-B14.14A.md)
remains synthetic. Both acquisition holds remain in place.

## B14.15A • Ordered counter endpoints and calibration lifetime

The [ordered-read study](FINDINGS-B14.15A.md) tests relative sample
placement, an independent reference and the time left after validation.
The [producer audit](PRODUCER-B14.15A.md) found no qualified triple.
[Both historical modes](ORDERED-B14.15A.md#reproduction) retain exit 3.

## B14.16 • Progression and packet timing

[Station progression](FINDINGS-B14.16A.md) tests joint feasibility,
in-gap ambiguity and holdover under several evidence assumptions.
[Winsock](FINDINGS-B14.16B.md) records one tagged submission, a successful
TX lookup with a zero value and a timeout before any echo was observed.
The socket result supplies no qualified clock reading.

## B14.17 • Unexpired anchors and the missing clock reference

[Station replay](FINDINGS-B14.17A.md) finds a 707.6 µs validation margin
for 99.5% of the loaded hour under a conditional ±500 µs target.
[Different terminal rates](TERMINAL-B14.17A.md) defeat a strict ±100 µs
guarantee even without a step. The [injected peer](FINDINGS-B14.17B.md)
checks a different question, whether two endpoint records agree on a packet.
No newly measured UDP, radio or independent clock evidence is claimed.

## B14.18 • Native clock costs and corroborated local echoes

The [compiled station fit](FINDINGS-B14.18A.md) retained guarded ±500 µs
coverage for 99.7929% of the idle hour and 99.5673% of the loaded hour in
conditional replay. [Independent event analysis](FINDINGS-B14.18B.md)
quantifies the remaining placement ambiguity. All 32 local requests echoed.
The timestamp data returned zero, including both prefilled directions.

## B14.19 • Reading during replacement and testing Windows timestamp delivery

The [native consumer](FINDINGS-B14.19A.md) retained 99.5664% guarded
±500 µs coverage on the loaded replay with early generation invalidation
and a competing reader. The [socket contrast](FINDINGS-B14.19B.md)
returned an RX field exactly when requested on loopback. Its data was zero.
The separate physical model requires additional calibrated evidence.

## B14.20 • Independent readers and station rate uncertainty

[Three native readers](FINDINGS-B14.20A.md) met 99.5% in steady generated
time. Neither board met the target on both compressed hours. In a separate
[station analysis](FINDINGS-B14.20B.md), two histories fit all 7,902 accepted
samples while differing by 142 ppm at each event under the assumed slew law.
An independent rate observation or a delayed labeling contract merits testing.

## B14.21 • Observable changes and buffered events

[Native leases](FINDINGS-B14.21A.md) enforced expiry through the application
calculation. A change before that deadline could remain unseen. For past
events, [intersection of the station intervals](FINDINGS-B14.21B.md) exceeded
99.5% guarded ±500 µs availability on both hours with 500 ms delay. The
original placement ambiguity precludes the strict ±100 µs guard.

## B14.22 • Revocation delivery and native event labeling

The [reader study](FINDINGS-B14.22A.md) recorded zero guarded successes
after a definite delivered withdrawal. A missing notice left exposure until
expiry. The [native station queue](FINDINGS-B14.22B.md) matched the exact
reference on five recordings. The omission test could not detect a common
shift. [Independent validation](PROTOCOL-B14.22B.md) remains prospective.

## B14.23 • Transaction ordering and paced station labels

The [conditional sink](FINDINGS-B14.23A.md) undid 32 deadline crossings.
Two writes preceded withdrawal while the notifier waited for the lock.
The [paced worker](FINDINGS-B14.23B.md) delivered 719 of 720 interior labels
before the deadline using evidence through 20 ms earlier. One was 232 µs
late. Startup reached 228 of 480. Neither changes the original deadline rule
or establishes physical accuracy. See the [exact cutoff sweep](CUTOFF-B14.23B.md).

## B14.24 • Pending intent and delayed positive observations

The [transaction study](FINDINGS-B14.24A.md) prevented both forced writes
when withdrawal intent won the final atomic order. The [paired native workers](FINDINGS-B14.24B.md)
each delivered 2,400 of 2,400 longer-run events early. Under two injected
validation delays the already validated subset kept twelve additional events
at wider intervals. The [delay bound](READINESS-B14.24B.md) concerns
conditional label availability. Physical timing remains unqualified.

## B14.25 • Second consumer and bounded refinement

The [guarded receiver](FINDINGS-B14.25A.md) retained zero known obsolete
effects in 3,456 offers. Hidden changes and withdrawal after the last
observation remained possible. In the [paced comparison](FINDINGS-B14.25B.md)
the extra validation wait earned no additional deliveries over READY.
These offline checks leave hardware and UTC accuracy open. See the
[replay instructions](REPLAY-B14.25.md) for recording and verifier identities.

## B14.26 • Evidence lifetime and a single dispatch scan

The [evidence model](FINDINGS-B14.26A.md) refused generated retractions,
breaks and incomplete history while retaining the historical interval.
Across two archived hour grids, 59,516 of 143,689 nominally eligible
positions used a selected bracket ending after the target. The
[single-scan worker](FINDINGS-B14.26B.md) delivered 4,205 of 4,320 scheduled
positions in separate paced trials, compared with READY's 4,196. One
conditional gain and 13 narrower intervals held on identical receipt and
completion marks. The queue readback explains the stall crossing at position
53. Neither study qualifies radio capture identity or accuracy against UTC.
See the [replay instructions](REPLAY-B14.26.md).

## B14.27 • Finality and the next deadline boundary

The [finality model](FINDINGS-B14.27A.md) made 24 conditional approvals
with zero unsafe approvals on 105 complete generated histories. Two worlds
with different historical support share an identical delivered prefix when
a relevant notice is withheld. The current research producers do not supply
the trusted finality assertion that would distinguish them.

The [sealed P26 readback](FINDINGS-B14.27B.md) independently reconstructed
8,640 event components. On DISPATCH's saved marks, READY would credit 4,204
and DISPATCH 4,205. An extra 203.6 µs under full pass-through, or 222.1 µs
with saved queue wait, erases another credited result. The direct evidence
gain has 7.5901 ms of deadline slack. Ten of
fourteen observed stall queue margins lie within ±25 µs. The processing
components come from separate elapsed programs and do not establish a
causal policy cost. See the [reproduction guide](REPLAY-B14.27.md).
