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
