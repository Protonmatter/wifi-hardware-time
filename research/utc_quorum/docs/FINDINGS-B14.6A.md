# B14.6A • Can the records identify a fresh hardware capture?

18 December 2026 · [Protocol](EXPERIMENT-B14.6A.md) · [Source ledger and replay](IDENTITY-B14.6A.md) · [Additional controls](IDENTITY-CONTROLS-B14.6A.md) · [B14.5 cadence study](FINDINGS-B14.5.md)

**Hold, exit 3.** The five archives support a reproducible association of diagnostic records with host schedule entries. They cannot establish that the named request triggered a new hardware sample, which physical event the values describe, or how far apart TSF and SoC were read. A repeated timing pattern, an accurate counter translation and a short return path leave those questions open.

The most consequential result concerns instrumentation. Even granting the exact physical time of every SoC reading, two modeled TSF histories with the same observations can differ in placement by 195.800 µs in the idle hour and 188.200 µs under load. A usable hardware bridge needs a verified relationship between the counter reads in addition to an anchor to QPC.

## What the archives establish

The raw and live timing records agreed on all shared fields. Report groups contain a TSF report, a SoC timer diagnostic and the low-word difference record. The two copies originate from the same diagnostic path. Agreement checks the archive and transport. It is not independent confirmation of the underlying event.

| Session | Commands | All groups | Screened in | Late | Unassigned | Final field received after slot processing |
|---|---:|---:|---:|---:|---:|---:|
| Short, 146 | 146 | 146 | 146 | 0 | 0 | 3 |
| Short, 289 | 289 | 289 | 289 | 0 | 0 | 3 |
| Short, 297 | 297 | 297 | 297 | 0 | 0 | 1 |
| Idle hour | 3,589 | 3,595 | 3,588 | 1 | 6 | 27 |
| Loaded hour | 3,585 | 3,593 | 3,582 | 3 | 8 | 20 |
| **Total** | **7,906** | **7,920** | **7,902** | **4** | **14** | **54** |

- All 7,906 successful request receipts recorded 100 zero bytes. The response bodies provide no varying identifier to match to a diagnostic group. Each scheduled report has a host sequence and a matching diagnostic timestamp. The observed report fields contain no demonstrated firmware echo of that sequence.
- Within each recording the TSF and SoC values were distinct across all report groups. Every low-word delay relation held. The global TSF field was zero in all 7,920 groups. A zero in an unqualified field does not identify the global clock or establish its absence. A synthetic change of 2³² to SoC preserves the low-word relation exactly.
- Each session reported one virtual interface context, with 30,608 connection samples and as many health samples in total. There were 249 scheduled slots marked as identity checks. These facts support continuity of the observed host context. A virtual interface cannot distinguish firmware sources or hardware timer generations by itself.
- All 7,902 accepted TSF report logs preceded the recorded request completion. Of four late reports one preceded completion and three followed it. This ordering concerns two host observations. The [prior transport trace](../../../docs/tsf/action4-completion-and-report-contract.md) explains why a successful return alone cannot serve as a sampling fence.
- An initial replay incorrectly required the last diagnostic field to arrive by the controller's processing mark. The 54 later receipts refuted that assumption. The final reader preserves both times, checks the complete group's receipt and uses the later availability boundary before accepting the next operation. A regression rejects a field overlapping the next submission. None of the 54 changed the original station screen.

## What the 14 unassigned reports show

The 14 extra groups occur in the two hour-long recordings. The existing screen accounts for them separately. The final identity reader never promotes one to a scheduled reply or assigns it a request-based capture bracket.

Of 25 adjacent raw edges touching an extra group, seven showed too much TSF movement and seven too little to fit a common simultaneous reading under the ±200 ppm TSF rate, 25 µs jump, +37 to +39 ppm SoC conversion and difference-bin terms. Eleven did not contradict those assumptions.

An exploratory follow-up compared each extra with the closest scheduled report on either side. Seven groups had excess TSF movement entering and deficient movement leaving, three idle and four loaded. The other seven were compatible on both sides. In all 14 comparisons the surrounding scheduled reports were compatible with each other. Some comparisons share neighbors. The pattern warrants retaining report class, timer selection and source context in any future evidence. It cannot identify another producer, classify a specific extra as cached or establish an erroneous scheduled assignment.

## Fresh and earlier capture histories

The original screened sample set splits into 16 segments on missing sequence positions or gaps over three seconds. For each segment, assume TSF and SoC bin centers, no jumps, a variable TSF rate within ±200 ppm, and a host duration of 1,000,037 to 1,000,039 ps per SoC unit. Place each fresh event at least 5 µs inside the assumed host bracket.

1. A simultaneous path exists in every segment, using either submission or the later command log as a hypothetical lower edge. No accepted segment permits every read to occur after the recorded completion while also preceding the TSF log.
2. If the request-side lower bound is unproven, translate the whole segment earlier and change only the unobserved origins. The alternative readings lie **at least 10 ms before their respective submissions** on all 7,902 accepted observations. The translated readings still lie after the preceding full operation or the session start. The translation amounts range from 10.362 to 11.172 ms when rounded outward to three decimals.
3. Each alternative preserves every visible scheduled tag, increment, command and host timestamp within the model. The model does not prescribe the origin of unscheduled events. The earlier construction deliberately assumes the possibility of a stored pair. It does not demonstrate a real cache or measure a 10 ms sample age.

A new value at every scheduled operation therefore does not establish sampling on demand. An independent firmware guarantee of a fresh latch after a matched trigger would rule out the earlier history.

## How far apart could the two readings be?

For two observations let e be TSF physical time minus SoC physical time. A constant e disappears when differencing. Rechecking 5,992,543 pairs under the B14.5 allowances reproduced the same two loaded conflicts at ±100 ppm and none at ±200 ppm. Both require e to **decrease** if all other assumptions are retained.

| Loaded request positions | B14.5 TSF excess | Minimum change in skew, magnitude | Minimum symmetric cap, whole ns | Minimum one-sided cap, whole ns |
|---|---:|---:|---:|---:|
| 3,182 → 3,183 | 14.2614195696 µs | 14.262846 µs | 7,132 | 14,263 |
| 3,259 → 3,260 | 11.2655148101 µs | 11.266641 µs | 5,634 | 11,267 |

The change column is rounded to nearest 0.000001 µs. The minimum integer budgets round up. A single fixed translation cannot repair those two inequalities. This is a conditional alternative to changing the rate or jump assumptions. It does not attribute the discrepancies to skew.

The stronger no-jump construction uses a different set of premises. It solves for a complete pair of trajectories within each continuous segment. At ±100 ppm, the minimum uniform absolute skew in the most demanding idle segment was 6.973835 µs. Under load it was 20.632742 µs. In the other 14 segments zero sufficed. At ±200 ppm zero sufficed everywhere. Removing the jump allowance and fixing bin centers explains why these numbers differ from the pairwise lower bounds. None is an estimate of true skew.

## Exact SoC timing still leaves an unknown TSF origin

In an additional control we held **every SoC sampling instant identical** between two worlds. We placed the TSF read early in one and late in the other while preserving its increments. This keeps the absolute SoC placement, clock rates, observed tags and diagnostic times fixed. The table uses the smallest constructed separation across segments in each hour, so it applies throughout the accepted portions of each hour without linking across gaps.

| Hypothetical lower edge | Hour | TSF placement separation | Worst-case error floor for one placement estimate |
|---|---|---:|---:|
| Submission | Idle | 195.800 µs | 97.900 µs |
| Submission | Loaded | 188.200 µs | 94.100 µs |
| Command diagnostic | Idle | 169.564784 µs | 84.782392 µs |
| Command diagnostic | Loaded | 164.400 µs | 82.200 µs |

A single choice cannot be closer than half the separation to both possible times. These are capture-placement lower bounds under unverified model assumptions. They concern the event time of an individual TSF tag. They are neither a measured error distribution nor a universal limit on a multi-observation station estimator. The construction also admits either order of the reads. The [B14.5 hypothetical ±25 µs placement](FINDINGS-B14.5.md) requires additional evidence even if an exact SoC-to-host mapping becomes available.

## Decision and verification

Keep both acquisition holds, the current 200 ppm allowance, the sampling controller and all clock policies unchanged. A future supported source should identify the timer, clock generation and exact triggering event, establish ownership and freshness, and supply either a documented shared latch or a calibrated signed skew interval. Preserve the original report extent and class. A known autonomous event can be useful without a request token. It must keep its own event identity and bracket. See the [evidence acceptance checklist](IDENTITY-B14.6A.md).

A separate difference-graph calculation verified 64 minimum-skew cases and 32 maximal common translations. It rechecked the two conflicts, translated histories and the supplementary unassigned-group comparison against the original data. Independent enumeration checked 220 small integer chains. Both earlier B14.5 reports reproduced byte for byte. Reversed station input order preserved this report. Modified and duplicated sessions and an existing output were refused. Local ARM64 checks passed 938 timing tests and 58 frozen regressions. No new hardware observation, AP timing or independent UTC comparison was performed.
