# B14.10A • Can one alternate TSF rate explain the scan pairs?

19 December 2026 · [Frozen plan](EXPERIMENT-B14.10A.md) · [Mathematics and replay](TRANSITIONS-B14.10A.md) · [Selector evidence](DISCRIMINATION-B14.10A.md) · [B14.9A](FINDINGS-B14.9A.md)

**No single constant alternate rate fits the three eligible intervals under this model.** The conservative ranges are disjoint even with independent phase origins and a 25 µs step allowed on each alternate interval. That excludes a rigid rate explanation under the stated assumptions. A varying clock, changing source assignment, offset updates, a scan-specific projection or incorrect sampling premises can still fit.

**A causal warning was possible at diagnostic receipt.** A 20 ms command screen flagged all 14 original extra groups, including one that would reuse an earlier command. Every complete station group arrived more than 2 ms after its report log. A fast calculation on this path cannot meet that log-relative deadline. Keep the same admission policy, both acquisition holds and the original group dispositions. No new capture was made.

## A1 • Three average rates and no within-segment holdout

The five recordings retain 7,906 attempts, 7,902 accepted groups, four late assignments and fourteen extras. Preserve all 16 continuity segments. Four segments contain alternate candidates, with one, two, two and two first members respectively. Retrospective first-only labeling is conditional on the B14.9A two-source model. A proposed first member is not an independently identified timer.

Withhold each alternate TSF increment while bounding its elapsed time against all ordinary and SoC observations in that segment. Use the +37 to +39 ppm duration convention, ±200 ppm ordinary TSF, up to 25 µs step per ordinary edge and direct SoC constraints between every pair. The table gives outer signed average-rate intervals, in ppm, rounded outward. J is the separate alternate step allowance. There is no cross-gap slope.

| Segment | Proposed alternate readings | J = 0 µs | J = 25 µs | Reduction in elapsed-time width vs SoC endpoints alone |
|---|---:|---:|---:|---:|
| Idle 1 | 1 | No slope | No slope | — |
| Idle 2 | 2 | −144.539 to −143.039 | −144.621 to −142.958 | 25.6% |
| Loaded 1 | 2 | −176.247 to −174.227 | −176.365 to −174.109 | 0% |
| Loaded 3 | 2 | −148.835 to −147.635 | −148.917 to −147.554 | 40.6% |

All three permit interval-average rates within ±200 ppm and exclude ±100 ppm. With J = 25 µs the largest lower endpoint exceeds the smallest upper endpoint by 29.489 ppm. To reach even one shared point in the relaxed rate ranges would require raising the uniform TSF difference allowance by **at least 3,693.673 µs** beyond J and the difference bin. At J = 0 the corresponding lower bound is 3,718.673 µs. These are required model allowances, not observed clock steps. Each doublet has only one slope. No segment has a third proposed alternate reading to establish whether a line predicts a new event.

## A2 • A concrete selector mechanism with missing Windows evidence

The [public hardware abstraction helper](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qca-wifi-host-cmn/hal/wifi3.0/hal_internal.h#L617-L665) distinguishes four MAC and TSF-bank combinations. A [host path](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qcacld-3.0/core/hdd/src/wlan_hdd_tsf.c#L556-L580) uses valid source selectors, and a [Kiwi path](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qca-wifi-host-cmn/hal/wifi3.0/kiwi/hal_kiwi.c#L1888-L1918) combines selected and global offsets. A change of bank can therefore change calculated time in that implementation. It need not change the oscillator.

The [studied Windows diagnostic handler](../../../docs/tsf/tsf-association-and-quarantine-disposition.md) omits potential identifiers and timer selection information. We cannot map a proposed source to a particular MAC or TSF bank. Neither timing proximity nor a virtual interface identity supplies the missing selectors, their validity or the offset generation.

## A3 • The proposed phase changes inside each doublet

Reinstate the alternate edge at ±200 ppm and J = 25 µs. At each first member bound the ordinary TSF from its neighbors under **one total 25 µs step budget** for the ordinary interval. Subtract that bound from the alternate value. The following ranges are signed excesses in ms, rounded outward. The necessary reductions are rounded down.

| Segment | Earlier alternate excess | Later alternate excess | Minimum reduction |
|---|---:|---:|---:|
| Idle 1 | 6.075 to 6.227 | — | — |
| Idle 2 | 36.784 to 36.996 | 6.062 to 6.214 | 30.570 |
| Loaded 1 | 32.279 to 32.481 | 4.280 to 4.477 | 27.803 |
| Loaded 3 | 38.603 to 38.821 | 6.341 to 6.517 | 32.086 |

A fixed additive offset shared with the ordinary clock fails within each doublet, even allowing a different offset for every segment. This comparison does not establish a physical change of bank. The [previous temporary offset witnesses](FINDINGS-B14.9A.md) and switching interpretation remain alternatives. An offset used for reconstruction cannot independently prove the reconstruction.

Four-event generated controls demonstrate a switch, temporary global offset change, mode-specific transformation and persistent update. Two-snapshot controls also check generation changes, simultaneous selector and global-offset changes, and cancellation. The same reported sum can hide changes in opposite directions. Ambiguous effective times, overlapping validity records, unsupported sources, late evidence and circular mappings remain unresolved.

## A4 • What was available before seeing any later record?

The native and Python readers consume the same already-received records in order. No future callback, later partner, retrospective assignment or ETL scan-start marker is passed to either screen. At final companion receipt the primary rule checks for exactly one previously unused, same-interface action-4 command within the preceding 20 ms of log time. The counter warning independently checks elapsed counter movement against the preceding complete command-near reference. No reference means unresolved.

| Original group type | Groups | No recent command | Unique unused | Reused | Excess TSF | Counter unresolved |
|---|---:|---:|---:|---:|---:|---:|
| Accepted | 7,902 | 0 | 7,902 | 0 | 0 | 12 |
| Late | 4 | 0 | 4 | 0 | 0 | 0 |
| First extra | 7 | 7 | 0 | 0 | 7 | 0 |
| Second extra | 7 | 6 | 0 | 1 | 0 | 0 |

No multiple-command case occurred in this cohort. The four late assignments still looked command-near. The 2 ms alternative flagged those four too. At 100 ms two second members would reuse a command. The timing screen is a retrospective diagnostic against grades from the same records. A unique candidate cannot prove ownership. A synthetic reply and an autonomous collision can expose exactly the same prefix.

In the seven separate comparison files with zero reported loss, the **unfiltered** transport windows yielded eleven pairs. All 22 lacked a nearby command. All 4,170 other groups had one unused candidate. The counter warning detected all eleven first members, with one second member and 2,344 other groups unresolved. Ten of the eleven pairs had complete joint monitoring coverage. The remaining transport pair had a short observer tail.

The three prior controlled scans contained six groups and no private command to establish a reference. Their original failures stand. In the eighth comparison file the unfiltered template matched only one pair, versus three in the earlier 20 ms filtered view. Report its 920 groups separately because of the failed observer close and 425 reported losses. Do not add these cases to the loss-free results.

**Receipt limits.** Even with zero assumed validation cost, zero of 7,920 complete original groups reached the historical reader by log+100 µs or log+2 ms. The fastest was 8.6113 ms. Of the 7,902 accepted groups, 7,848 were complete by the controller's recorded processing mark, leaving 54 later. The counts at extra costs of 10 and 100 µs were 7,848 and 7,845. Neither the log nor the processing mark is a physical sample or application-consumption timestamp. Different buffering could change availability.

**CPU cost.** The separate [active-loop supplement](COMPUTE-B14.10A.md) compared preconstructed generated records on Windows ARM64. Twelve alternating paired rounds each used 64 streams of 240 groups per implementation. C++17 averaged 35.8–43.1 ns per group across the batches, with a median of 35.9 ns. Python averaged 6.308–6.851 µs, with a median of 6.628 µs. The median paired ratio was 176.4. Both paths verified every decision field before timing and checked each batch checksum. The measured loop excludes parsing, transport, wake-up and publication. This is throughput for these implementations, without a Rust measurement or a single-event latency guarantee.

Across all 13,038 recorded groups and three command windows, C++ and Python agreed on 39,114 decisions. All remain ineligible for publication. The historical modes return 3.

## A5 • Next decision

Prioritize a supported, event-linked record at the producer with independently observed selectors and effective-dated mappings, including inactive banks. Obtain the preceding ordinary, first, second and following ordinary observations. A third verified first member within one generation is needed for a held-out linearity test. An independent physical event or applicable hardware contract remains necessary to bound actual skew. [The evidence design](DISCRIMINATION-B14.10A.md) states what each observation would establish. No timer, hardware, AP or UTC qualification follows from this study.
