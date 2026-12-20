# B14.12A • Which independent fact would change the decision?

[Results](FINDINGS-B14.12A.md) · [Implementation](JOINT-B14.12A.md) · [Producer requirements](PRODUCER-B14.11A.md) · [Acquisition boundaries](VERIFICATION-B14.8A.md)

## Recommendation

Pursue a supported record that places a **specific identified radio event** on the host axis with calibrated uncertainty. Then measure how far that time may be projected through normal gaps, missing updates, discontinuities and validation. A consumer can separately request a timestamp for the original event, an interval for station time now, or a mapping to a common clock. Age matters differently for each. An interface returning a validated interval and an explicit unavailable state is a worthwhile design. This study publishes no clock.

| Decision | Evidence that would change it | Falsification gate |
|---|---|---|
| Is it the same event? | Supported event token, valid TSF bank, generation and quantization, freshness and signed skew | Duplicate, cached, mixed-source or unowned data must revoke support |
| Can we place the event? | A calibrated, independent QPC/SoC or QPC/radio observation that cannot move with the hidden common phase | Translate both latent clocks inside the original brackets. If the extra observation would be unchanged it does not break that ambiguity |
| Can we bridge the next gap? | A prospective rate and correction envelope, or sufficiently frequent bounded observations | Two legal futures diverge, or one gap plus measured time to use exceeds the strict budget |
| Can two devices agree? | Independently identified common event with calibrated receive-chain differences on both devices | Unknown receiver asymmetry, missed event, different clocks or unobserved mapping change |
| Can we claim UTC? | Independently traceable reference and characterized time transfer through the endpoint | Shared path, unbounded asymmetry, no absolute epoch, unknown reference quality or unaudited loss |

First look for documented provenance or a pre-existing calibration record that links the observation to a host instant. Verify that the proposed record has a different dependence on the unknown delay. A new log of the same event downstream can leave the ambiguity untouched. A physical comparison, second receiver or new capture would need separate authorization. Neither acquisition hold is relaxed.

## Two different limitations

**Placement.** With both clocks at the centers of their bins, shifting every physical read and adjusting unobserved origins can preserve all words and elapsed intervals. A generated example has two solutions 205 µs apart. Correlation alone cannot distinguish them. A second station with the same driver still has its own unknown delays. If its phase error is b₂ and the first station's is b₁, the difference contains b₂−b₁. Only a truly common term cancels. A documented per-frame event with an independently bounded host relationship could change this conclusion. No entitlement to this hardware path has been demonstrated.

**Progression.** Even with exact placement and value, the last observed clock can continue at 1±200 ppm without changing a single earlier measurement. The two future readings differ by 400 µs after one second. Even zero jumps exclude a strict 100 µs guarantee at 500 ms or later for this pair. With a 0.5 µs bin allowance and 25 µs discrepancy, the single-sample sufficient midpoint condition is stricter.

```text
placement + 0.5 + 25 + rate_ppm × age_seconds < 100   (µs)
```

At ±25 µs placement, center age must stay below 247.5 ms with the original rate. At a hypothetical 1.023 s maximum age this same formula needs less than 48.3871 ppm, and at 3 s less than 16.5 ppm, plus the separate expiration rule. The illustrative 23 ms is typical delivery and cannot stand in for a maximum. In both hours the first-half minimum failed later. Short-term relative stability cannot exclude a later TSF correction.

For regularly spaced centers and a gap of m missed positions, charge (m+1)/frequency plus worst time to **actual use**. The following are strict remaining budgets at ±25 µs placement in the symmetric midpoint model.

| Hypothetical rate | No miss | One missed position | Two misses |
|---|---:|---:|---:|
| 1 or 2 Hz | No continuous guarantee | None | None |
| 5 Hz | <47.5 ms | None | None |
| 10 Hz | <147.5 ms | <47.5 ms | None |

For a serial controller, service also has to fit the period. At 10 Hz that is at most 100 ms. The two hours already include accepted submission-to-Q peaks of 137.7340 and 149.3928 ms at the original workload. This does not predict the distribution at another cadence. The [B14.5 budget](CADENCE-B14.5.md) retains its more conservative 247.475 ms boundary, and the actual controller limit remains 2 Hz.

## What the reviewers changed

Astra 6.3 High proposed eliminating past observations with four extrema and a closed matrix of difference constraints. It checked the implemented solver against a separate full graph on 32,078 feasible prefixes and 1,531 first conflicts. It also checked the independent archive arithmetic, including 31,608 endpoint comparisons and 200 phase-transfer cells. Its archive reconstruction used saved membership. The primary study separately required native and pinned input checks.

Mythos 5.2 High reviewed the problem and previously published aggregates independently, without files, hardware or the other review. Its transfer-window experiment, substitution control, past-only forecasts, perturbations and the follow-up [retrospective test](RETROSPECTIVE-B14.12A.md) led to the additional results. Its reasoning on future rate divergence and the usefulness of a host event tie is supported. Several qualifications matter.

- **A phase tie ages.** At the assumed variable conversion, starting from an independent SoC event with QPC half-width p, a later tag ΔS counts away transfers with half-width at most p plus ΔS + 1,000,038 additional ps for two word bins and rate spread. Add the verified skew radius. A tie at the same event needs no extra difference bin. At 30 million counts the additional cost is about 31 µs. One anchor per epoch cannot be treated as a permanently fixed mapping.
- **Placement and rate both bind.** A fast delivery path does not repair the original placement. Exact placement alone does not repair the one-second cadence. The tie scenarios charge time from submission and use the smaller of the physical bracket width and the hypothetical transferred width. They do not assume a particular phase was observed.
- **A signed constant may be indistinguishable in counter differences, yet physically impossible in the bracket.** A fixed 400 µs separation would exceed the narrowest observed bracket of 198.3 µs. Histories must pass all constraints together.
- **An acceptance rate is not a confidence bound on truth.** The histories overlap, have been studied before and are conditionally screened. We did not use independent Bernoulli trial limits, treat a zero innovation as perfect timing, or infer a latch from the shape of a delay histogram.
- **Next experiment.** Before pursuing a new sampling campaign, require a credible route to independent physical placement and a prospective continuity specification. Test placement with a shared translation and progression with the forked continuation. If the target is agreement between devices, study shared event identity and differential calibration separately from UTC. No new vendor capability is inferred.

All values here are engineering sensitivities. There is no measured absolute station, AP or UTC accuracy, independent calibration, live optimization or administrative change.
