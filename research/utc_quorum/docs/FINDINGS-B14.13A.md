# B14.13A • Four transient-looking readings and a different use for the clock

19 December 2026 · [Plan](EXPERIMENT-B14.13A.md) · [Calculations and replay](CORRECTIONS-B14.13A.md) · [Reference design](REFERENCE-B14.13A.md) · [Previous evidence](FINDINGS-B14.12A.md)

**The four largest two-spacing flags look like a temporary displacement of one pair.** All four fit that description at word-bin precision in a local common-slope model. A single lasting offset fails in all four neighborhoods even with a 25 µs spread. We also built continuous rate histories with no steps for every epoch. The mechanism remains unidentified. Keep all observations and both acquisition holds.

**The best new use case is a timestamp for an earlier device event.** If a genuine event carries the same SoC counter and can wait for the next pair, a conditional interval supports a strict 100 µs radius at 72.9388% of possible interior counter positions idle and 72.8787% loaded. Every interior position supports 250 µs in this model. No such event stream or independent reference was measured. A current host-clock query cannot borrow that later evidence. Exit 3.

## A1 • What moved?

The B14.12A generated and historical reports reproduced byte for byte. Five recordings cover 7,906 assigned operations, 7,902 timely pairs, four late revocations, 14 extras and 18 expiration-based epochs. Motion analysis uses only pairs available at Q, with ±200 ppm TSF, an additive range of up to 25 µs, and 1,000,037 to 1,000,039 host ps per SoC count. Simultaneity, freshness and source identity remain hypotheses. The [retrospective checks](CORRECTIONS-B14.13A.md) are separate.

### The second opinion and the four cases

Mythos 5.2 High reviewed aggregate evidence independently of Astra 6.3 High. It suggested masking a TSF word, scoring at two spacings and studying a delayed event. On challenge it corrected the remaining budget at ±25 µs placement from 74.5 to **49.5 µs** before the additional placement-growth guard, withdrew the interpretation of a 71.405 ppm discrepancy as a step, and dropped an independent-trial confidence claim. It also acknowledged that a pulse has multiple explanations. Its last suggestion was to flag high ratios of interpolation error at the same center using one versus two neighbors on each side.

Of 7,830 five-word windows, 7,543 met the [short regular definition](DECIMATION-B14.13A.md). Twelve had an outer interpolation error of at least 30 µs, ten in the regular set. Four had a ratio of at least 0.8. All four passed the regularity test and stayed high even after allowing for the three word bins on each axis. Their incoming and outgoing residuals use the **same pre-center rate** trained over at least 60 seconds.

| Session and timely ordinal | Incoming µs | Outgoing µs | Inner error µs | Outer error µs | Ratio |
|---|---:|---:|---:|---:|---:|
| Idle 2,217 | −71.715 | +71.261 | 71.488 | 72.551 | 0.9853 |
| Loaded 3,180 | −99.102 | +96.905 | 98.004 | 98.519 | 0.9948 |
| Loaded 3,257 | −96.070 | +95.938 | 96.004 | 95.503 | 1.0052 |
| Loaded 3,381 | −68.920 | +69.970 | 69.451 | 70.479 | 0.9854 |

Ratios are truncated at six decimal places before display. The separately defined 72-count short-gap screen flagged one of 3,438 eligible idle increments and four of 3,303 loaded. These counts have different denominators. The early 146-attempt recording had no 60-second training baseline.

The [localization follow-up](LOCALIZATION-B14.13A.md) tests one slope against each set of five words, with free intercepts in the indicated groups.

| Local explanation | Bins alone | Plus 25 µs | Plus 45.004 µs |
|---|---:|---:|---:|
| Single intercept | 0 of 4 | 0 of 4 | 0 of 4 |
| One lasting shift at any cut | 0 of 4 | 0 of 4 | 2 of 4 |
| Distinct center only | 4 of 4 | 4 of 4 | 4 of 4 |

At 45.004 µs the two smaller cases also admit a lasting change. This last column is a spread sensitivity including a ±10 µs read-displacement allowance. Neither the ratios nor the fit identify the affected counter. A smooth 60 µs change completed in one second gives the same sampled ratio of one as a 60 µs step. The latter exceeds the original step allowance. A high ratio warrants caution without proving the assumed model failed. There is no basis for deleting these readings.

### Two compatible histories

Every epoch admits a constructive no-step path with continuous base rate. The maximum derivative needed by the chosen trapezoids was 469.836 ppm/s idle and 710.007 ppm/s loaded rounded upward to three decimals. These are sufficient construction limits. TSF steps are not required to fit the pairs. Smooth fitting alone cannot demonstrate physical oscillator behavior.

Moving all hidden samples of an epoch together also leaves every word unchanged. The maximum rigid translations of the constructed center model were 206.9 and 205.9 µs in the idle hour, and 209.3, 198.3, 214.8 and 203.6 µs under load. This checks common translation by constructing both histories. Merely knowing individual bracket widths would be insufficient.

## A2 • What does a smooth-rate model buy?

K bounds how fast the TSF frequency departure can change, in ppm per second. The adjacent-mean lower test and the causal necessary filter have different meanings. Values below a lower limit contradict a necessary condition. Surviving the filter alone cannot certify a physically feasible smooth clock.

| Session | Discrepancy J | Necessary K lower bound | First whole K surviving filter | 500 ms sufficient origins | 1.023 s sufficient origins |
|---|---:|---:|---:|---:|---:|
| Idle | 0 µs | 137.355700 | 138 | 3,576 / 3,588 | 0 / 3,588 |
| Loaded | 0 µs | 191.329316 | 192 | 3,550 / 3,582 | 0 / 3,582 |
| Idle | 25 µs | 87.218069 | 88 | 3,576 / 3,588 | 0 / 3,588 |
| Loaded | 25 µs | 140.983695 | 141 | 2 / 3,582 | 0 / 3,582 |

The fixed-age calculation is an [exploratory boundary check](CONVERSE-B14.13A.md). It grants a fresh independent ±25 µs placement per origin, a 0.5 µs TSF bin radius and a 0.005 µs guard for rate growth across placement. At 200 ms all four rows support every origin. At 2.023 s none do. These are stresses at specified ages, without a claim of continuous availability. Each row uses its own K. The sharp drop at 500 ms under load illustrates the cost of allowing the full discrepancy while demanding future protection. At K=200 and J=25 neither hour supports a 500 ms origin.

With J=25 and variable ±5 µs skew, the lower K limits drop to 67.163213 and 120.845122 ppm/s. At ±10 µs they fall to 47.108761 and 100.706952. Without the SoC link the adjacent test yields zero. At K=10 the simultaneous model with J=25 has one disjoint conflict in idle and three loaded. Each conflict rejects a combination of assumptions. These are not counts of physical corrections.

## A3 • Can identical devices remove the unknown phase?

The synthetic comparison constructs two receivers with positive delays that give identical shared-event differences for **220 µs different clock offsets**. A position reversal still leaves receiver bias. Even independent channel and path reversals leave a fixed host bias. A separate ±4 µs bound on that residual plus ±2 µs per configuration gives a generated 33±6 µs example. Event mismatches, mixed or uniformly stale generations, unverified reversal and disjoint cycle estimates fail closed. No common UTC epoch follows. See the [identification equations](REFERENCE-B14.13A.md).

## A4 • The event must exist

The earlier Windows cross-timestamp experiment obtained no valid tuple. The next useful evidence would be an independently identified event stamped on the same S generation, or a calibrated hardware/host edge with proven linkage to the target clock. A beacon field, host notification and nearby numeric counter are insufficient to establish that relationship. No supported event producer is inferred. [Reference candidates and evidence gates](REFERENCE-B14.13A.md)

## A5 • Past events versus current time

The last sufficient distance from one simultaneous anchor under the stated assumptions is **365,657 SoC counts**. At this distance the radius is 99.999874 µs. The next count gives 100.000075 µs. For each of 7,884 valid gaps, count the strictly interior integer words, excluding both endpoints. The intersection may improve on the nearer anchor. A separate [two-history witness](CONVERSE-B14.13A.md) uses the original unrestricted-derivative discrepancy model and all retained anchors. It does not constrain a stronger, independently justified clock law.

| Possible S positions at strict ±100 µs | Idle | Loaded |
|---|---:|---:|
| Interior words | 3,595,837,822 | 3,591,894,363 |
| Sufficient with nearer anchor | 72.9313% | 72.8485% |
| Sufficient after intersection | 72.9388% | 72.8787% |
| Excluded by compatible histories | 25.1603% | 25.2254% |
| Undecided | 1.9008% | 1.8959% |

Across all five sessions, 5,767,031,793 positions have sufficient support, 2,134,428,925 are excluded and 150,254,366 remain undecided. At 250 µs all 8,051,715,084 positions have sufficient support. These are possible device coordinates between retained pairs. They exclude lost or expired cross-epoch gaps and do not represent observed events, application success, a probability, or UTC accuracy.

### Masked measurements stress a different distance

| Interpolation of an omitted TSF word | Idle | Loaded |
|---|---:|---:|
| Masked centers | 3,584 | 3,574 |
| Absolute center discrepancy p95 | 1.560 µs | 1.983 µs |
| Maximum | 71.488 µs | 98.004 µs |
| Median sufficient interval radius | 184.355 µs | 184.736 µs |
| Additional receipt wait p95 | 1.0224972 s | 1.0205110 s |

One of 7,866 centers exceeded the proposed 97-count diagnostic threshold. None reached 100 µs of observed center discrepancy. All bin centers were in the conditional intervals. Yet zero masked centers had a sufficient interval radius below 100 µs. The minimum observed same-epoch spacing was 934,062 counts. No held-out center sampled the near-anchor region. Prediction agreement cannot validate that unobserved regime. These are overlapping checks on already screened data.

**Decision.** Prioritize evidence of a genuine short-spacing device event, its clock identity and physical reference. Test sub-gap behavior separately from any future host-phase calibration. Retain the current acquisition limits. The [bench design](REFERENCE-B14.13A.md) specifies cadence, missed updates, service, independent reserve and falsification criteria. No higher rate or new hardware trial is authorized.
