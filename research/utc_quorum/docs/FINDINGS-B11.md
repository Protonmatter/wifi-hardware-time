# B11 • Application clock delivery, station deadlines and direct network bounds

18 December 2026 · [Plan](EXPERIMENT-B11.md) · [Caller amendment](EXPERIMENT-B11-RETURN.md) · [Procedure](LOCAL-CLOCK.md#experiment-b11) · [Clock ownership](CLOCK-OWNERSHIP.md)

**Keep the existing default. The native lookup did not satisfy all four order and workload conditions.** Across both workloads and both call orders, the externally timed native median was 14.00–25.00 µs and the Python median was 22.80–34.80 µs.

All 11 previous adjustment misses are compatible with a single unknown transition. On measured station hold-outs the 300 µs half-span and 500 ms deadline still had zero joint successes. Direct event bounds were feasible in selected low-delay simulations. The actual network pilot still supplied no post-acquisition bound.

## B11.1 • Application-side clock lookup

A separate producer refreshes an immutable local wall mapping four times per second. It takes seven native readings, samples power, Windows adjustments, awake time and utilization, updates the existing model, then publishes one generation. A consumer marks one QPC event approximately 125 ms after the refresh deadline and requests that same event from both the Python and native calculations. Both use the previous published wall anchor and nominal/adjusted ratio. No adjustment or power call runs inside either lookup.

Each series used four 162 s periods in desktop, loaded, loaded, desktop order. Each period started with eight warm-up slots, then 32 blocks of 20 scheduled events. A deterministic permutation assigned 16 blocks to each lookup order. A hashing worker ran in the two loaded periods. Other activity, including development and verification on the same machine, was uncontrolled. The consumer is deliberately phased away from publication. This does not characterize arbitrary event phases, a continuously saturated service or a hardware interrupt path.

### Caller-timed decision

On one Windows ARM64 host with a 10 MHz QPC, the externally timed series recorded 2,560 of 2,560 planned scored events and 2,560 of 2,560 scored publications. The independent arithmetic check covered 5,176 returned values including warm-up. 2,560 scored pairs were eligible. Excluded pairs by reason amounted to none. Native won 1,672 of 2,560 strict comparisons. Its paired median difference was below zero in 83 of the 128 blocks. The failed conditions were Desktop with Native first (median, wins), Loaded with Native first (median, wins).

Paired tables show median / nearest-rank p95. The caller takes one QPC timestamp immediately before each invocation and another immediately after it. The timestamp result is checked for current identity and expiry before acceptance. Report the post-return check separately.

| Workload | First call | Pairs | Python µs | Native µs | Strict native wins | Result |
| --- | --- | --- | --- | --- | --- | --- |
| Desktop | Native | 640/640 | 22.80 / 42.50 | 25.00 / 40.90 | 92 | Hold |
| Desktop | Python | 640/640 | 34.10 / 64.20 | 14.30 / 23.10 | 628 | Pass |
| Loaded | Native | 640/640 | 24.50 / 40.00 | 24.75 / 39.20 | 318 | Hold |
| Loaded | Python | 640/640 | 34.80 / 50.00 | 14.00 / 17.70 | 634 | Pass |

Each workload and order had to retain at least 608 of 640 pairs. The native call needed a median at least 10% lower than Python, p95 at most 50 µs and no higher than the Python p95, and at least 60% strict paired wins. Both lookup values had to agree with the independent exact arithmetic. The 50 µs service target is separate from any placement uncertainty. Adjacent observations share state and are not independent replications.

| Workload | First call | State age (ms) | Native post-check (µs) | Direct witness (µs) | Witness absolute residual (ns) |
| --- | --- | --- | --- | --- | --- |
| Desktop | Native | 124.81 / 125.26 | 2.50 / 4.30 | 10.20 / 17.50 | 43.50 / 70.75 |
| Desktop | Python | 124.81 / 125.26 | 1.10 / 1.60 | 10.20 / 16.80 | 43.51 / 71.38 |
| Loaded | Native | 124.77 / 125.12 | 2.60 / 4.70 | 10.30 / 14.90 | 39.93 / 74.68 |
| Loaded | Python | 124.73 / 125.08 | 1.10 / 1.40 | 10.20 / 12.90 | 41.32 / 76.36 |

A single native wall witness runs after the two calls. Its residual compares the same published rate and anchor with the witness's own selected wall at its own midpoint. A rate change may intervene. Neither this check nor the exact Python/native agreement measures UTC accuracy. A new publication or expiry can still intervene after the final check and before a downstream action.

### Refresh and power costs

| Publisher stage | Median (µs) | p95 (µs) |
| --- | --- | --- |
| AC status getter | 91.90 | 147.90 |
| Adjustment query | 5.60 | 7.10 |
| Model push | 43.70 | 75.70 |
| Full refresh through publication | 227.10 | 393.50 |
| Deferred update audit | 34.30 | 51.90 |

The refresh remains necessary even though its work moved off the consumer path. Status, adjustment and model calls are included in publication time. The audit follows publication. Quantiles are separate and cannot be added. The source and consumer share a process. Nonblocking snapshot reads can abstain while a writer owns the lock.

The second series recorded 2,597 AC readings out of 2,597 status snapshots, 0 line changes, 0 tracked state changes, 0 reports of discharge and 0 gaps. After served events, the next update was continuous for 2,556, started a boundary for 0 and was unknown for 4. These are status observations. They cannot identify a physical cable change or a charging policy.

### Internal timing series

The [first recorder](EXPERIMENT-B11.md) sampled `ready` just before constructing the return object. Review identified the gap before the first series finished. The [amendment](EXPERIMENT-B11-RETURN.md) fixed the physical-return measurement before a second full collection. Both original seals remain separate. The first writer digest and its private bytes are preserved. The initial series has 2,558 eligible pairs. The enclosing span uses adjacent caller observations and can include intervening work. The table below is diagnostic only. Its timings are never pooled into the decision.

| Workload | First call | Matched | Python internal (µs) | Python enclosing (µs) | Native internal (µs) | Native enclosing (µs) |
| --- | --- | --- | --- | --- | --- | --- |
| Desktop | Native | 640 | 24.80 / 37.30 | 35.60 / 56.30 | 19.10 / 30.10 | 29.40 / 47.90 |
| Desktop | Python | 640 | 31.40 / 49.50 | 41.20 / 66.20 | 12.40 / 20.60 | 23.20 / 37.50 |
| Loaded | Native | 640 | 25.00 / 39.40 | 35.75 / 63.50 | 18.80 / 31.10 | 28.90 / 49.40 |
| Loaded | Python | 638 | 31.10 / 48.10 | 40.65 / 69.60 | 12.40 / 16.70 | 22.80 / 36.20 |

## B11.2 • Where the 11 misses went

The [transition replay](../verification/transition_bounds.py) verified B10's source seal, 3,174 matched pairs and all 6,348 individual observations. The 11 misses occurred in 793 observations where the reported ratio changed. That is 1.39% of the changed cases. None occurred among 5,555 unchanged cases. All 11 are compatible with one unknown transition between the two readings of adjustment state.

| B10 stratum | Observations | Prior misses | Switch misses | Prior median / p95 abs. residual (ns) | Median added width (ns) |
| --- | --- | --- | --- | --- | --- |
| Ratio changed | 793 | 11 | 0 | 44.99 / 220.13 | 25.02 |
| Ratio unchanged | 5555 | 0 | 0 | 34.89 / 143.43 | 0.00 |
| Previous misses | 11 | 11 | 0 | 1,344.62 / 6,789.83 | 3,920.37 |

The third row is a subset of the first. Old and new ratios are treated as exact for this sensitivity. A switch can occur as early as the start of the preceding adjustment call and as late as the current return, including after the second wall observation. Each QPC endpoint receives a 100 ns allowance, and the observed wall difference receives ±200 ns. For each pair the extrema of integrated movement were checked independently at the clipping points. No previously covered case became a miss, and no decision changed just from integer rounding.

The 11 misses needed a median **increase in full interval width of 3.920 µs** under the switch scenario. That is extra uncertainty paid after observing both rates. It cannot improve a timestamp already issued. Equal rates at the two calls cannot rule out an unobserved excursion.

The median one-step absolute residual across all observations was 35.79 ns with the preceding reported ratio, compared with 8.60 µs using unit rate on exactly the same observations. The comparison tests whether adjustment data helps prediction. It does not simulate disabling W32Time.

## B11.3 • Return, wait or abstain

The [station policy](../clock_observer/deadline.py) receives the station timestamp, sequence and receipt, never its own measured QPC bracket. It tries the designated prior sample, then waits up to a fixed receipt-based cap. A candidate must fit the 300 µs outward half-span and the age limit D measured from the earliest compatible event time. The two limits are checked separately. Equal-time arrivals precede the timer. A valid early result is final. If a predecessor arrives late with the successor already present, strict settlement checks both. An unresolved request ends without an estimate.

**Each row below starts with 7,902 archived events.** Counts are successful releases. These are decisions conditional on the original full-session screen. The archive screen can use later records, so a real-time admission watermark has not been validated. Simulated receipt timing omits the cost of online screening, computation and application scheduling.

| Age limit | No waiting | Wait ≤250 ms¹ | Wait up to age limit | Abstentions² |
| --- | --- | --- | --- | --- |
| 50 ms | 0 | 0 | 0 | 7902 |
| 250 ms | 0 | 0 | 0 | 7902 |
| 500 ms | 0 | 0 | 0 | 7902 |
| 1,000 ms | 0 | 0 | 11 | 7891 |
| 3,000 ms | 0 | 0 | 230 | 7672 |

¹ The shorter of 250 ms and D. ² Using the largest allowed wait for that row.

No policy met the joint width and age constraints on a held-out event with D ≤500 ms. With a one-second deadline, 11 could be served. At three seconds 230 could be served, or 2.91%. All released intervals overlapped their hidden bracket. This checks consistency without an independently known sampling instant.

### Phase sensitivity on the same five supports

Each row uses 528 hypothetical event times on recorded station samples. The event is placed at the listed TSF phase after the selected anchor. Its receipt follows B10's synthetic upper-endpoint rule with 2 ms added. These counts remain separate from the measured hold-outs.

| Synthetic phase | No wait, D=250 ms | Wait, D=250 ms | Wait, D=500 ms | Wait, D=1 s | Wait, D=3 s |
| --- | --- | --- | --- | --- | --- |
| 100 ms | 495 | 495 | 495 | 517 | 517 |
| 250 ms | 492 | 492 | 492 | 517 | 517 |
| 500 ms | 453 | 453 | 459 | 512 | 512 |
| 750 ms | 146 | 161 | 490 | 490 | 491 |
| 900 ms | 0 | 484 | 484 | 484 | 487 |

At 900 ms after the preceding sample, allowing a wait of up to 250 ms changes coverage from 0 to 484 of 528 in this scenario. At 100 ms, 495 already meet the same age and width limits without waiting. A timer can improve coverage in favorable phases. The measured hold-outs show why the application still needs a reliable unavailable state.

## B11.4 • Evaluate the bound at the event

The [event solver](../verification/event_network.py) carries each lower endpoint from q₄ and each upper endpoint from q₁ to the target x, separately rounded outward. At 100 ppm it checks every chosen interval against the existing production rule. The roster uses completed observations as of the cutoff. The trailing send window is half open. The q₄ cutoff is optimistic because user-space receipt precedes validation. Link and completion checks on the archived pilot remain retrospective.

The original pilot reproduced B10's two grids. There were zero formed windows at 60 s and all three 200 s windows were in acquisition. No real post-acquisition radius is available. The results below are simulations of the current client loop. No public server was queried.

### Direct event sensitivity at 100 ppm

The comparison changes the event time, the exchange selection rule or both. Reported radii are medians at the actual target, using only evidence available by that target. At a boundary, sends precisely on that boundary belong to the next window. A target 250 ms later can include recent replies from the new round. The 10 s cadence uses a trailing 60 s window, and 5 s uses a trailing 15 s window. All non-stress cases use a 200 µs round trip and 20 µs root distance except the 2 µs selection perturbation in the central case. The first five events are acquisition in each series.

| Virtual network | Event | Judged | Min-delay radius (µs) | Min-width radius (µs) | Within 400 µs, min-width |
| --- | --- | --- | --- | --- | --- |
| 10 s, equal delays | Boundary | 54 | 6,110.960 | 1,110.960 | 0 |
| 10 s, equal delays | +250 ms | 54 | 5,135.960 | 135.960 | 54 |
| 10 s, central minimum | Boundary | 54 | 3,110.960 | 1,111.960 | 0 |
| 10 s, central minimum | +250 ms | 54 | 3,135.960 | 136.960 | 54 |
| 5 s, equal delays | Boundary | 114 | 1,610.960 | 610.960 | 0 |
| 5 s, equal delays | +250 ms | 114 | 1,135.960 | 135.960 | 114 |
| 10 s, 36 ms delay | Boundary | 54 | 24,003.800 | 19,003.800 | 0 |
| 10 s, 36 ms delay | +250 ms | 54 | 23,028.800 | 18,037.400 | 0 |

B10's 615 µs minimum transport charge concerned carrying an already formed midpoint estimate to close. B11 computes a new bound from raw observations at x. This avoids that specific second transport. It remains sensitive to the age of the available observations. At the 10 s boundary the narrowest-interval rule yielded 1,110.960 µs. At +250 ms it yielded 135.960 µs and all 54 met 400 µs. In the 36 ms delay case the comparable +250 ms radius was 18,037.400 µs.

The offset point here is the integer median of the unmoved selected offsets among the deepest overlapping operator representatives. Retain the full strict-majority region and measure the farther outer endpoint, even if the point falls outside. At least three agreeing operators are required. This diagnostic point and the narrower-at-event selection are experimental. Neither alters the production estimate. A separate late-reply control held the event fixed and moved the cutoff by 250 ms. Voters increased from three to four. Later availability cannot justify backdating a decision.

### Rate sensitivity

Median radius at the boundary in µs, using event-width selection. Only 100 ppm is the existing declared assumption. All lower limits require independent evidence across platforms, operating states and held-out time spans before adoption.

| Rate limit | 10 s cadence (µs) | 5 s cadence (µs) | 36 ms delay (µs) |
| --- | --- | --- | --- |
| 100 ppm | 1,110.960 | 610.960 | 19,003.800 |
| 50 ppm | 615.980 | 365.980 | 18,512.400 |
| 25 ppm | 368.490 | 243.490 | 18,266.700 |
| 10 ppm | 219.996 | 169.996 | 18,119.280 |
| 5 ppm | 170.498 | 145.498 | 18,070.140 |
| 1 ppm | 130.900 | 125.900 | 18,030.828 |

At 25 ppm the ideal 10 s case would meet 400 µs at the boundary. Even 1 ppm would not make the 36 ms stress case meet it. These are conditional calculations. The experiment supplies no new oscillator calibration and no authority to change public polling.

An independently justified GNSS/PPS source must satisfy the 50 µs R12 ceiling. The 100 µs reference route must additionally cover absolute bias, transfer, event association, calibration and holdover. The implementation checks missing terms, mismatched identities, a shared path and the boundary at one ns beyond the allowance. No numerical fit grants qualification. Independent UTC error remains unavailable.

## Does W32Time explain the remaining error?

The adjustment getter took a median 5.6 µs in the slower publisher compared with 91.9 µs for the power getter and 43.7 µs for the model. The service remained running. Its log had no event 262 over the measured B10 and B11 windows. No result identifies the writer of the observed rate changes.

The [service and product analysis](CLOCK-OWNERSHIP.md) distinguishes the Windows clock from the independent estimator. The supplementary calculation holds 40 recorded exchanges fixed. With one illustrative counter rate, three choices of the UTC intercept imply Windows within 0.18 ms or more than 1.8 ms away across all 80 sampled readings. All three have nonnegative one-way delays. These are examples of ambiguity under unknown path asymmetry. They cannot identify which clock offset actually occurred.

## Review, evidence and next test

Astra 6.3 high reviewed the architecture, arithmetic, admission and subsequent corrections. A separate medium-effort review checked W32Time, PTP and vendor clock ownership. The initial recorder's internal timestamp led to the separately frozen second series. Replay now rejects impossible native projections and checks for a replacement even if the immediately following slot is missing. A late station predecessor must be compatible with an already arrived successor. Tests include rate transitions, conflicting delayed supports, next-generation races, native overflow, equal-time deadlines, source aliases, split majorities and negative reference controls.

No live NTP or station probe, clock steering, service change, installed vendor agent, forced power transition or hardware reset was part of B11. Both original holds remain intact. The default observer and independent vote are unchanged. Results are conditional, with no measured same-event UTC verdict.

The next test should compare Windows wall time and the independent application estimate on a common physical event with a calibrated witness. First validate the witness path and keep calibration separate from scoring. Then vary publication phase and loaded call order while measuring tail latency, residuals, expiry and abstention. Only an isolated, separately authorized controller comparison with the same source and transport could identify a benefit from replacing W32Time.
