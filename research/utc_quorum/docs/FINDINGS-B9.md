# B9 • Consumer latency and the remaining Wi-Fi timing limits

17 December 2026 · [Frozen plan](EXPERIMENT-B9.md) · [Reproduction](LOCAL-CLOCK.md#experiment-b9) · [Research history](FINDINGS.md)

**Advance compact selection to a controlled integration test.** Median time to a usable timestamp was 11.00–11.70 µs for compact selection, 22.90–25.95 µs for full native return and 26.85–28.70 µs for Python. Compact met all three performance gates against both other paths in all four conditions.

The QPC pilot still supplies no post-acquisition bound. The 60 s grid cannot form the required source estimates. The 200 s acquisition windows have a median conditional radius of 49.121 ms, well above the proposed 400 µs allocation.

## B9.1 • Time to a usable result

One Windows ARM64 host reported a 10 MHz QPC. Six 120 s periods comprised three ordinary desktop periods and three periods with one hashing worker. The run recorded 72 actual warm-up transactions, 576 of 576 assigned targets, 2,886 v1 model points and 24,583 guard and periodic adjustment queries. All 576 eligible targets yielded 192 complete matched triplets across four conditions. There were no exclusions.

The timestamp consumer maps an event marked by the dispatch QPC to local Windows time. Python takes all seven reads and selects in Python. Full native uses the B8 C reader, converts the complete return in Python and selects there. Compact uses the same C reader and selects in C. Both native paths keep all words in caller-owned scratch space. Python recovers exact raw values on this 10 MHz grid. All three return the same fields to the same consumer.

The timer starts immediately before dispatch. It includes capture, return, conversion, selection and common event arithmetic. The audit stop follows validation against all retained words. Buffer allocation, JSON writing, the eighth archival read and the later adjustment-model update fall outside the ready time. The age at ready is elapsed QPC since the selected upper endpoint. This experiment measures application latency and local placement. It cannot bound absolute Windows clock error.

Values are median / p95 microseconds. The preliminary count is the number of immediately preceding discarded wall reads. Each matched block contains all three paths for the same condition. Slow calls stay in the sample.

| Workload · preliminary | Matched | Python | Full native | Compact | Wins vs Python / full | Meets all gates |
| --- | --- | --- | --- | --- | --- | --- |
| Desktop · 0 | 48/48 | 27.90 / 52.70 | 24.95 / 74.20 | 11.70 / 26.30 | 47 / 45 | Yes |
| Desktop · 1 | 48/48 | 27.35 / 51.10 | 25.95 / 49.80 | 11.00 / 21.60 | 47 / 46 | Yes |
| Loaded · 0 | 48/48 | 26.85 / 52.00 | 22.90 / 44.60 | 11.00 / 15.80 | 48 / 48 | Yes |
| Loaded · 1 | 48/48 | 28.70 / 33.60 | 24.10 / 32.80 | 11.30 / 13.10 | 48 / 48 | Yes |

Compact won 190 of 192 comparisons with Python and 187 of 192 with full native return. Its median ready latency was 52–58% lower than full native return within each condition. The largest of the 192 observed compact ready times was 32.9 µs. These results support an integration test. The deferred audit still takes additional time, and elapsed latency cannot be counted as an error bound against UTC.

Each compact comparison required at least 43 of 48 complete triplets, at least 20% lower median latency, no worse nearest-rank p95 and strict wins in at least two thirds of matched blocks against each other path. The rule must hold separately in all four conditions. These are descriptive engineering thresholds on one host.

### Latency breakdown

Medians in microseconds except for the last column. Times are cumulative from dispatch. Medians of different stages cannot be subtracted to recover the median incremental cost.

| Workload · preliminary | Path | Dispatch | Ready | Audit complete | Age at ready | First / chosen width (ns) |
| --- | --- | --- | --- | --- | --- | --- |
| Desktop · 0 | Python | 21.70 | 27.90 | 46.90 | 13.15 | 2800 / 900 |
| Desktop · 0 | Full native | 17.75 | 24.95 | 38.00 | 19.80 | 550 / 0 |
| Desktop · 0 | Compact | 8.70 | 11.70 | 28.10 | 5.50 | 600 / 0 |
| Desktop · 1 | Python | 21.55 | 27.35 | 46.70 | 13.15 | 1100 / 900 |
| Desktop · 1 | Full native | 19.75 | 25.95 | 38.55 | 20.90 | 100 / 0 |
| Desktop · 1 | Compact | 8.00 | 11.00 | 26.75 | 5.35 | 100 / 0 |
| Loaded · 0 | Python | 20.80 | 26.85 | 45.70 | 13.45 | 2750 / 900 |
| Loaded · 0 | Full native | 16.85 | 22.90 | 34.30 | 17.90 | 500 / 0 |
| Loaded · 0 | Compact | 8.35 | 11.00 | 26.35 | 5.30 | 600 / 0 |
| Loaded · 1 | Python | 22.90 | 28.70 | 48.00 | 13.85 | 1100 / 900 |
| Loaded · 1 | Full native | 18.00 | 24.10 | 36.25 | 18.95 | 100 / 0 |
| Loaded · 1 | Compact | 8.25 | 11.30 | 27.05 | 5.40 | 0 / 0 |

The independent 4 Hz power observer returned 3,006 samples. Windows reported AC in 3,006, with 0 line-status changes, 0 tracked state changes, 0 API disagreements and 0 gaps. These observations cannot establish cable movement or Smart Charging. A valid rate guard required successful enabled positive frequencies and age under one second at the post-read return. Of 576 target guards, 0 reached that age and 0 exceeded B5's separate 5 ms call-width cutoff.

## B9.2 • Tick resolution, startup and batching

In the compact path 181 of 192 selected brackets had equal endpoints. In 168 of 192 calls, tied minima included different wall values. Across all three paths 0 adjacent wall readings went backward. The pair counts use only adjacent reads inside a single seven-read target. A shared boundary means one read ended on the tick where its successor began.

| Path | Preliminary | Tied / targets | Zero winners | Equal QPC / reads | Equal walls / adjacent | Shared QPC | Wall advanced at shared QPC | Identical brackets with changed wall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Python | none | 51/96 | 0 | 0/672 | 0/576 | 0 | 0 | 0 |
| Python | one | 55/96 | 0 | 0/672 | 0/576 | 0 | 0 | 0 |
| Full native | none | 85/96 | 88 | 246/672 | 139/576 | 384 | 245 | 0 |
| Full native | one | 87/96 | 91 | 279/672 | 136/576 | 374 | 238 | 0 |
| Compact | none | 83/96 | 90 | 242/672 | 151/576 | 434 | 283 | 0 |
| Compact | one | 88/96 | 91 | 285/672 | 158/576 | 424 | 266 | 0 |

At selected endpoints a and b with precise wall w, the event at dispatch e is assigned w + e − (a+b)/2. The declared short-interval, unit-rate model allows (b−a)/2 + 200 ns on each side. The extra 200 ns allows one counter difference tick and one FILETIME unit. A zero-width read therefore retains a 200 ns modeled radius. This is a sensitivity allowance without calibration for clock steps, clock rate, Windows API bias or network asymmetry. See Microsoft's [counter resolution guidance](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps#low-level-hardware-clock-characteristics) and [FILETIME representation](https://learn.microsoft.com/en-us/windows/win32/api/minwinbase/ns-minwinbase-filetime).

### Warm-up and preliminary operations

The first column of times is the first invocation of that path in the process. The final two columns compare the median first and repeated warm-up in each period. These are six pairs per combination. They do not establish a cold machine baseline.

| Path | First process use (µs) | Preliminary at first use | 0 first / repeat (µs) | 1 first / repeat (µs) |
| --- | --- | --- | --- | --- |
| Python | 38.40 | one | 19.10 / 13.75 | 17.40 / 15.00 |
| Full native | 11.70 | none | 10.40 / 7.30 | 8.65 / 7.25 |
| Compact | 8.20 | one | 6.10 / 3.30 | 4.00 / 3.40 |

Within blocks with all six conditions, the following medians of paired differences compare one discarded call with none. A negative value indicates a smaller measurement after the extra call.

| Workload | Path | Complete pairs | First width Δ (ns) | Chosen width Δ (ns) | Ready Δ (µs) |
| --- | --- | --- | --- | --- | --- |
| Desktop | Python | 48 | -1700 | 0 | +1.85 |
| Desktop | Full native | 48 | -500 | 0 | +1.05 |
| Desktop | Compact | 48 | -500 | 0 | -0.65 |
| Loaded | Python | 48 | -1700 | 0 | +1.60 |
| Loaded | Full native | 48 | -450 | 0 | +0.35 |
| Loaded | Compact | 48 | -550 | 0 | -0.10 |

The preliminary call narrowed the first bracket in every cell. The median paired change in the chosen width was zero throughout. Compact ready time improved by 0.65 µs on desktop and 0.10 µs under load in the matched medians, while the other paths took longer. This does not justify a universal preliminary call.

### Batch throughput

Each row combines six calls of 32 selections. Mean elapsed time per item divides total elapsed time by the number of items. The first and last ages run from each selected upper QPC to return of the whole batch, before any individual Python consumer. A low amortized cost can coexist with long waits for early items.

| Workload · preliminary | Loops × items | Batch median / p95 (µs) | Mean µs per item | First age (µs) | Last age (µs) |
| --- | --- | --- | --- | --- | --- |
| Desktop · 0 | 6 × 32 | 25.20 / 29.90 | 0.761 | 17.90 | 1.45 |
| Desktop · 1 | 6 × 32 | 24.15 / 53.90 | 0.906 | 20.15 | 1.15 |
| Loaded · 0 | 6 × 32 | 23.20 / 101.80 | 1.103 | 18.15 | 1.25 |
| Loaded · 1 | 6 × 32 | 23.40 / 43.70 | 0.854 | 21.75 | 1.20 |

The loop averaged 0.761–1.103 µs per selection. The first selected reading in a batch was already 17.90–21.75 µs old at return in the four medians. A throughput result cannot substitute for ready latency.

## B9.3 • Offline station and network replays

### Station timing at a known QPC

The pinned station reader rechecked five different start records and raw timing streams. It evaluated a point every 15 seconds from each session start, required strict bracketing and continuous sequence numbers, and limited both bracket gap and delivery to three seconds. The table counts only settled points in the width and lag distributions. Each row is one recording, identified here by its number of accepted samples.

| TSF samples | Seconds | Settled / grid | Within 300 µs | Median / p95 half-span (µs) | Median / p95 lag (ms) |
| --- | --- | --- | --- | --- | --- |
| 3582 | 3604 | 240/240 | 230 | 161.2905 / 277.552 | 1,014.115 / 1,030.916 |
| 3588 | 3602 | 240/240 | 223 | 163.5690 / 314.400 | 63.201 / 81.287 |
| 297 | 301 | 19/20 | 19 | 168.6590 / 266.684 | 956.914 / 972.376 |
| 289 | 301 | 19/20 | 19 | 170.2350 / 225.356 | 71.573 / 86.477 |
| 146 | 301 | 18/20 | 9 | 237.4535 / 408.999 | 179.848 / 1,193.557 |

The two long recordings had similar median widths and very different delivery times. Among their settled points, 10 of 240 and 17 of 240 exceeded the proposed 300 µs allocation. The three short recordings had one unbracketed grid point apiece. The 146-sample recording also had a stale bracket. The historical count of 297 accepted samples and the 19 settled grid points in that session answer different questions.

Lag measures how long a later bracket took to become available. It is distinct from the width of the interval for an earlier event. Grid phase and sampling cadence can affect that lag. The half-span here describes station time at a known QPC. Inverting a station timestamp to locate an event on QPC still requires event association and a justified inverse mapping. No AP or UTC calibration follows from these results.

**Exploratory check after seeing the two lags.** Moving the grid forward by 500 ms on the same recordings changed the 3,582-sample median lag from 1,014.115 to 519.819 ms and the 3,588-sample lag from 63.201 to 563.089 ms. The order reversed. The corresponding shifted median half-spans were 239.065 and 234.312 µs. The second recording settled 239 of 240 shifted points, with one unbracketed. The large lag difference on the original grid is sensitive to sampling phase. It cannot establish that one recording had intrinsically faster delivery. This check does not enter any B9 decision.

### Where the network budget goes

The QPC pilot had 40 usable replies. Both grids placed 36 inside complete windows and four in the tail. Nine of ten 60 s windows had four replies, one per host. One window was empty. Each source needs three usable exchanges in the same window. Zero windows formed and the radius is unavailable. No failed vote was assigned a zero radius.

At 200 s the three windows each had 12 replies and four operators. The conditional radii were 59.215829, 46.574944 and 49.120773 ms. All three were acquisition windows. None supplied a post-acquisition result or met the proposed 400 µs radius. For a point outside a split majority region the calculation still uses the farther outer endpoint.

| Source interval component | Median full width (ms) | Maximum (ms) |
| --- | --- | --- |
| Round trip minus server processing | 95.447513 | 166.184776 |
| Root distance and quantization, both ends | 0.055407 | 0.978564 |
| 100 ppm growth from the two observations | 14.019706 | 19.996066 |
| Complete source interval | 107.462204 | 182.120721 |

These 12 observations are the individual sources selected for the conservative bound. The smallest selected network delay after subtracting server processing was 35.949516 ms. Even that single full-width term exceeded the 0.800 ms diameter implied by the proposed allocation. The majority region can be narrower than individual source intervals. Its measured radii are reported separately above. Component medians need not add to the median total.

The legacy hour used the system clock. All 59 complete windows formed. Its median diagnostic radius was 7.235372 ms after rounding the stored float outward to whole ns. It cannot supply a missing QPC-network radius. The station recordings, network pilot, system hour and new Windows measurements describe different events. A joint bound remains unavailable.

## Verification and decision

The pre-implementation Astra 6.3 high review identified that B8 stopped before selection. Rechecking the original bursts confirmed that changing a first-minimum tie to the last minimum changed both the wall reading and QPC midpoint in 252 of 288 native targets. B9 keeps the first minimum and all seven reads, including those after zero.

A second review led to independent checks of eligibility and secondary metrics, a projection that uses only the fields returned by the compact selector plus normal v1 metadata, explicit guard sensitivity counts and rejection of repeated station timing streams regardless of optional metadata. The frozen acquisition protocol and timings stayed unchanged.

The independent arithmetic pass agreed on 648 single calls including warm-ups, 768 native loop items and 2,886 selected model coordinates. It checked eligibility, first minima, exact event intervals, startup, quantization, batch ages and the paired decision. It shares input admission and the existing model. The full report reproduced byte for byte. The prior B8 controlled report, separate passive report and verification output also reproduced without changes.

No station collection, vendor command, AP read, public time request, induced power transition or system setting change occurred. Both original station holds remain. Windows adjustment telemetry, TSF and the independent network vote remain separate. No result qualifies sub-millisecond UTC.

For B10, first test candidate network schedules on paper and with offline replay. Require three usable replies per independent host per complete window under the applicable pacing rules, count post-acquisition windows, and predeclare the maximum tolerable delay and endpoint growth. A denser schedule can fix missing votes while leaving the uncertainty too large. For the station path, vary event phase across the sample period and test an explicit inverse mapping with delivery deadlines. Keep the experimental Windows consumer separate from the default observer. A future accuracy test still needs a common event and an independent reference outside the Wi-Fi hop.
