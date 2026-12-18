# B13.2 • What the clocks can tell us about holdover

18 December 2026 · [Implementation plan](EXPERIMENT-B13.2.md) · [Reproduction](LOCAL-CLOCK.md#experiment-b132) · [Native delivery](FINDINGS-B13.1.md) · [Independent witness](WITNESS-B12.md)

**Keep the 100 ppm nominal envelope and the additional fitted-motion charge.** The observed adjustment series explains much of the Windows wall's motion against QPC. The station recordings provide useful relative-frequency information. Neither establishes a QPC-to-UTC rate limit. A constructive example from the 40 recorded exchanges leaves over 400 µs of worst-case uncertainty after 30 s even when two possible clocks start holdover at exactly the same time.

The analysis reused completed recordings. There were no new station requests, time-server queries, induced transitions, clock writes or controller changes. PR #19 keeps the [B13.1 native reader](../verification/native_application.py) opt-in. Reducing read latency and extending the life of a timestamp are separate objectives.

## The rate ambiguity that survives an exact starting time

The [B12 study](FINDINGS-B12.md) asked about the initial offset. Here the two possible clocks have an identical UTC value at the last QPC receipt. All 40 exchanges must be feasible for both. Give the estimator ideal remote timestamps and assume each clock has a perfectly constant rate before and after that receipt. The unknowns are how the path delay splits by direction and which rate applies.

| Minimum assumed per leg | All feasible single rates, ppm | Two rates sharing one intercept, ppm | Difference, ppm | Separation at 30 s | Worst-case error floor at 30 s |
|---|---|---|---:|---:|---:|
| 0 | −99.615 to +29.271 | −50.487 and +11.895 | 62.382 | 1,871.460 µs | 935.730 µs |
| 10 ms | −67.844 to −2.477 | −42.454 and −11.791 | 30.663 | 919.890 µs | 459.945 µs |

The 10 ms assumption is a hypothetical extra constraint. The largest rate differences above use a 1 ppb grid and a shared rational intercept. For a post-plan check we rounded the two slopes inward to whole ppm and required a whole-ns intercept. **−42 ppm and −12 ppm** still fit every exchange with at least 10.209028 ms on every leg. Thirty seconds later those two clocks differ by 900 µs. Any one packet-only prediction must miss one by at least 450 µs, by the triangle inequality.

| Time after the last receipt | Error floor, nonnegative legs | Error floor, legs ≥10 ms |
|---|---:|---:|
| 1 s | 31.191 µs | 15.3315 µs |
| 5 s | 155.955 µs | 76.6575 µs |
| 10 s | 311.910 µs | 153.315 µs |
| 30 s | 935.730 µs | 459.945 µs |
| 60 s | 1,871.460 µs | 919.890 µs |
| 120 s | 3,742.920 µs | 1,839.780 µs |

These are conditional lower bounds over possible histories. They cannot identify the actual host's UTC error. In particular, this argument alone does not exclude a 400 µs result at five seconds. The two future-rate histories below address the stronger question of guaranteeing it under the current assumptions.

### Reproducing the proof

[holdover.widest](../clock_observer/holdover.py) sets x to the last q₄, writes UTC(q) as q + b + r(q−x)/10⁹ and keeps integer ppb rates within ±100,000. Every lower and upper intercept constraint is nondecreasing in r. For two rates r and r+D, the upper rate supplies the tightest lower bound and the lower rate supplies the tightest upper bound. Comparing every lower bound with every upper bound eliminates b. The search retains the largest feasible integer D and checks D+1 is impossible. Rational reconstruction checks both extremes of the common intercept against every request and response.

The JSON reports the common interval relative to the midpoint of the zero-minimum-delay intercept interval at the B12 illustrative rate of −33,158 ppb. Divide `common_relative_scaled` by `relative_scale_per_ns` for ns. No absolute intercept is published. For the two rate pairs above the relative intersections are approximately [10,015,643.3256445, 10,015,643.3560798] ns and [5,080,982.3100741, 5,080,982.3283041] ns. The very narrow extremal overlaps motivated the whole-ppm check.

## What Windows adjustment telemetry explained

For every eligible start on the one-second grid, freeze the most recent adjustment available **before** the starting wall read. Compare its prediction of elapsed Windows time with the measured ending wall read. For the updated replay, apply each subsequent nominal/adjusted ratio only at its return. The endpoint's own later query never enters the integral. Observe the actual QPC midpoint difference. The residual is measured Windows movement minus predicted movement. The updated calculation consumes information arriving inside the window, so it cannot be used as an open-loop forecast.

The two B1 runs each supplied 19,201 groups at 40 Hz. B8 supplied 4,801 groups at 4 Hz. All three had zero missed slots and zero recorded model breaks. We additionally separated power and load episodes on B8. Each cell below gives p95 absolute error in µs, **frozen / updated**. Windows overlap and the populations change with horizon.

| Horizon | B1 desktop | B1 worker label | B8 passive | Eligible B8 windows with worker / total |
|---|---:|---:|---:|---:|
| 0.25 s | 0.184 / 0.177 | 0.164 / 0.164 | 0.180 / 0.180 | 371 / 1,193 |
| 1 s | 0.400 / 0.165 | 0.403 / 0.154 | 0.555 / 0.200 | 368 / 1,186 |
| 5 s | 15.050 / 0.213 | 11.964 / 0.171 | 13.241 / 0.580 | 351 / 1,149 |
| 10 s | 67.882 / 0.237 | 54.762 / 0.193 | 54.357 / 1.226 | 332 / 1,105 |
| 30 s | 649.915 / 0.788 | 353.142 / 0.255 | 318.561 / 2.687 | 272 / 957 |
| 60 s | 1,038.816 / 0.899 | 554.223 / 0.334 | 587.232 / 3.581 | 182 / 747 |
| 120 s | 2,047.984 / 0.831 | 1,104.152 / 0.432 | 811.782 / 4.068 | 9 / 388 |
| 240 s | 1,315.719 / 1.133 | 3,521.702 / 0.440 | 382.433 / 1.605 | 0 / 66 |

At 60 s the signed median Windows/QPC rates were −35.313, −36.003 and −35.502 ppm, respectively. The p95 absolute difference between adjoining 60 s rate estimates was 16.379, 8.410 and 9.977 ppm. These are changes in the relative rate, which includes clock adjustment. This is a descriptive measure of adjacent intervals of slightly unequal duration. The data do not isolate the quartz oscillator or the process writing corrections.

Adding endpoint placement, read allowances, query-return perturbations and integration rounding gives p95 upper magnitudes of 3.707, 1.649 and 5.261 µs for the updated 60 s results. These allowances cover the specified timing perturbations. The time that an OS adjustment actually took effect remains unknown. The two B1 labels were sequential. B8 worker presence refers to a verified worker lifetime. Comparing the B8 120 s and 240 s tails as if both had the same load mix would be misleading. Only 66 of 961 scheduled 240 s starts survived, all outside worker execution.

## Recovery and reported power

The observer and worker receipts share the B8 timeline. Each recovery entry is the p95 absolute updated residual across eligible one-second windows in µs, with counts in parentheses. Windows crossing a worker or power boundary are excluded. No window is interpolated across a gap.

| Worker exit | Last 30 s before | First 30 s after | 30 to 120 s after |
|---|---:|---:|---:|
| 1 | 0.201 (29) | No support | No support |
| 2 | 0.184 (29) | 0.158 (29) | 0.217 (89) |
| 3 | 0.118 (29) | 0.205 (29) | 0.205 (89) |

Only 0.14 s separated the first exit and the next worker start. The last exit coincided with the end of the B8 foreground experiment. The two usable episodes differ and do not establish a recovery time constant.

All 4,801 status readings reported AC. The discharging flag changed four times across five power epochs, with zero AC-line changes. Only **one** eligible one-second window had both a running worker and a set discharging flag. The other set-flag epoch contributed 17 eligible windows without the worker. The same short epoch appears on both sides of neighboring boundaries. Do not count these as independent trials. There is no evidence here of a physical disconnect or a specific charging policy.

## What station TSF adds

The five historical station recordings were replayed separately. The [pinned adjacent-sample screen](https://github.com/Protonmatter/wifi-hardware-time/blob/cd97c0d700888ce8cf925648c11ed54ba338537a/research/clock_models/sample_screen.py) already uses a 100 ppm relative freshness assumption. There is no additional 200 ppm settlement clamp in this analysis. Filtering prevents an independent test of the freshness assumption. We retain the measured QPC brackets, one tick of duration uncertainty and ±1 µs of station difference quantization.

The hour recordings retained 3,588 of 3,589 and 3,582 of 3,585 samples. These results use position lags, with median elapsed times near 60 and 300 s. The width column is the **full** interval for the relative rate. The forecast fits the two preceding centers, waits for evidence receipt and evaluates the next interval against a withheld observation. The upper magnitude includes target and starting bracket sensitivity conditional on the selected slope.

| Recording | Lag | Median TSF/QPC rate | Median width | Forecasts | p95 absolute midpoint error | p95 upper magnitude |
|---|---:|---:|---:|---:|---:|---:|
| Desktop hour | 60 | −43.290 ppm | 8.849 ppm | 3,348 | 209.825 µs | 686.455 µs |
| Loaded hour | 60 | −43.059 ppm | 9.262 ppm | 3,102 | 237.065 µs | 739.360 µs |
| Desktop hour | 300 | −43.310 ppm | 1.767 ppm | 2,388 | 219.517 µs | 674.511 µs |
| Loaded hour | 300 | −43.005 ppm | 1.851 ppm | 1,582 | 266.012 µs | 763.035 µs |

The 300-position rate interval is narrower because the same bracket uncertainty is spread over a longer interval. Adjoining midpoint rate changes had p95 magnitudes of 0.732 and 0.883 ppm there. The absolute prediction sensitivity still exceeded 400 µs at p95. A precise relative slope can coexist with substantial event placement uncertainty. In the short 146-request series a lag of 60 covered about 124 s, which is why the report keeps observed durations. None of these recordings was contemporaneous with B1 or B8. Subtracting their medians would not produce a physical QPC drift estimate.

## Holdover decision

The initial B12 synthetic radius is 127.026 µs. The calculation charges nominal uncertainty and absolute fitted movement with two independent ceilings. The table gives the last valid age rounded down to six decimal places. The exact first-invalid ns is recorded separately.

| Nominal allowance | Zero fitted motion | Fitted motion ±20 ppm |
|---|---:|---:|
| 100 ppm | 2.729740 s | 2.274780 s |
| 50 ppm | 5.459480 s | 3.899620 s |
| 34.5948 ppm | 7.890607 s | 5.000000 s |
| 20 ppm | 13.648700 s | 6.824350 s |
| 10 ppm | 27.297400 s | 9.099100 s |
| 5 ppm | 54.594800 s | 10.918950 s |
| 2 ppm | 136.487000 s | 12.407900 s |
| 0 ppm | Unlimited in this formula | 13.648700 s |

**Five seconds requires nominal growth ≤34.5948 ppm with the ±20 ppm fit.** Equality consumes exactly 400,000 ns. One ns later it fails. Lowering the nominal term to 2 ppm would give about 12.408 s at this fit. The 136.487 s figure requires total growth of 2 ppm.

For a direct counterexample, give both clocks the same physical history and exactly the estimated time at the cut. One then moves at +100 ppm and the other at −100 ppm relative to QPC. A +20 ppm forecast after five seconds has errors of −600 and +400 µs in the truth-minus-forecast convention. Reversing the fit reverses the asymmetry. The proposed 400 µs guard fails even with zero initial error. A separate symmetric starting interval of ±127.026 µs would permit a 727.026 µs worst case. That larger figure is not required for the counterexample.

## Review and next test

The independent design and implementation reviews led to the shared-start control, return-time integration, explicit upstream screening, worker counts at every horizon and visible missing support. Independent checks enumerated 200,001 candidate rates per delay assumption and reproduced 50,805 station rate windows and 47,408 forecasts. A separate 200-window B8 check agreed on frozen and updated errors at integer-ns precision and on updated rates within 1 part per trillion.

The next decisive observation is an independently calibrated clock mapped to the same QPC events. Separate hardware calibration from scoring. Keep the reference out of voting, tuning and fitting. Obtain held-out measurements across steady operation, load changes and verified power episodes. Test a declared bound on accumulated phase error, including timestamp and transfer uncertainty, before considering a smaller rate allowance. Keep W32Time and both existing acquisition holds unchanged.
