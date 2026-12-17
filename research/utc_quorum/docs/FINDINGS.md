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

All three faster rates met the rule. Retaining 10 Hz lowered the one-second p95 by 13.3% on the desktop and 13.9% with a worker. We will keep the 4 Hz default while testing native acquisition costs.

### What the read brackets allow

After inspecting the first arm, we added a separate exact calculation. Rounding each term of a constant rate can produce differences of a few femtoseconds between cadences. Exact arithmetic restored every unchanged-rate tie. This check has no effect on the original one-second scores or selection rule.

At the exact midpoints, 10 Hz had smaller absolute error than 4 Hz in 147 seconds, larger error in 102 and equal error in 711. We then moved each shared read instant within its QPC bracket.

| Comparison with 4 Hz | Strictly smaller for all placements | Strictly larger for all placements | Equal for all placements | Unresolved |
|---|---:|---:|---:|---:|
| 10 Hz | 1 | 0 | 711 | 248 |
| 20 Hz | 1 | 0 | 709 | 250 |
| 40 Hz | 1 | 0 | 672 | 287 |

All three rates had just one unambiguous improvement, in the same second of the loaded run. Between 82 and 83 s, the signed residual intervals, rounded outward, were [−5.277, −3.576] µs at 4 Hz and [−1.838, −0.137] µs at 10 Hz. The 10 Hz error magnitude is smaller throughout those intervals. In unresolved seconds a tie or reversal remains possible. These counts describe sensitivity to read placement. They cannot establish a physical timing advantage at every instant.

The next local test should alternate native 4 Hz and 10 Hz collection under matched workloads. Record CPU cost, read width, missed slots and the same one-second residuals before deciding whether to change the default.

### Simultaneous observation status

The synthetic rehearsal formed eight complete 60 s windows. Five were acquiring. Three supported two consecutive changes. Changing the adjustment left the network and station series byte-identical. The rehearsal withheld the affected changes in the presence of a station gap, delayed receipt, invalidation, simulated power change or missing witness. Synthetic station samples entered after screening. All five historical station recordings were replayed separately and refused as unrelated joins.

The acquisition preflight returned a hold. No public query, hardware activation or physical power transition was part of B1. Independent UTC and AP accuracy remain unmeasured. See the [commands and error conventions](LOCAL-CLOCK.md#experiment-b1).
