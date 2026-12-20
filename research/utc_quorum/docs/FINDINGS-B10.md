# B10 • Can timing information reach the application in time?

17 December 2026 · [Frozen plan](EXPERIMENT-B10.md) · [Procedure](LOCAL-CLOCK.md#experiment-b10) · [Research history](FINDINGS.md)

**The integrated implementation missed the combined gate. Keep the existing observer as the default.** Desktop median return time was 226.70 µs for compact and 222.75 µs for the reference. Loaded median return time was 262.40 µs for compact and 332.95 µs for the reference. Desktop missed median reduction, p95 latency, paired wins.

The station study found 230 of 7,902 held-out events with a settled half-span within 300 µs. None also met a 500 ms deadline. The current fixed-address network design needs at least 12.3 s per sustained three-reply window under ideal conditions. Its 100 ppm midpoint transport adds at least 615 µs by close. That term alone exceeds the proposed 400 µs allocation for this route.

## B10.1 • Complete Windows model return

The series recorded 6,400 provider returns out of 6,400 scheduled on one ARM64 Windows host at 10 MHz. It computed 6,389 forecasts before taking a new wall reading. At return, 0 prior forecasts had expired and 0 had a subsequent epoch invalidation. Across both paths the eligibility counts include 8 start, 3 adjustment stall, 3 no prior forecast, 31 uncovered power. There were 3,174 matched pairs out of 3,200 possible. The first measurement in each lane starts an epoch with no previous prediction.

| Workload | Pairs | Reference median / p95 (µs) | Compact median / p95 (µs) | Median reduction | Compact wins | Failed gates |
| --- | --- | --- | --- | --- | --- | --- |
| Desktop | 1598/1600 | 222.75 / 414.90 | 226.70 / 526.20 | -1.77% | 698 | median reduction, p95 latency, paired wins |
| Loaded | 1576/1600 | 332.95 / 601.20 | 262.40 / 481.80 | 21.19% | 1041 | None |

A workload required at least 95% of the scheduled 1,600 pairs, exact full-read replay, a reduction in median return time of at least 10%, no increase in p95, at least 60% strict paired wins and p95 absolute residual no more than 200 ns above the reference. The decision requires both workloads. An individual metric can improve without meeting the combined rule.

### What the timer covers

The two providers run at 4 Hz each on separate grids staggered by 125 ms, with first path reversed across repetitions of each workload. Each pair compares different instants within a matched slot. Four periods lasted 200 s each. Desktop means no added hashing worker. Loaded means one additional supervised worker. Other desktop activity, including analysis and verification on the same host, was uncontrolled.

Both calls calculate a prior-only prediction, read AC, take seven QPC-bracketed Windows timestamps, query precise adjustment, awake time and utilization, then return a v1 model update. The compact path selects inside the unchanged B9 native helper. The reference uses the existing seven-read Windows sampler. Each retains all raw words for replay. B9 measured a shorter timestamp consumer. Direct comparison with its approximately 11 µs result would mix different operations.

| Period | Workload | First path | Pairs | Reference (µs) | Compact (µs) | Compact wins |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | idle | compact | 799 | 204.50 / 383.20 | 217.10 / 395.40 | 285 |
| 2 | loaded | reference | 793 | 407.80 / 700.40 | 235.00 / 383.30 | 744 |
| 3 | loaded | compact | 783 | 262.30 / 416.40 | 300.40 / 508.40 | 297 |
| 4 | idle | reference | 799 | 232.20 / 449.10 | 252.10 / 614.00 | 413 |

All paired times are median / nearest-rank p95. Age starts at the winning upper QPC. Forecast calculation stops internally before acquisition. Return time includes the full call. Deferred audit covers expansion, comparison and preparation of the frame after return. File serialization is later. Separate quantiles do not add.

| Workload | Path | Age (µs) | Forecast calculation (µs) | Adjustment call (µs) | After adjustment (µs) | Deferred audit (µs) |
| --- | --- | --- | --- | --- | --- | --- |
| Desktop | reference | 94.90 / 222.60 | 29.00 / 44.90 | 5.00 / 7.50 | 84.00 / 203.10 | 35.40 / 62.20 |
| Desktop | compact | 94.30 / 287.80 | 26.80 / 63.90 | 5.40 / 11.70 | 87.20 / 270.20 | 36.20 / 77.30 |
| Loaded | reference | 155.20 / 358.30 | 37.30 / 89.10 | 5.90 / 29.20 | 139.85 / 300.20 | 42.60 / 70.20 |
| Loaded | compact | 117.30 / 285.10 | 30.90 / 48.10 | 5.90 / 8.70 | 109.40 / 276.30 | 38.30 / 54.00 |

Windows reported AC in 3,201 of 3,201 independent power snapshots. The observer saw 0 reported line changes, 4 tracked transitions, 0 API disagreements and 2 coverage gaps. These signals cannot establish cable movement or Smart Charging. The parent checked the witness between periods and checked worker completion at the end of each loaded period. A child failure could take nearly 200 s to detect. Admission separately verified the recorded lifetimes.

### Predictive consistency

For the selected midpoint m₀ and wall w₀ the prior prediction for entry e is w₀ + f(e−m₀), where f is the previous nominal/adjusted ratio. The next selected reading gives the one-step residual w₁−w₀−f(m₁−m₀). A target rate cannot affect its own prediction. This residual checks local movement between selected readings. There is no independent measurement of wall time at dispatch.

| Workload | Path | Absolute one-step residual (ns) | Signed median (ns) | Raw / padded misses | Rate changes | Absolute cumulative residual (ns) |
| --- | --- | --- | --- | --- | --- | --- |
| Desktop | reference | 65.64 / 176.76 | 0.076 | 3 / 3 | 225 | 1,401.02 / 3,526.96 |
| Desktop | compact | 27.88 / 86.28 | -1.351 | 1539 / 7 | 225 | 325.94 / 3,232.50 |
| Loaded | reference | 57.22 / 163.80 | -0.574 | 0 / 0 | 171 | 196.53 / 1,270.81 |
| Loaded | compact | 17.09 / 81.09 | 0.132 | 1568 / 1 | 172 | 55.29 / 624.50 |

The compact one-step absolute residual had a lower p95 in both workloads. Equal counter endpoints can make the bracket-only interval too narrow. Across matched observations the padded interval missed zero 11 times, all coincident with a change between successive reported ratios. This is an exploratory association. The instant of a rate change between queries remains unknown.

The raw interval allows f times the two bracket half-widths. The sensitivity interval adds f × 200 ns plus 200 ns for two counter and two wall allowances. Miss counts use zero outside the corresponding residual interval. The v1 cumulative residual retains its original epoch and rounding rules. A small internal residual cannot establish synchronization to UTC.

## B10.2 • Locating a station event on QPC

**None of the 7,886 available immediate estimates met the 300 µs half-span target.** After the subsequent observation arrived, 230 of 7,719 available settlements met it (2.98% of available or 2.91% of 7,902 submitted events). Only 11 met both the width and one-second deadline. None met both width and a 500 ms deadline.

The experiment screened five archived sessions with the pinned upstream reader. Each accepted sample became an event identified by station TSF and its actual receipt. The solver never saw that event's capture bracket. It used the preceding sample alone for immediate prediction and the two neighbors for settlement. The original full-record screen still used the sample during admission, so the exercise is conditional on that screening. The earlier B9 forward grid at known QPC and this inverse leave-one-out study answer different questions.

| Accepted | Immediate available | Immediate median / p95 (µs) | Settled available | Settled median / p95 (µs) | Settled ≤300 µs | Median worst lag (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| 3588 | 3586 | 355.51 / 532.11 | 3579 | 314.00 / 362.26 | 171 | 1,023.859 |
| 3582 | 3578 | 362.90 / 547.07 | 3567 | 320.60 / 370.94 | 32 | 1,023.106 |
| 297 | 296 | 351.58 / 488.69 | 293 | 308.98 / 352.99 | 11 | 1,024.811 |
| 289 | 287 | 353.12 / 545.86 | 280 | 310.81 / 356.38 | 16 | 1,022.123 |
| 146 | 139 | 553.51 / 798.78 | 0 | — | 0 | — |

Immediate prediction lost 9 events to absent sequences and 7 to stale gaps. Settlement lost 18 to absent sequences and 165 to stale gaps. In the 146-sample session, removing the measured point leaves adjacent supports too far apart for the three-second gate. All available intervals overlapped the withheld capture bracket. Immediate intervals fully contained 7,575 and partially overlapped 311. Settled intervals fully contained 7,236 and partially overlapped 483. A partial overlap cannot locate the true hardware sampling instant.

The solver inverts both sides of the station envelope with rational arithmetic before rounding outward. It includes one tick of capture quantization, one microsecond of TSF quantization, a declared ±200 ppm rate range and one 25 µs pairwise jump allowance. Both supports must also be compatible with each other. A separate calculation checks the two extremal roots and common event-value feasibility using the pinned forward equations. These are conditional outer intervals. They do not establish AP synchronization or physical sampling accuracy.

### Synthetic phase sensitivity

For every fifteenth sequence position starting at one, five hypothetical TSF events follow that anchor. The modeled receipt is the later of the anchor arrival and the upper predicted event time rounded up plus 2 ms. Each row is a different scenario on the same 528 anchors. These are synthetic events. Do not add them to the number of held-out measurements.

| Phase after anchor | Events | Immediate ≤300 µs | Settled ≤300 µs | Settled by 250 ms¹ | By 500 ms¹ | By 1 s¹ |
| --- | --- | --- | --- | --- | --- | --- |
| 100 ms | 528 | 495 | 517 | 0 | 0 | 505 |
| 250 ms | 528 | 492 | 517 | 0 | 0 | 505 |
| 500 ms | 528 | 453 | 512 | 0 | 18 | 501 |
| 750 ms | 528 | 146 | 491 | 18 | 486 | 486 |
| 900 ms | 528 | 0 | 487 | 484 | 484 | 484 |

¹ Counts require both a half-span ≤300 µs and worst-case lag within the stated deadline. The JSON also includes 50 ms and 3 s thresholds. In the modeled cases all immediate hits met the 50 ms deadline.

An event close to a previous sample can have a useful immediate interval. An event shortly before the next sample can benefit from a short wait. At 500 ms, 512 eventual intervals met the width allocation but only 18 also met the 500 ms deadline. This dependence on phase argues for a deadline-aware provider that can abstain, with a measured event-association path before any physical claim.

## B10.3 • Retrospective and live network feasibility

**The measured QPC pilot still has no post-acquisition bound.** The original pilot reproduced exactly on both B9 grids. No 60 s window formed out of ten. The three 200 s acquisition windows had a median radius of 49.120773 ms. Everything below is an offline calculation or simulation.

### Why carrying the midpoint forward fails the proposed live budget

For a fixed address needed in every window, three sustained successes per nonoverlapping window require W ≥ 3 × (post-return spacing + query duration), even ignoring other work. Three samples can fit between two gaps once. Repeating that density indefinitely requires a third gap. The current client enforces 4.1 s per ordinary address or 256 s for the NIST class, after return. With zero return cost the optimistic minimum W is 12.3 s for the ordinary case and 768 s for the latter.

Carrying a completed midpoint interval to window close grows each side by ceil(100 ppm × W/2). At those minima the added radii alone are 615 µs and 38.4 ms respectively. At 60 s the charge is 3 ms. The 400 µs route has room for at most 4 s of transport at zero starting radius, so W would have to be at most 8 s. This conflicts with fixed-address sustained density for the current completed-midpoint design.

This argument applies to the declared transport rule and roster requirement. It does not rule out an event-specific bound calculated directly at another epoch, a justified tighter rate prior, a different source arrangement or a calibrated local reference. Final eligibility also depends on whole-run source identity. Close is an optimistic hypothetical availability time, with no processing or final identity-check delay.

### Virtual client study

Each case uses 360 rounds and four synthetic names. Unless specified, the cadence is 10 s, grid 60 s, symmetric round trip 200 µs, outward root distance 20 µs, zero server processing and no link interruption. The production client loop receives virtual clocks, sleep, replies and in-memory destinations. Schedules are deterministic. The client marks sends after return, honors per-address pacing through reordered rounds, sleeps 50 ms after each query and silences a rejected address. Final sleep never closes an additional window.

| Scenario | Judged | ≥3 voters | ≥3 agree | Median midpoint / close (µs) | Within 400 µs at midpoint / close |
| --- | --- | --- | --- | --- | --- |
| 10 s cadence | 54 | 54 | 54 | 3,110.960 / 6,110.960 | 0 / 0 |
| 15 s cadence | 84 | 84 | 84 | 3,110.960 / 6,110.960 | 0 / 0 |
| 20 s cadence | 114 | 114 | 114 | 3,110.960 / 6,110.960 | 0 / 0 |
| 30 s cadence | 174 | 0 | 0 | — / — | 0 / 0 |
| 60 s cadence | 354 | 0 | 0 | — / — | 0 / 0 |
| 36 ms round trip | 54 | 54 | 54 | 21,003.800 / 24,003.800 | 0 / 0 |
| Minimum near center | 54 | 54 | 54 | 126.040 / 3,126.040 | 54 / 0 |
| Second shuffle | 54 | 54 | 54 | 3,110.960 / 6,110.960 | 0 / 0 |
| One timeout | 54 | 54 | 54 | 3,110.960 / 6,110.960 | 0 / 0 |
| One address silenced | 54 | 54 | 54 | 3,115.980 / 6,115.980 | 0 / 0 |
| Shared address | 54 | 0 | 0 | — / — | 0 / 0 |
| Same operator alias | 54 | 54 | 54 | 3,115.980 / 6,115.980 | 0 / 0 |
| Silenced aliases | 54 | 1 | 1 | 3,115.980 / 6,115.980 | 0 / 0 |
| 5 s cadence, 15 s grid | 114 | 114 | 114 | 860.960 / 1,610.960 | 0 / 0 |
| 256 s cadence, 768 s grid | 114 | 114 | 114 | 38,499.820 / 76,899.820 | 0 / 0 |

All counts here are after the first five acquisition windows. Every judged window remains in the denominator. The actual quorum radius uses the farther outer endpoint around the fitted point, including split majorities. A formed overlap needs three agreeing operators for this screen. An alias that names two operators at one address excludes both, while multiple names for one operator do not multiply its votes.

Equal delays select the earliest reply. At 10 s cadence, all 54 judged windows had adequate density, yet their selected observations were far from the midpoint. A deliberately constructed 2 µs delay difference made the central replies the minima in a separate sensitivity case. The median midpoint radius fell from 3,110.960 to 126.040 µs and all 54 fit retrospectively. The median at close was still 3,126.040 µs. This comparison demonstrates selection sensitivity. It gives no basis for adding real delay.

### Delay limits for one source

For a zero-processing exchange of network delay D and endpoint allowance A, the full diameter is D + 2A + g(x−q₁) + g(x−q₄). Each g is independently rounded upward at 100 ppm. A contains root distance plus 1,000 ns quantization. The table gives the largest D in ns that fits an 800,000 ns full diameter for an exchange at or before the target. This is a source screen, separate from a majority vote.

| Selected midpoint age | Root 0 µs | Root 20 µs | Root 100 µs |
| --- | --- | --- | --- |
| 0 s | 797,920 | 757,924 | 597,940 |
| 1 s | 597,999 | 557,999 | 397,999 |
| 2 s | 397,999 | 357,999 | 197,999 |
| 3 s | 197,999 | 157,999 | Infeasible |
| 4 s | Infeasible | Infeasible | Infeasible |

At age 3 s and root distance 20 µs, 158,000 ns produces an 800,001 ns diameter. The largest admissible delay is 157,999 ns. The smallest measured selected delay in the B9 pilot was 35,949,516 ns.

### Independent verification

The proposed reference route has 100 µs total. SPEC R12 still requires a separately justified source uncertainty ≤50 µs from a GNSS-disciplined stratum-1 reference with PPS on a wired LAN. At that source ceiling, at most 50 µs remains for transfer, association, calibration terms and absolute bias. No cancellation is assumed. Bind the same event, boot and epoch, keep the reference out of voting, fitting and tuning, and separate calibration from held-out validation. No such independent evidence was available. No live external poll, station command, clock change or hardware activation occurred.

## Review and limitations

Astra 6.3 at high reasoning effort reviewed the proposed design before the plan was frozen. Follow-up review reproduced a counterexample where each support could agree separately with the event by spending a phase allowance twice. The solver now checks the supports directly under a single pairwise 25 µs allowance. The independent forward check uses the original pinned rate equations. Correcting the pair rule left all five archived session outputs byte-identical.

The review also distinguished internal forecast calculation from actual return. A delayed-return test now rejects a forecast reaching previous-state expiry while the new point is still tracking. The synthetic network allowance uses the preceding floating-point value to give the intended 21,000 ns outward per endpoint, including 1,000 ns quantization. The isolated timeout occurs in a judged window. The source-identity tests distinguish a shared address, operator aliases and address-wide silence. No change to the live recorder or frozen protocol occurred during the series.

The independent Windows arithmetic check agreed on 6,400 frames, 6,389 computed forecasts and 3,174 pairs. It shares input admission and the v1 model. The public repository contains no private recording or native build. Experimental schedules used simulated endpoints. Neither the station nor network results can be added to these Windows observations as a common-event measurement.

## Next experiment

A repeat Windows comparison should randomize order across many shorter blocks, measure the status and model stages separately, and retain the current power and validation safeguards. A second useful test is a deadline-aware station estimator with explicit event association. Compare earlier-only, bounded wait and abstention on the same events, then test retrospective network bounds evaluated at the event itself. A live alternative needs a justified holdover rate or an independent local time reference. Any such change needs separate held-out validation. Preserve the default Windows observer and both station acquisition holds.
