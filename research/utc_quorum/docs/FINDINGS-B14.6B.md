# B14.6B • Station delivery and the cost of missing observations

18 December 2026 · [Plan](EXPERIMENT-B14.6B.md) · [Commands and definitions](DELIVERY-B14.6B.md) · [Bracket ceiling](DELIVERY-CEILING-B14.6B.md) · [B14.5](FINDINGS-B14.5.md)

**Hold, exit 3.** Advancing the time at which a tag is usable could reduce the observed tail. Even instant delivery falls short of the 99.5% settlement target when the original missing positions remain missing. The two biggest processing delays arose in different parts of the host path. The data do not establish a single underlying cause.

## What we measured

All 7,906 operations from five existing recordings were charged, including four rejected observations. There were 17,228 bracketed trace flush calls. Exact report ticks and record contents matched the live and saved timing streams. Six additional report groups in the idle hour and eight in the loaded hour had no selected schedule match. None replaced a scheduled group. The final companion's reader timestamp D was the last input to the Q join in all 7,906 operations. In 54 operations D came after processing mark P. A processing stamp alone can therefore be premature.

| Session | Requests | Rejected | Recorded skips | Median to A (ms) | p95 to A (ms) | Maximum to A (ms) |
|---|---:|---:|---:|---:|---:|---:|
| Short idle 1 | 146 | 0 | 154 | 121.5502 | 126.6663 | 131.1343 |
| Short idle 2 | 289 | 0 | 11 | 28.0058 | 39.1255 | 40.7162 |
| Short idle 3 | 297 | 0 | 3 | 28.7077 | 40.6622 | 47.5418 |
| Idle hour | 3,589 | 1 | 11 | 29.7395 | 41.2203 | 143.5286 |
| Loaded hour | 3,585 | 3 | 15 | 29.7002 | 41.0370 | 154.8133 |

The two hours remain separate. Their costs are measured from submission. The periods, 25 µs placement and 200 ppm envelope in the experiments below are hypothetical. Neither the start of a controller request nor a reader timestamp is a calibrated hardware capture instant.

## Which stage crossed the 47.4750 ms deadline?

For uninterrupted steady operation at 5 Hz under the B14.5 assumptions, a new observation must be ready within 47.4750 ms. Of 7,174 operations in the two hours, 40 crossed that service budget by mark A. All 40 were accepted by the original offline screen. The four rejected readings are a separate loss of support.

| Controller interval | First crossing, idle | First crossing, load | Excess time, idle (ms) | Excess time, load (ms) |
|---|---:|---:|---:|---:|
| Submission to observed I/O completion | 0 | 1 | 0.0000 | 79.8565 |
| Completion to controller receipt | 5 | 5 | 339.3396 | 327.4797 |
| Receipt to listen start | 0 | 2 | 12.6179 | 184.7399 |
| Inside synchronous trace flush calls | 1 | 0 | 106.3894 | 12.4346 |
| Other elapsed time in the wait | 15 | 11 | 554.9321 | 292.7550 |
| Wait mark to processing mark | 0 | 0 | 0.0773 | 0.1487 |
| Companion after processing | 0 | 0 | 0.0000 | 18.6666 |
| **Total** | **21** | **19** | **1,013.3563** | **916.0810** |

Each first crossing is counted once. Each excess tick is charged to the stage in progress then. The other wait interval includes gaps between flushes, polling, observer work, scheduler delays and uninstrumented work. The brackets cannot identify how much came from each. The flush count is influenced by when a result arrives, so differences between one-, two- and three-flush populations are descriptive.

### Three requests worth distinguishing

- **Worst idle processing, 143.5286 ms.** The observed I/O interval was 4.2254 ms. The three flush calls occupied 16.1624 ms in total. The gaps between them occupied 109.7805 ms. The final group reached the reader at 137.7340 ms.
- **Worst loaded processing, 154.8133 ms.** The report log occurred at 0.2968 ms and the controller received completion at 7.3625 ms. The next 130.4452 ms elapsed before listening began. Synchronous flush calls occupied 0.2692 ms. The final group reached the reader at 149.3928 ms. The controller interval covers ready signaling, recording, flushing and any pauses. It cannot be attributed to a particular write.
- **Worst loaded optimistic floor, 127.3315 ms.** On a different request the report was already logged at 0.6595 ms and the delay log at 0.6618 ms. Observed I/O completion came at 127.3315 ms, and A at 141.6449 ms. The gap between a log and observed completion is not a measurement of radio processing. Even eliminating all work after observed completion on that request leaves a cost above the 123.7375 ms any-period limit for the original serial stress case.

## How much can earlier readiness recover?

The four joins retain progressively more evidence. The last two columns count requests exceeding the 5 Hz service budget. All times are milliseconds. A join that ignores validation or consumption is an optimistic sensitivity only.

| Join | Idle p95 | Loaded p95 | Idle max | Loaded max | Idle misses | Loaded misses |
|---|---:|---:|---:|---:|---:|---:|
| G · Raw log and completion floor | 6.0851 | 5.6432 | 14.0793 | 127.3315 | 0 | 1 |
| Q · Reader and controller receipt | 34.8862 | 34.5198 | 137.7340 | 149.3928 | 16 | 13 |
| J · Also wait for all recorded flush returns | 34.8906 | 34.5268 | 142.0186 | 149.3928 | 16 | 14 |
| A · Also wait through processing | 41.2203 | 41.0370 | 143.5286 | 154.8133 | 21 | 19 |

Moving all the way from A to Q removes 11 of 40 deadline misses. Keeping the recorded synchronous flush returns at J removes ten. The median elapsed Q to A was 6.3221 ms idle and 6.4258 ms loaded. These are paired intervals. Subtracting the p95 columns would answer a different question. Adding a hypothetical fixed 2 ms validation allowance at Q adds zero new misses in either hour. At 5 ms it adds one idle and five loaded. The reader timestamp precedes processing and is unsuitable for direct publication.

## What delivery cannot fix

At 5 Hz, each hour's service sequence and skip counts produce 3,600 virtual slots or 720 seconds. All observed A costs fit inside 200 ms. No new busy slot occurs at this rate. Holding serial occupancy and rejected decisions at A, while hypothetically allowing earlier use of accepted data, gives the following percentages of supported time. The actual archived cadence was much slower.

| Readiness with recorded gaps | Idle immediate | Loaded immediate | Idle settled | Loaded settled |
|---|---:|---:|---:|---:|
| G | 99.665214% | 99.493621% | 99.333250% | 98.999875% |
| Q | 99.502316% | 99.356291% | 99.333250% | 98.999875% |
| J | 99.500651% | 99.344872% | 99.333250% | 98.999875% |
| A | 99.480086% | 99.312624% | 99.333250% | 98.999875% |

The alternative serial Q replay exactly reproduces B14.5, including its earlier rejection decisions. Its immediate coverage is 99.501472% idle and 99.353489% loaded. The small differences arise because retaining A can delay revocation of an old observation. They confer no safety advantage. Omitting recorded skips lets all four joins clear both 99.5% targets. Reinstating skips leaves none.

**The settled figures equal the mathematical ceiling at these fixed positions.** For n consecutive valid observations, a guaranteed bracket can cover at most (n − 1) × 200 ms less 50 µs, or zero if negative. Start, tail and every interruption matter. The [post-plan calculation](DELIVERY-CEILING-B14.6B.md) totals 715.1994 eligible seconds idle and 712.7991 loaded. The target is 716.4000 seconds.

Even with perfect delivery, at least **four idle and ten loaded skipped positions** would have to contain new valid observations in favorable locations. The rejected positions can stay rejected. With three and nine replacements respectively, the optimum in each case is 716.39955 seconds, just **450 µs short**. Rounding the percentage to 99.50% would give the wrong decision. These are minimum requirements on a hypothetical future trace. No missing observations were filled in the measurements.

## Engineering decision

Instrument the controller receipt and publication interval, listen setup, flush return, observer queue, gate and actual application return on a common origin. Separate acquisition from derived reporting only after fresh identity, loss, durability, continuity, uncertainty and expiration checks can be preserved. Require evidence on missed observations in addition to tail latency. The [safe handoff requirements](DELIVERY-B14.6B.md#safe-separation-of-work) retain one outstanding request and all recovery controls.

A separate implementation checked 7,906 requests, 17,228 flush calls, 905 order statistics, 15,812 deadline partitions, 240 coverage results and all 266,240 missing-position subsets across the two hour-derived schedules. The B14.5 reports replayed byte for byte. This is offline consistency evidence. No sampler, rate, service, Windows clock, radio or hardware setting changed. No AP or UTC accuracy follows.
