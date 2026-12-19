# B14.9A • Are the extra TSF reports associated with scans?

19 December 2026 · [Frozen plan](EXPERIMENT-B14.9A.md) · [Methods and replay](SOURCES-B14.9A.md) · [Minimum evidence](OBSERVABLES-B14.9A.md) · [B14.8A](FINDINGS-B14.8A.md)

**The two-report pattern is strongly associated with scan activity on the studied build.** Eleven scan-start transport marks in seven other recordings with zero reported loss each had the predicted pair. The original station archives show the same timing relative to later scan-list refresh callbacks. They lack the original transport stream needed to identify individual scan starts. Keep all fourteen original extras unassigned and both acquisition holds in force.

The new clock result is equally important. Under the stated model one stable TSF source cannot fit both members of any of the seven original pairs at the assumed SoC epochs. A two-source interpretation works, and a temporary offset update and reversal reproduces exactly the same words and times. The data do not decide which mechanism ran.

## A1 • Test on separate recordings

The [three October scan trials](../../../docs/acquisition/scan-tsf-results-2026-10-03.md) and the five original sessions were already known. During review we also noticed seven later scan-list refresh notifications in the five sessions. We then froze the transport test **before extracting scan associations from the other eight files**. These were existing recordings on the same platform, previously audited for other purposes. Keep the three populations separate.

| Saved ETLs | Scan starts | Complete report pairs | First after start | Second after start | Observed refresh matches |
|---|---:|---:|---:|---:|---:|
| Three prior scan trials | 3 | 3 | 28.2401–29.7878 ms | 493.4054–527.1961 ms | 1, two censored |
| Seven comparison files with zero reported loss | 11 | 11 | 28.6719–37.6719 ms | 513.4801–556.6420 ms | 10, one censored |
| Separate failed observer file | 3 | 3 descriptive | Excluded | Excluded | 3 descriptive |

The start is a transport log, independent of the matching rule's TSF values and later callbacks. In the seven comparison files the worker counted 19,222,166 delivered events, 4,170 TSF commands and 4,192 reports. All 22 candidates outside a 20 ms command window fell in eleven unique pairs. None overlapped a recorded request interval. Two files had no starts and no candidates. All eleven starts also matched using every report without command filtering. The 2 ms screen produced 26 candidates and the 100 ms screen 22. Both retained the same eleven matches.

- **Time controls.** Shifting starts by −2, −1, +1 and +2 seconds produced zero matches in 42 complete windows. Two more were censored. In every intact match a scan callback-family log followed the first report by 3.4223–4.0531 ms. This is timing association, without a proven transaction token.
- **Tail coverage.** In one short file the final WlanLogger span extends 739.2877 ms after the last start, covering the 650 ms transport window. The last successful controller check is only 588.9477 ms after the start. Ten pairs have full joint coverage. The remaining pair has a recorded second report but incomplete observer coverage. No late notification is inferred.
- **Loss and failures.** The eighth file reported 425 lost events and observer close status 7007. Retain all six candidates there separately. The historical scan trials issued zero private requests and all failed their original four-second completion rule. A and B ended before the later callback window. C retained a later completion. No failed recording has been promoted.

All seven original pairs have within-pair separations of 487.0607–523.7668 ms. The five other successive gaps inside the hours range from 211.442 to 1,805.737 seconds. This excludes a continuous, no-drop producer running every 450–550 ms over the observed extra stream. Intermittent, filtered or scan-triggered reports remain possible. A public periodic-report definition does not establish a configured Windows cadence.

## A2 • What the clock words permit

Keep the previously screened 7,902 observations, four late reports and 14 extras separate. All extras are inside four of the 16 eligible segments. The three short runs supply controls. The calculation joins the 14 extra groups to the chronological model only. They never acquire a scheduled request bracket or admission status.

For each segment require one hypothetical simultaneous time per TSF/SoC pair, one continuously advancing SoC clock, a fixed ordinary source for the accepted scheduled samples and up to one alternate TSF source. Exhaust all binary assignments of extras. The [exact solver](SOURCES-B14.9A.md#a2--joint-feasibility) checks an outward relaxation and a stricter constructive clock history at bin centers. Each column counts feasible segments out of 16.

| Rate and permitted step per source edge | Scheduled only, outer / center | All reports, single source, outer / center | All reports, up to two sources, outer / center |
|---|---:|---:|---:|
| ±100 ppm, 0 µs | 14 / 14 | 11 / 11 | 12 / 12 |
| ±100 ppm, 25 µs | 15 / 15 | 11 / 11 | 12 / 12 |
| ±200 ppm, 0 µs | 16 / 16 | 12 / 12 | 15 / 14 |
| ±200 ppm, 25 µs | 16 / 16 | 12 / 12 | 16 / 16 |

At **±200 ppm and 25 µs**, every segment containing extras has exactly one feasible labeling under these restrictions. All seven first members use the alternate source and all seven second members use the ordinary source. The other 12 segments have no extra to label. More sources, free clock-generation changes, earlier samples or different rate assumptions can change this result.

Only three consecutive first-to-first comparisons stay within the original segments. A fixed +38 ppm SoC duration conversion gives implied relative rates of −175.237, −147.829 and −143.692 ppm. Each conflicts with ±100 ppm and permits ±200 ppm under the difference test. Two other potential links cross segment boundaries and are excluded. The fourth loaded segment already fails at ±100 ppm with either step allowance without any extras. Idle segment two also fails the scheduled-only zero-step ±100 ppm test.

## A3 • Can an offset change give the same result?

Yes, as an existence demonstration. At ±200 ppm and 25 µs, interpolate the ordinary TSF through the seven alternate instants at the exact same reconstructed host times. The signed differences needed at these points range from about +4.386 to +38.709 ms. Seven temporary changes and seven reversals reproduce every observed TSF and SoC word. The ordinary baseline remains within its declared limits. The constructed changes are additional hypothetical offset updates, outside the 25 µs baseline allowance. They are neither measured updates nor an eligible correction table.

A second inequality dispenses with the previous scheduled anchor and with SoC entirely. If the first reading existed by its own log, the two readings share one ordered continuous TSF, and the rate, jump and bin limits apply, how old must the second reading be by its log?

| Cohort | Pairs | Range of conditional minimum ages |
|---|---:|---:|
| Original station extras | 7 | 4.242–38.604 ms |
| Other recordings with zero reported loss | 11 | 6.281–53.002 ms |
| Prior scan trials without private requests | 3 | 1.831–15.944 ms |

The age test grants 25 µs of total step across each pair. Four original pairs enclose a scheduled event. Allowing a second 25 µs step in those pairs as in A2 would reduce each affected lower bound by about 25.005 µs. All seven stay positive.

All three cohorts also violate the same-clock simultaneous difference screen at ±200 ppm with the +37 to +39 ppm SoC conversion. The age numbers are rounded descriptive lower limits under a hypothesis. A different source or offset invalidates that hypothesis. They cannot be interpreted as measured delivery latency or evidence of a particular cache.

## A4 • Windows context and cache coverage

The five station recordings contain 141 ACM scan completions and seven ACM scan-list refresh notifications. All seven refreshes followed a completion by 0.2180–0.3404 ms. All seven first members preceded a unique refresh by 5.9593352–6.1580371 s. Second members preceded it by 5.4560159–5.6709764 s. The two tests share the same seven callbacks. This association was discovered retrospectively.

The seven other intact files contain 197 completions and ten refreshes. Ten of ten fully observed first members preceded a refresh by 6.0283206–6.1847408 s. Second members preceded it by 5.5450379–5.7025203 s. The eleventh callback window is censored. All ±1 and ±2 s shifted windows and the mirrored earlier windows had zero unique refresh matches. Earlier **completion** windows matched four of seven original first members and six of eleven comparison first members. Completion alone is much less selective.

Three of 7,879 fully observed scheduled controls in the original sessions also preceded a refresh in the first-member window. One of 4,157 fully observed command-near controls did so in the other intact files. Timing proximity cannot identify an individual report. A callback received seconds later cannot validate an earlier publication.

The 30,608 connection and health records of each kind in the five sessions showed no observed association change or loss. The 739 cache reads matched the privately hashed connection identity within each recording. None overlapped an extra. All had advancing peer timestamps. The other seven intact files contributed 45,974 records of each kind and 1,063 matching cache reads. Two extras lacked a following cache read. These are sparse host observations of a cache. They cannot identify the particular frame, TSF bank or instant of an offset update.

## A5 and A6 • Decision

Prioritize a **supported, event-linked source and offset record**. The minimum useful addition is a verifiable report class with a trigger or autonomous event identity, MAC/link and timer-bank identity, generation, coherent counter words and an independently maintained effective-dated offset history. Read the [decision table and future controls](OBSERVABLES-B14.9A.md) before considering any collection.

The investigation gives strong reason to isolate scan-associated reports. A spacing heuristic or later callback is insufficient to admit, reassign or silently correct a sample. No change to the acquisition controller, hardware holds, clock reader, UTC voter, AP mapping or timing budget. No physical timing qualification.
