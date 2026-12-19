# B14.3 • Can the Qualcomm SoC timer get us below 100 µs?

18 December 2026 · [Technical plan](EXPERIMENT-B14.3.md) · [Replay and definitions](SOC-B14.3.md) · [Earlier residual forecasts](FINDINGS-B14.2.md) · [Independent reference](HARDWARE-B14.1.md)

**Keep the SoC timer for relative clock research. Retain the current operational policy.** On the two hour-long recordings, using only prior calibration and resetting at missed reports yielded median station interval half-widths of **142.636 µs idle and 148.125 µs under load**. Zero of the 7,190 settled points on the original grid fell below 100 µs. The study returned exit 3. It produced no physical UTC or AP accuracy measurement.

The earlier exploratory sub-100 medians are reproducible when a single affine rate and phase are fitted using the entire hour. Two assumptions drive that result. The clock must follow one straight line throughout each session, and the two counters must describe the same instant. Neither has been established independently. The results informed the protocol, so this is a reproduction on known recordings.

## What we tested

Five October 10 recordings from one Snapdragon Surface Pro 11 with a Qualcomm FastConnect 7800 supplied 7,906 requests and 7,902 screened pairs. The original action-4 screen rejected four late reports in the two hours. The global TSF field was zero in every accepted pair. The SoC and station values advanced throughout. All reported receipt times preceded the following accepted submission. The original [October medians, p99 and maxima](../../../docs/acquisition/sub-millisecond-qualification-2026-10-10.md) reproduced within the difference between nearest and outward rounding.

| Requests | Accepted | Compatible QPC rate adjustment per SoC unit, ppm | Original median, µs | Full-fit median, µs | Prior fit with resets, µs |
|---:|---:|---:|---:|---:|---:|
| 146 | 146 | +37.229273 to +38.816578 | 301.663 | 287.617 | 298.938 |
| 289 | 289 | +37.254801 to +38.832648 | 154.490 | 136.515 | 150.296 |
| 297 | 297 | +37.309424 to +38.915734 | 153.284 | 135.252 | 147.529 |
| 3,589 idle | 3,588 | +38.088006 to +38.187267 | 158.371 | 96.016 | 142.636 |
| 3,585 loaded | 3,582 | +38.311891 to +38.346286 | 164.173 | 49.919 | 148.125 |

All five sessions admit a constant SoC-to-QPC slope when each gets its own offset and rate. None admits the nominal ten-tick slope. Its conflicting offset constraints were separated by 136.9802 ms idle and 137.5985 ms under load. Even allowing distinct offsets, the two hour-long slope intervals are disjoint. No common conversion rate can explain both under this model. A direct constant TSF-to-QPC relation was infeasible in the loaded hour. The SoC field adds useful information.

## How much precision survives the timing of calibration?

All entries are conditional half-widths in µs. The primary decision uses the prior fit with resets on both grids. Observations at the beginning of each segment retain their original host brackets until two previous samples are available. Results across rows have different support.

| Calibration or sensitivity | Idle median | Loaded median | Idle p95 | Loaded p95 |
|---|---:|---:|---:|---:|
| Original windows | 158.371 | 164.173 | 270.929 | 292.852 |
| Whole recording | 96.016 | 49.919 | 132.405 | 58.659 |
| Whole recording, 10 µs sampling skew | 105.867 | 59.917 | 142.170 | 68.648 |
| Whole recording, 5 µs departure from a straight line | 106.299 | 62.244 | 142.327 | 73.358 |
| First half frozen, second half scored | 154.757 | 104.477 | 199.653 | 181.485 |
| Prior observations, bridge gaps | 139.689 | 139.691 | 149.913 | 152.233 |
| Full fit within each uninterrupted segment | 128.327 | 127.503 | 137.076 | 142.885 |
| **Prior fit with resets** | **142.636** | **148.125** | **152.411** | **161.628** |
| **Prior fit with resets, grid +500 ms** | **217.439** | **225.309** | **227.231** | **238.315** |

The whole-hour fit put 2,177 of 3,598 idle points and 3,582 of 3,599 loaded points below 100 µs. Shifting that same grid by 500 ms reduced the counts to zero and three. With the first-half fit frozen, only 0 of 1,788 and 770 of 1,792 second-half events were below 100 µs. The matching raw medians were 159.014 and 164.858 µs. The extra calibration helped under load but did not transfer uniformly.

### Primary decision

| Run and phase | Settled / planned | Below 100 µs | p99 / maximum, µs | p95 wait, ms |
|---|---:|---:|---:|---:|
| Idle, original | 3,596 / 3,598 | 0 | 162.560 / 331.308 | 1,024.9525 |
| Loaded, original | 3,594 / 3,599 | 0 | 178.333 / 349.189 | 1,036.7946 |
| Idle, shifted | 3,596 / 3,598 | 0 | 235.315 / 275.901 | 525.5207 |
| Loaded, shifted | 3,592 / 3,598 | 0 | 250.480 / 408.728 | 540.9768 |

All four met the 99.5% coverage threshold. None met the 75/100/150 µs median/p95/p99 criteria or completed a qualifying 60-event block within 300 seconds. No contradictory intervals occurred in these four cells. The missing brackets straddled a continuity break. Median capture placement alone was 113.5 µs idle and 121.3 µs under load. Settlement still waited for another sample. Real-time availability and precision are separate constraints.

## What the two Qualcomm counters can predict

A training sample contains both TSF and SoC values. After 30 contiguous increments, estimate a relative rate and use the later **reported SoC value** to translate to TSF. Hide the later TSF until scoring. Positions are approximately one second apart in these two recordings. The comparisons ask about agreement between two reported counters. There is no separate physical timestamp here.

| Session | Lag | Pairs | Frozen | Rolling | Piecewise | Recursive least squares | Kalman |
|---|---:|---:|---:|---:|---:|---:|---:|
| Idle | 1 | 3,526 | 1.959 | 1.964 | 1.964 | 1.937 | 1.982 |
| Loaded | 1 | 3,458 | 2.427 | 2.123 | 2.123 | 2.120 | 2.175 |
| Idle | 5 | 3,518 | 2.726 | 2.174 | 2.171 | 2.230 | 2.244 |
| Loaded | 5 | 3,442 | 5.138 | 2.484 | 2.481 | 2.685 | 2.731 |
| Idle | 60 | 3,408 | 24.099 | 10.526 | 10.504 | 18.584 | 10.303 |
| Loaded | 60 | 3,222 | 47.916 | 11.059 | 11.043 | 19.896 | 12.207 |
| Idle | 120 | 3,288 | 47.926 | 29.223 | 29.174 | 40.284 | 28.643 |
| Loaded | 120 | 2,982 | 94.081 | 35.088 | 34.934 | 49.696 | 37.395 |

Entries after the pair counts are p95 absolute reported-counter discrepancies in µs. The rolling estimator reached one-position maxima of 73.638 and 100.074 µs, rising to 359.897 and 489.178 µs at 120 positions. No method led at every lag.

The corresponding one-step rolling QPC estimate had a p95 distance of zero to the nearest point of the observed host window in both hours. Its p95 distance to the farthest possible point was **356.548 µs idle and 402.514 µs loaded**. Landing inside a wide window tells us little about the exact capture instant. These point predictions do not narrow the conservative intervals.

## Why the existing evidence cannot guarantee ±100 µs

We constructed two histories of the physical capture instants. Both preserve every accepted counter pair and assume simultaneous readings, a continuous epoch, no TSF jumps and an SoC-to-QPC rate allowed to move only within +37 to +39 ppm relative to nominal. The two histories stay at least 5 µs inside their respective host windows. Neither needs an assumption about Windows clock adjustment. These are sensitivity tests, without an assertion that either trajectory occurred.

| Lower edge of allowed host window | Idle events separated by >200 µs | Loaded events separated by >200 µs |
|---|---:|---:|
| Request submission | 3,584 / 3,598 | 3,578 / 3,599 |
| Driver command, hypothetical | 250 / 3,598 | 2,226 / 3,599 |

At each event counted, the two station times differ by more than 200 µs. A single estimate must miss one of them by more than 100 µs. Under the original submission brackets the median half-separations were 110.294 and 115.404 µs. Even granting a tighter command boundary leaves 2,476 ambiguous events. This is a lower bound on worst-case error across a constructed pair, not a measured distribution of hardware error. More observations of the same type cannot by themselves certify exact clock co-capture.

## Review, verification and next decision

The design and implementation were reviewed locally. No independent model reviewer participated. A separate calculation checked 12,944,806 pairwise slope constraints, 7,902 full projections and 15,804 prefix projections. The pinned scalar settlement routine agreed on 72,669 grid values across 50 recording, phase and method combinations. All 74,860 fitted rates matched a second regression and covariance calculation. Alternative histories were cross-checked on 16,188 event comparisons. The 22 new tests include target mutation, malformed chronologies, missing and stale observations, contradictory calibrations, exact vertices, controls, input changes and output collision refusal.

A review found that a reset between grid points could let convergence span two segments. The regression now splits a block even when neither adjacent evaluation bracket crosses the boundary. A separate malformed window test now refuses non-tuple enclosures. Both failed before correction and passed afterwards. All 845 ARM64 timing tests and 58 frozen cases passed. The earlier B14.2, B14.1 and B13.3 local reports were reproduced byte for byte.

Keep the SoC timer as a diagnostic for the relationship between the two Qualcomm counters. Before relying on the optimistic fit, establish counter identity, fresh simultaneous sampling and a bound on phase movement using a documented capture point or independently timed common event. Predeclare an untouched recording for validation across more than one event phase. The original holds, live rate allowance, Windows time service and independent network voting remain unchanged. No consumer, UTC, access-point or cross-device accuracy claim follows.
