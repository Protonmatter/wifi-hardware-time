# B14.16A • Can a tighter progression law keep a station clock within 100 µs?

19 December 2026 · [Primary protocol](EXPERIMENT-B14.16.md) · [Mathematics and replay](PROGRESSION-B14.16A.md) · [Between-grid test](BETWEEN-B14.16A.md) · [Vertex extension](VERTICES-B14.16A.md) · [Winsock findings](FINDINGS-B14.16B.md)

**Under the three tested SoC relationships, no fixed nonnegative rate and correction allowance consistent with the loaded hour can give 99.5% opportunity within ±100 µs using this single-anchor budget and schedule.** Even allowing the most favorable placement at every sample, the optimistic limits are 68.51% under simultaneous sampling, 71.71% for either endpoint of a three-count bracket, and 80.44% for independent ±10 µs skew. Host brackets alone leave the question open. These are conditional results about the estimator and archived observations. They establish no physical chipset limit.

## A1 • Progression required by the observations

Both prior B14.15A reports were reproduced before scoring. Five sessions retain 7,906 assigned operations, 7,902 timely observations, 14 extra groups, four late revocations, 194 skipped slots and 18 epochs. For each model the all-pairs calculation covers 5,992,093 comparisons. Host brackets place 12,095 wholly within two seconds, 432,405 strictly between two and sixty, 5,547,243 at or beyond sixty, and 350 across a threshold. These overlapping comparisons are not independent trials.

The rate r bounds progression about nominal. J is a single allowable phase difference over any interval in the epoch. Each T difference also gets one bin. The minimum compatible whole ppm rates below come from joint constraint closure. A passing model is a possible assignment of the declared intervals. The underlying source and actual motion remain unverified.

| Sample relationship | Idle J=0 | Idle J=25 µs | Loaded J=0 | Loaded J=25 µs |
|---|---:|---:|---:|---:|
| Host only | 44 | 44 | 43 | 43 |
| Simultaneous S | 112 | 87 | 140 | 115 |
| Either endpoint within three counts, outer model | 106 | 81 | 134 | 109 |
| Independent signed skew up to 10 µs | 92 | 67 | 120 | 95 |

At 100 ppm with simultaneous S, a short interval requires at least 11.9463380659 µs additive discrepancy idle and 39.2614195696 µs loaded. The smallest whole-µs J fitting the corresponding joint systems is 12 and 40. The loaded lower bound on cumulative variation is 83.3121142546 µs from disjoint intervals. Range and cumulative variation answer different questions. No jump count or cause follows. At zero rate in the loaded hour, the rounded pair minimum is 62,251 µs while joint feasibility needs 62,321 µs. Independent pair checks can miss a contradiction.

## A2 • Same observations, different motion

A generated clock sampled every second can run 200 ppm fast during each first half and 200 ppm slow during each second half. A second history reverses those rates. The same words fit zero drift and zero correction, but the two clocks differ by 200 µs at every midpoint. A next-sample test never sees that difference.

For the real words we retained one constructed center path in each epoch, fixed both endpoint times and allowed opposite linear rate histories between them. The extra pulse case permits a temporary phase discrepancy of +25 µs in one history and −25 µs in the other, returning to zero at each observation. The table counts midpoint separations ≥200 µs. A single estimate at such a midpoint cannot be strictly within ±100 µs of both alternatives.

| Gaps on constructed paths | Total | Rate only | With temporary phase difference |
|---|---:|---:|---:|
| All sessions | 7,884 | 168 | 7,864 |
| Host windows wholly within two seconds | 7,823 | 107 | 7,803 |
| Idle hour | 3,586 | 10 | 3,578 |
| Loaded hour | 3,578 | 14 | 3,568 |

The rows overlap. A relative clock change, temporary remapping or shifted read can also produce the same displaced word. An 80 µs one-sample example is included. The construction establishes ambiguity under the model. No such phase pulse was observed. The original continuous histories remain possible. A separately verified smoothness or discontinuity limit could exclude some alternatives.

## A3 • An independent event

Use a separately identified physical event between the existing sample times. A two-frame test must bind each retry and frame, local TSF bank, link and generation, independently calibrated transmit interval, propagation change and receive reference plane. A disjoint interval falsifies their combined assumptions. An embedded peer time alone cannot isolate local error. The [Windows UDP control](FINDINGS-B14.16B.md) yielded no usable timestamp or qualifying echo. No packet-derived term entered these bounds.

## A4 • Rate tolerance versus required rate

Retain the original single-anchor budget at 200 ppm with a 25 µs correction and 0.5 µs bin allowance. Each percentage is conditional time strictly below the given radius divided by the full sampler lifetime. Denied time includes startup, interruptions and the final tail.

| Hour and placement | ±100 µs | ±250 µs | ±500 µs |
|---|---:|---:|---:|
| Idle, host window | 0.000% | 39.625% | 97.402% |
| Idle, hypothetical reference | 28.352% | 99.250% | 99.526% |
| Idle, ideal | 34.600% | 99.660% | 99.915% |
| Loaded, host window | 0.000% | 36.558% | 96.440% |
| Loaded, hypothetical reference | 28.368% | 99.074% | 99.458% |
| Loaded, ideal | 34.603% | 99.465% | 99.807% |

The hypothetical case retains the earlier ±5 µs T reference, three-count transfer, four-second refresh, five-second calibration expiry and 1 ms validation. The ideal case grants immediate use at Q and exact placement at H. Both retain the original timing interruptions. With J=25 µs at ±100 µs the ideal opportunity allows at most 71 whole ppm idle and 63 loaded for 99.5%. The simultaneous history requires 87 and 115. At J=0 those limits improve to 95 and 84, still below 112 and 140. With the hypothetical validation and calibration schedule the loaded hour falls short of 99.5% even at zero drift with J=0 for all three targets. That is a lifetime and availability restriction.

### Could a different allocation rescue the target?

The [exploratory upper bound](VERTICES-B14.16A.md) allows each observation its own most favorable rate and J satisfying necessary constraints from the entire hour. This intentionally gives the model access to hindsight. It is an exclusion test. No deployed estimator could use it as a forecast.

| Model | Idle ideal ceiling | Loaded ideal ceiling | Idle hypothetical ceiling | Loaded hypothetical ceiling |
|---|---:|---:|---:|---:|
| Host-only rate constraints | 99.914747% | 99.806889% | 99.526012% | 99.458266% |
| Simultaneous | 86.037704% | 68.508637% | 74.975539% | 59.621284% |
| Either endpoint, three counts | 91.047770% | 71.711793% | 79.366967% | 62.428970% |
| Signed 10 µs | 99.682418% | 80.443147% | 91.762333% | 70.082332% |

The ceiling is for ±100 µs. A high ceiling does not validate accuracy. Host-only constraints are weak enough to accommodate a much tighter fitted rate because sampling time is poorly known. A hypothetical placement budget held fixed across different progression hypotheses is a sensitivity, without proof that all the premises can hold together. Across 72 hour/model/placement/threshold combinations, 31 have a frozen grid point reaching 99.5%, 40 are excluded by the optimistic bound, and one lies between them. The remaining idle host-only model with hypothetical placement admits 44 ppm at zero J, below its 47 ppm limit. This resolves that numerical budget only.

## A5 • Held-out challenges

The later half of each hour challenged the J fitted on the earlier half at each frozen rate. There were 27 joint failures among 64 challenges. Eleven occurred under load and sixteen at idle. In eight idle failures no individual next-increment bin was disjoint. Under simultaneity at 50 ppm, the idle prefix fit J=0 and first failed at timely ordinal 1,844. The loaded prefix fit J=1 µs and first failed at 3,180. Failure latches until a new epoch. A prediction whose duration uses the newly received S is a retrospective diagnostic. These previously studied sessions provide no untouched external cohort.

**Engineering decision.** Keep the current clock and both holds unchanged. Seek an independent reference with verified sampling and generation inside the ordinary gaps. Treat a shorter verified cadence, demonstrated motion constraints, and a different estimator with its own proof as distinct options. The data do not justify tightening the production policy, disabling W32Time or increasing radio traffic.
