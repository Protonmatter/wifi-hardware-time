# B14.8A • How to verify the sampling event

19 December 2026 · [Clock map](CLOCKS-B14.8A.md) · [Findings](FINDINGS-B14.8A.md) · [Handoff requirements](HANDOFF-B14.7.md)

**Design only. No physical run is authorized.** Keep both acquisition holds. The quickest next step is to request an applicable source contract. A faster polling loop or a larger set of the same text records cannot supply the missing event.

## Gate 1 • Obtain the contract

Ask the vendor or platform owner for build-specific answers with scope and version.

1. Identify silicon stepping, board, driver package and image, running firmware, catalog and report schema. Which supported path implements the TSF/QTimer request? Distinguish solicited, automatic, uplink-delay and read-last-value reports. Identify the original byte extent and all source and validity fields.
2. What event initiates sampling? Supply the trigger-to-completion state diagram, hardware event identifier or non-reusable echo, freshness limit, queue and retry rules, behavior during overlapping requests, and maximum report age. For autonomous events provide their independent sequence and age.
3. Define TSF1/2, MAC, virtual interface, link, MLO context and bank selection, TQM selection, global-field validity, and zero or sentinel meanings. What exactly is read or computed? Identify the order of each read, the captured edge, any common register bank, cross-domain synchronization, latch aperture and worst-case signed skew, including asynchronous clock edges.
4. Define raw and converted QTimer frequency, epoch, tick scale, integer rounding, wrap width, coherent multiword read rules, PMM and scheduler time, offset direction, sign and storage. Which updates are atomic across fields? Describe update triggers, effective and publication times, lost-update detection and error bounds.
5. Identify sleep, reset, reassociation, link change, bank reuse and clock-stop behavior. Supply the supported way to retrieve **independent** full words, offset history, trigger markers, original report class and generation. Ask whether diagnostic definitions 20767–20773 describe this path. Include allocation and beacon-update evidence. A debug print time cannot substitute for its physical read time.

Stop if no supported observable or applicable contract exists. No assumption is made that this Surface exposes a timing input. Collecting more logs, probing undocumented controls or changing clock settings is outside this procedure.

## Gate 2 • Choose the observable

| Route | Independent observation required | Strongest supported conclusion |
|---|---|---|
| Applicable hardware design | Documented common edge and coherent capture semantics for both counters, crossing uncertainty and a build-matched report carrying that event identity. Verify the deployed mode and all validity conditions. | Shared-edge semantics with the documented aperture, conditional on applicability. |
| Independent clock bridge | Full raw and converted counter and independently maintained global and selected TSF offsets with effective intervals, provenance, calibration and generation. Independently identify the reference instant for each. | Effective timestamp agreement at a named epoch. A calculated TSF can satisfy this test. |
| Common physical stimulus | A supported event input with an independent reference channel and a verified relationship to both capture points. The instrument must bound the time of each actual read or the same event in each clock domain. | A signed bound on realized skew for observed events. Shared-edge design still needs implementation evidence. |

Preferred laboratory layout, conditional on supported inputs

```text
reference oscillator → calibrated event generator → characterized splitter
                                                    ├─ reference channel
                                                    └─ supported device event
independent time-interval recorder ← documented TSF and counter markers
separate reference-to-QPC mapping  ← calibrated host marker or cross timestamp
```

Calibrate reference drift, channel asymmetry, cables, trigger threshold, timestamp quantization and instrument aperture before and after each block. Swap channels to expose signed bias. Preserve bounds for common errors separately from independent terms. Use a reference independent of this Wi-Fi path and the tested Windows clock. Do not discipline the tested clock during measurement.

An RF alternative needs an independently timestamped frame with unambiguous transmitter, link, direction, frame and retry identity, physical timestamp position, airtime and bounded propagation. Establish the relationship between that frame and *both* sampled counters. A generic action-4 response following a beacon cannot inherit its event time.

## Gate 3 • Preserve the full observation

Store original evidence privately with schema revision, input hashes, calibration certificates, unit and rounding metadata and immutable analysis configuration. Keep a row per attempt including failures and additional rows for independent autonomous reports.

| Record | Required fields |
|---|---|
| Scope and provenance | Run, boot/reset and generation IDs, build hashes, bank, MAC, interface, link and clock IDs, validity bits, generation transition reason, supported mode and trigger type. |
| Event and report | Unique trigger, command or autonomous identity, physical event token, sequence, raw packet extent and version, report class, all raw counter words, selection bits, freshness evidence, lost events, duplicate, missing, late or rejected disposition. |
| Clock mapping | Raw ticks, converted S, TSF, current and calculated terms, global and bank offsets, sign and scale, effective-from, available-at, expiry, uncertainty source IDs and independent bounds. Record both generations at a transition. |
| Independent evidence | Absolute instrument ticks and bracketing intervals for both timing points, channel ID, delay calibration, validity interval and error budget. Keep calibrating observations disjoint from the pair under test. |
| Host and delivery | QPC frequency, submission and completion brackets, log, final companion, receipt, validated availability, handoff and return. Record separately from physical evidence. |

A valid event identity must join the independent and device views uniquely. Check uniqueness before time matching. Resolve coherent full words before unwrapping. A half-word alias, unbounded wrap count, stale generation, missing mapping or invalid selector rejects the event. Preserve it in the denominator.

## Gate 4 • Predeclare a falsifiable experiment

- Freeze supported configuration, sample counts, independent calibration and holdout blocks, clock models, allowed missingness, thresholds and stopping rules before collection. Keep one complete holdout per operating state. Avoid extrapolating a finite maximum to all states. A power or association transition needs separate authorization.
- Vary trigger phase over the quantizer and beacon cycle using a recorded seed. Compare idle and loaded runs separately. Retain every intervening report. Include supported read-last-value and autonomous controls separately from fresh requests. Test reset and bank change boundaries with explicit generations.
- Inject known signed channel delays and swap channel identities. Include zero, both signs and delays straddling the 1, 5 and 25 µs thresholds. Include repeated words, intentionally stale input, reordered and duplicated events, a changed high word, invalid class, a mixed offset generation and an offset derived from the same observation in offline controls. Reject bad inputs while retaining good ones.
- Positive controls must contain their known signed truth, and directional controls must recover the correct sign when the calibrated interval excludes zero. An unexplained control failure, ambiguous join, loss inside a proposed continuous epoch or unbounded channel drift stops qualification. Preserve results and investigate before another block. Never fit a correction on held-out data.

## Gate 5 • Decide what can be claimed

Define positive skew as TSF read later. Map each physical event to the same independent time scale. With brackets `[Tlo, Thi]` and `[Slo, Shi]` the conservative difference is `[Tlo − Shi, Thi − Slo]`. Include all systematic, drift, mapping and quantization terms before testing thresholds. Shared uncertainty cancels only with verified common provenance and coefficients. A difference interval excluding zero refutes an exact common instant under those assumptions. Inclusion of zero establishes compatibility only.

For independent clock closure, evaluate the residual between the reported TSF and the separately predicted TSF at the named event. Charge age and rate uncertainty between calibration and event. A residual becomes a signed elapsed-time bound only with an independently justified monotone rate interval, unit conversion and bounded intervening steps. With a positive rate range divide interval endpoints by both rate endpoints and take the hull. Do not infer two physical read times when one value is calculated.

| Proposed decision | Required result on every admitted event |
|---|---|
| Source and freshness | Valid class, original words, one trigger or independent autonomous event, known age and uninterrupted clock generation. |
| Exploratory pairing | Both signed endpoints inside ±25 µs. This would spend the entire illustrative placement allocation. |
| Preferred pairing | Both inside ±5 µs. At most 20 µs of the illustrative ±25 µs remains for **all** other placement uncertainties combined. |
| Stretch pairing | Both inside ±1 µs, with demonstrated measurement capability at that scale. |
| Atomic capture | Applicable shared-edge design evidence in addition to identity and bounded aperture. No percentile or residual alone suffices. |

Report counts and worst endpoints per state, failures, excluded epochs, denominator and time coverage. No claim for unobserved conditions. Pairing is only one component of [the station budget](FINDINGS-B14.5.md). Assess host placement, service gaps, [notification](FINDINGS-B14.8B.md), station-to-AP mapping and independent UTC validation separately. Do not publish any timestamp to the application reader from this study.
