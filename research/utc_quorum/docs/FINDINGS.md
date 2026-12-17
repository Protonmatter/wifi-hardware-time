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
been demonstrated. The next test needs concurrent producer lifetimes,
witnessed start records, consistent QPC frequency and per-window coverage.
A useful local residual cannot shrink the independent network interval.

The [model](LOCAL-CLOCK.md) defines the mathematics. The [campaign design](NEXT-EXPERIMENT.md)
describes how common network delay can escape an agreement test. The
[specification](SPEC.md) preserves the revision history of the original
standalone project. Its historical commit identifiers refer to that project.
Only code, synthetic fixtures, methods and aggregate measurements are published.
