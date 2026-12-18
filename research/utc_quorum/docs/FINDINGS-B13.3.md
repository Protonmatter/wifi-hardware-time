# B13.3 • Can the proposed reference resolve holdover error?

18 December 2026 · [Plan](EXPERIMENT-B13.3.md) · [Build and use](REFERENCE-B13.3.md) · [B13.2](FINDINGS-B13.2.md) · [R12](SPEC.md#p12-an-independent-reference-l3)

**Physical UTC and oscillator qualification remain on hold.** The host had no physical Ethernet interface and the available project evidence contained no independently calibrated reference bundle. A new local experiment verified pairing and application failure handling on Windows. A separate simulation exercised the full calibration, reference transfer and held-out scoring pipeline. The nominal rate envelope remains 100 ppm plus fitted motion. There is no change to W32Time, the independent voter, the caller default or either station acquisition hold.

## 1. Feasibility on the current host

The standard-user inventory saw 10 MHz QPC, reported AC, one active physical Wi-Fi entry and no Ethernet, serial-port or recognized receiver candidates. The active adapter was Qualcomm FastConnect 7800 with driver 1.0.4374.1300. Windows Time was running. The search covered project evidence and likely local intake locations. A remote source or a device with an unfamiliar name can escape such a check. Neither a working pulse input nor a physical Ethernet path was demonstrated.

No adapter timestamp capability query was attempted against Wi-Fi. Supported and active Ethernet timestamping, cross-clock calibration, PPS lock and physical path independence are unknown. The documented [Windows cross timestamp](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_crosstimestamp) associates a hardware counter with two QPC observations. A receiver, cable or NIC alone cannot supply the required uncertainty certificate. D2, D3 and D8 remain open. See the [instrument requirements](REFERENCE-B13.3.md#establish-the-physical-route-separately).

## 2. Real local observations with a synthetic application clock

The local trial ran from 08:15:30 to 08:18:47 Eastern on December 18. Three 65 s periods used 4 Hz scheduling. One precise wall read per event was bracketed on QPC, followed by a precise adjustment query and caller validation. The Python application reader used four generated sources on its own artificial timescale. It never consumed the live wall or adjustment. The starting QPC coordinate of each wall bracket was the application event.

| Period | Events | Median CPU | Wall bracket p95 | Adjustment available p95¹ | Distinct ratios | Served | Stale |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ordinary desktop | 260 | 4.7% | 9.0 µs | 41.1 µs | 2 | 108 | 152 |
| One hashing worker | 260 | 12.55% | 4.1 µs | 13.9 µs | 2 | 108 | 152 |
| Post-worker desktop | 260 | 4.75% | 6.1 µs | 19.1 µs | 49 | 108 | 152 |

¹ From the beginning of the wall bracket to return of the adjustment query. The first desktop CPU observation lacked a preceding utilization sample. CPU is host-wide.

All 780 events were observed on reported AC. There was one continuous local clock segment per period, no late validation and 777 prior-adjustment forecasts. Each 5 s cycle had 20 planned requests. The 100 ms initial phase and 250 ms spacing put nine before the 2.274780 s deadline in each refreshed cycle. We skipped one of 13 refreshes per period. The clock stayed stale at 30 s and served time at the next 35 s update. All 324 returned timestamps and 456 abstentions agreed with replay. There were **zero** independently referenced events and **zero** station observations. No measured error against UTC can be computed.

### What changed in the recovery period

The table compares p95 absolute discrepancy from the measured Windows wall, in µs. The first value freezes the adjustment known at the start and the second integrates later adjustments at their query return times. The same event set is used in both cases.

| Horizon | Windows per period | Desktop | Worker | Post-worker |
|---|---:|---:|---:|---:|
| 1 s | 63 | 2.050 / 2.050 | 4.451 / 4.476 | 0.913 / 0.858 |
| 5 s | 59 | 3.004 / 3.075 | 4.591 / 4.491 | 30.386 / 1.009 |
| 10 s | 54 | 3.179 / 3.379 | 4.255 / 4.549 | 83.582 / 1.592 |
| 30 s | 34 | 3.748 / 3.429 | 4.627 / 4.605 | 211.816 / 1.883 |
| 60 s | 4 | 1.885 / 0.711 | 4.717 / 0.282 | 228.870 / 1.211 |

At 30 s the upper magnitudes including modeled timestamp sensitivity were 12.280, 13.255 and 9.133 µs for the updated replay. The final period illustrates how a frozen rate can diverge as the observed adjustment changes. The periods were sequential, windows overlap, and other activity was uncontrolled. These figures cannot attribute a thermal effect, a specific writer or an absolute oscillator rate. At 60 s the nearest-rank p95 is the largest of just four observations.

## 3. Independent transfer and same-event rehearsal

The [mapper](../clock_observer/reference.py) takes an earlier contiguous calibration train and a separate train of held-out pulses. It checks the one-second label and hardware-tick progression across the join. Let s be the exact elapsed UTC ns per hardware tick fitted on the calibration train. For an event with surrounding hardware ticks h₁,h₂ and preceding scoring pulse tick p, compute A = s(h₁−p) and B = s(h₂−p). The reference point is the pulse label plus the nearest-even integer midpoint of A and B.

The interval radius adds absolute residual biases and radii for source, transfer and calibration, the larger rounded distance from the midpoint to A or B, and a growth allowance of ceil(s + (B+s) × hardware-rate allowance). That last rate is a declared fractional error of the hardware map. It is separate from the QPC rate being tested. Two cross timestamps must enclose the whole observation, so there is no ±100 ppm QPC screen in the reference calculation. The source ceiling is 50 µs. Total route ceiling is 100 µs including source. The 400 µs application allocation remains independent.

The synthetic transfer used a 1 GHz hardware counter, five earlier calibration pulses, 20 µs source, 15 µs transfer and 5 µs calibration charges, 10.200 µs aperture and a 1 ppm hardware allowance. Its median reference radius was 50.6875 µs and maximum was 51.063 µs. These are test inputs and calculated widths. No instrument provided them.

The [scorer](../clock_observer/qualification.py) retained all 260 simulated observations, including 259 one-step Windows adjustment predictions, 260 station brackets and 108 valid application releases. All 108 application bands contained their synthetic witness intervals. All 108 comparisons of application versus Windows remained unresolved under the conservative absolute-error ranking. The other 152 application requests abstained. A controller ranking requires independent physical measurements.

| Synthetic control, same frozen predictions | Usable reference observations | Five-second nominal result | Application guard result |
|---|---:|---|---|
| +20 ppm trajectory | 260 | 240 covered | 108 covered |
| +150 ppm excursion | 260 | 240 violations | 99 violations, 9 covered |
| Constant −2 ms reference shift relative to generated clocks | 260 | 240 covered | 108 violations |
| One unlocked PPS edge | 252 | 212 covered, 28 gaps | 106 covered |
| One missing event | 259 | 219 covered, 21 gaps | 107 covered |

All five cases keep the same application and Windows predictions. The fixed shift cancels from elapsed frequency measurements while breaking phase accuracy. The excursion survives reference admission. A lost interior event invalidates all windows crossing it. Separate station gaps remove only station comparisons. The tests exercise synthetic controls without loading or contacting a device.

## 4. What a residual-rate bound would require

Given reference intervals [Lᵢ,Hᵢ] and [Lⱼ,Hⱼ], QPC duration d and the frozen application's fitted offset displacement f, the possible residual movement is

```text
[Lⱼ − Hᵢ − d − f, Hⱼ − Lᵢ − d − f]
```

Use f = 0 for the nominal test. For the fitted test subtract the difference of the two exact rounded offset projections from the same starting state. Do not use a subsequent refresh. The complete interval must lie inside the proposed tolerance for a covered result. Disjoint intervals indicate a violation. Partial overlap remains unresolved. Only a released start is required, so stale endpoints remain measurable. No post-expiry prediction is released.

### Measurement resolution and application availability

With endpoint radii U₁ and U₂ and zero midpoint discrepancy, a tolerance ρ × d can contain the full interval only when it covers U₁ + U₂. The same proposed growth must also leave room for the initial guard R under 400 µs. Ignoring sub-ns ceiling effects for experiment design,

```text
U₁ + U₂  ≤  ρ × d  ≤  400 µs − R
```

At the maximum allowed 100 µs per endpoint, resolving 2 ppm takes at least 100 seconds even with perfect midpoint agreement. At five seconds the two endpoints must instead total at most 10 µs, or 5 µs each if equal. That is a design requirement for a five-second 2 ppm test. It does not relax R12 or establish that a receiver meets this requirement.

| Fitted residual scenario | Minimum duration at ±100 µs per endpoint and zero discrepancy |
|---|---:|
| 2 ppm | 100 s |
| 5 ppm | 40 s |
| 10 ppm | 20 s |
| 20 ppm | 10 s |
| 50 ppm | 4 s |
| 54.5948 ppm | 3.663353 s, rounded up |

### Actual support in the steady synthetic example

| Horizon | Nominal pairs | Released starts | 2 ppm covered | 2 ppm unresolved | 2 ppm within application cap |
|---|---:|---:|---:|---:|---:|
| 1 s | 256 | 108 | 0 | 108 | 108 |
| 5 s | 240 | 99 | 0 | 99 | 99 |
| 10 s | 220 | 90 | 0 | 90 | 90 |
| 30 s | 140 | 54 | 0 | 54 | 42 |
| 60 s | 20 | 9 | 9 | 0 | 5 |

At five seconds every eligible 2 ppm forecast would fit the application cap but none can resolve the movement tolerance. At 50 ppm all 99 movement intervals fit, yet only 11 forecasts retain enough application budget. The 54.5948 ppm figure from B13.2 starts with an ideal 127.026 µs radius at publication. Here the clock already has age at the first request. At 54.5948 ppm none of these 99 starts has enough budget for a further five seconds.

For an ideal B12 starting radius and a 2 ppm residual hypothesis, the latest modeled age is 136.487 s. At the route ceiling the idealized zero-discrepancy resolution interval therefore runs from 100 s to 136.487 s. A 120 s trial would spend 240 µs of growth, leaving 32.974 µs of application headroom and 40 µs for midpoint discrepancy after the two endpoint uncertainties. This is a proposed design point under those inputs. The present 65 s periods cannot test it.

### Supplemental 120 s control

After the planned analysis we added a 120 s diagnostic for recordings with at least 481 scheduled events. It leaves the five original horizons and the decision rule unchanged. A separate 125 s unit test supplied 500 generated observations and one initial publication. It exercised 20 long pairs, nine starting with a released timestamp and all ending after expiry. With ±100 µs endpoint radii and a 2 ppm tolerance, all nine rate comparisons were covered at 40,000 ns midpoint error, unresolved at 40,001 ns and violated at 440,001 ns. Only one of the nine starting guards also left sufficient application budget. This control used idealized intervals directly. No 120 s physical result is claimed.

## Review, validation and next decision

| Severity | Finding and effect | Correction and test |
|---|---|---|
| P0 | A one-second shift of all held-out UTC labels could reverse every application result | Require the next labeled second and check tick continuity across calibration. Both UTC shift signs and a constant hardware shift fail. |
| P1 | Missing station data or a sequence jump could leave an apparently continuous station forecast | Require distinct station support through each horizon. One missing interior event removes five one-second station windows and leaves all 256 QPC windows. |
| P1 | Reference path aliases or renamed synthetic exchanges could enter the external lane | Check identities, declared aliases, operator groups and the known generated timestamp pattern independently of host labels. |
| P2 | An external score could be requested with arbitrary bindings or fail to identify changed native data | Restrict the in-memory entry point to simulations, check the original Windows cross records and include freeze and receipt digests in the report. |
| P2 | Adjustment failure and late validation could disappear from the summary | Report adjustment coverage and late returns. Missing adjustment support prevents a sufficient study while preserving QPC diagnostics. |

Astra 6.3 High reviewed the design, reproduced the admission defects and checked the corrections. Independent arithmetic verified 780 local slots, 642 overlapping Windows adjustment intervals, 260 simulated reference intervals, 876 nominal pairs, 360 released-start pairs and 2,160 fitted-rate decisions. The original hardware and instrument chain remains unverified. Non-NDIS native files are bound by digest, and their interpretation still requires independent review.

The next physical decision is to validate a PPS latch on the same hardware counter as two wired crosses and to verify UTC second labels, transfer bias and effective uncertainty. Reserve a blind run with enough uninterrupted history for 120 s windows. Do not infer a future worst case from the observed distribution. Keep station acquisition separate until its holds are resolved. No service or controller replacement is supported by this study.
