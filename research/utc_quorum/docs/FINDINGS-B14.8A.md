# B14.8A • What instant does the Qualcomm timestamp pair represent?

19 December 2026 · [Frozen plan](EXPERIMENT-B14.8A.md) · [Sources and replay](CLOCKS-B14.8A.md) · [Supplementary test](CAUSAL-CONTROL-B14.8A.md) · [Verification protocol](VERIFICATION-B14.8A.md)

**Keep the hardware gate closed, exit 3.** The visible SoC value advances on a microsecond scale. The available words cannot distinguish a shared edge, separate reads, a calculated timestamp or an earlier pair. No independent offset or signed physical skew was recovered.

The strongest new result concerns seven unassigned reports. Even if we discard their SoC values from the timing calculation, their TSF readings exceed a conditional upper limit by **3.906–38.269 ms**. An old SoC word alone cannot account for those readings if the previous scheduled TSF was fresh, the extra TSF was attained by its log time, and both used the same continuous clock within the stated limits. The data leave each of those premises open.

## A1 and A2 • A concrete alternative to a shared edge

The [20 reviewed definitions](CLOCKS-B14.8A.md#a1--what-is-present-in-this-package) distinguish current and calculated values, two TSF banks, per-bank offsets, update contexts and an automatic report. The installed and archived catalog files agree. We have no observed transaction joining those definitions to the action-4 result.

A [public Qualcomm Kiwi implementation](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qca-wifi-host-cmn/hal/wifi3.0/kiwi/hal_kiwi.c#L1888-L1918) obtains a separate host time, converts firmware ticks and adds both a global and a selected TSF offset. Its ordinary arithmetic uses [192 cycles per 10 µs](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qca-wifi-host-cmn/hal/wifi3.0/kiwi/hal_kiwi.c#L133). A [different handler](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qcacld-3.0/core/wma/src/wma_features.c#L337-L393) copies the firmware's QTimer words into SoC fields and handles selectors separately. Even the [unit conversion](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qcacld-3.0/core/hdd/src/wlan_hdd_tsf.c#L490-L510) varies by build. These are concrete alternatives to test. The applicable Windows path, timer selection, offset age and shared-edge semantics remain unresolved.

## A3 • Coverage of existing files

All 96 ETL paths were inventoried. The 43 repeated files matched their counterparts by hash, length and byte comparison. Windows processed 53 distinct files totaling 5,340,110,848 bytes. No new trace was recorded.

| Distinct files | Delivered events | Strict numeric records | Report / SoC rows each | Matching timing sidecars |
|---|---:|---:|---:|---:|
| 28 primary TSF | 712,624 | 844 | 213 | 27 of 27 available |
| 8 additional TSF | 21,348,119 | 20,420 | 5,112 | 8 of 8 |
| 17 other ETLs | 505,487 | 8 | 2 | Outside timing comparison |
| **53 total** | **22,566,230** | **21,272** | **5,327** | **35 of 35 available** |

- The first two rows include 28 additional identical TSF copies in the inventory only. One primary TSF file had no sidecar. One additional TSF file reported **425 events lost** despite matching its sidecar. All header buffer-loss counts and processing and close statuses were zero. No TSF sidecar digest matched any of the five historical sessions below.
- The four numeric families comprised 5,291 commands, 5,327 TSF reports, 5,327 SoC records and 5,327 delay records. Two sets were in a reset trace. Do not assign commands by counts. All 5,327 global fields read zero. All 21,272 selected payloads ended at one NUL, without trailing bytes or extended items.
- Across 13 providers and 25 provider/ID/version combinations, only the two expected SoC and delay controls matched the 32 searched labels. No selected expanded clock diagnostic was identified. **22,544,958** events were outside the four numeric families. This search cannot exclude binary encodings, other labels, disabled diagnostics or records lost upstream. Header counts and duplicate logs cannot establish firmware completeness.

## A4 • What do the numerical fields permit?

We revalidated the five original [B14.6A archives](FINDINGS-B14.6A.md) independently of the ETLs. Preserve 7,906 requests, 7,920 groups, 7,902 accepted pairs, four late groups and 14 extras. Only accepted pairs enter the unit and affine tests. No comparison crosses an original segment boundary.

| Session by attempts | Accepted | Adjacent comparisons | Segments | Fixed offset fits | Affine fits |
|---|---:|---:|---:|---:|---:|
| Short 146 | 146 | 139 | 7 | 0 | 1 |
| Short 289 | 289 | 287 | 2 | 0 | 0 |
| Short 297 | 297 | 296 | 1 | 0 | 0 |
| Idle 3,589 | 3,588 | 3,586 | 2 | 0 | 0 |
| Loaded 3,585 | 3,582 | 3,578 | 4 | 0 | 0 |
| **Total** | **7,902** | **7,886** | **16** | **0** | **1** |

**Exposed unit.** Every adjacent increment was compatible with 1 µs per SoC unit. Zero were compatible with a raw 19.2 MHz tick per unit. This test assumes each reading falls within its submission-to-report bracket, a continuous clock, ±200 ppm on duration per unit and one difference bin. It cannot validate those premises or identify the oscillator.

**Hidden ticks.** Under truncation at a known origin, 1,671 observed values each allow 20 distinct ticks and 6,231 each allow 19. The counts by residue 0–4 were 1,671, 1,544, 1,532, 1,584 and 1,571. Rounded tags alone cannot select ticks or rounding phase. Generated complete cycles separate truncation from half-up rounding when the original ticks are independently supplied.

**Offset stability.** The one affine-compatible segment contained just 11 observations. The least extra symmetric per-observation TSF allowance for a 1:1 mapping ranged from 51.5 to 6,679.5 µs across segments. Those values describe the inadequacy of a static model. They are not measurements of sampling skew. Variable rates and offset updates remain possible.

**Prior contradictions.** Across 5,992,543 pairs the two loaded differences, 3182–3183 and 3259–3260, still need an extra 14.2614 and 11.2655 µs of TSF difference allowance under simultaneous sampling, ±100 ppm TSF, +37 to +39 ppm SoC, 25 µs jump and bin allowances. At ±200 ppm no such contradiction remained. The modeled simultaneous, displaced and stale histories remain feasible under the respective [earlier assumptions](IDENTITY-CONTROLS-B14.6A.md).

## A5 • Can one offset explain the seven excursions?

For each unassigned group take the closest scheduled neighbors on either side. The table shows a necessary range for an amount to subtract from the middle TSF to make **both** edge differences compatible. Intervals are rounded outward to 0.001 ms. The final column is a separate, one-sided calculation and uses no SoC increment.

| Session | After request | Permitted TSF subtraction, ms | TSF over host limit, ms |
|---|---:|---:|---:|
| Idle | 41 | 6.070 to 6.227 | 5.801 |
| Idle | 1,841 | 36.784 to 36.996 | 36.437 |
| Idle | 2,147 | 6.062 to 6.214 | 5.673 |
| Loaded | 7 | 32.278 to 32.481 | 31.993 |
| Loaded | 219 | 4.260 to 4.477 | 3.906 |
| Loaded | 2,014 | 38.603 to 38.821 | 38.269 |
| Loaded | 2,320 | 6.341 to 6.517 | 5.976 |

Each of these seven admits an individual adjustment on this two-edge screen. Their common intersection is empty. The seven other extras admit zero. The surrounding scheduled reports were compatible in all 14 comparisons. An individual adjustment is a mathematical possibility, with no evidence of an actual write, bank change or physical read order.

**Exploratory follow-up.** The [one-sided test](CAUSAL-CONTROL-B14.8A.md) was added after inspecting these discrepancies. Starting at the preceding scheduled submission, allow the TSF to advance until the extra's own report log plus one tick at +200 ppm, plus 26 µs for jump and bin allowances. All 14 preceding anchors were accepted. The same seven fail. Zero of 7,886 adjacent accepted scheduled comparisons fail. This is the original screened population and still requires internally consistent diagnostic groups.

Pairing successive extras within each hour in chronological order gives seven pairs spaced 487.0607–523.7668 ms apart by log time. Every first member failed the one-sided test and every second member passed. Four pairs had one scheduled assignment between them. These observations are post hoc. They motivate checking independent event class, source generation, offset publication and trigger identity. They do not identify a periodic producer.

**Mechanism controls.** Five generated histories produce the same two words. Their physical histories use simultaneous reads, TSF 8 µs earlier or later, a previous pair, or a projection without a second read. Independent event brackets distinguish the two read orders and reject the stale example on freshness. Independent clock closure can test a predicted value. Neither the low-word difference nor a calculated value supplies independent evidence of a hardware edge.

## A6 • Next decision

Obtain a build-specific contract or independently timed event evidence with full selector and generation history. [The protocol](VERIFICATION-B14.8A.md) separates identity, effective agreement, measured skew and atomic design. The preferred **±5 µs** pairing target would leave at most 20 µs of an illustrative ±25 µs total placement allowance. No target was qualified. Both acquisition holds remain in force. Windows clock behavior, [notification latency](FINDINGS-B14.8B.md), AP time and UTC accuracy are separate questions.
