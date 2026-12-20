# B14.11A • Can a delayed station timestamp still tell us the time now?

19 December 2026 · [Frozen plan](EXPERIMENT-B14.11A.md) · [Replay and proof](AVAILABILITY-B14.11A.md) · [Producer contract](PRODUCER-B14.11A.md) · [Earlier evidence](FINDINGS-B14.10A.md)

**Yes, conditionally.** A timestamp must retain its original capture interval. The median cost of projecting from window close to complete pair receipt was only **4.603 µs idle and 4.586 µs loaded** in radius at ±200 ppm. The clock itself advanced by milliseconds. Substituting the old value at receipt would leave a large phase error.

**The original host brackets still preclude a strict 100 µs guarantee.** At each exposed tick there are two continuous, no-jump clock histories consistent with the available host windows and TSF words that disagree by more than 200 µs. The histories can differ across prefixes. The sufficient radius stays below 1 ms for 99.915% and 99.807% of the two whole sessions. These are conditional station-clock coverage fractions. There is no independent timing reference, established sample identity or calibrated physical placement. No timestamp was released.

## A1 • Earliest evidence

Replayed all 7,920 original groups in reader order. Relative to the report log, the earliest report line R arrived at 8.4648 ms, the earliest SoC line S at 8.5811 ms and the earliest complete group D at 8.6113 ms. These are separate minima. Zero groups reached even R by 100 µs or 2 ms from that log. The reader marks precede enqueue, validation and application use.

| All groups in hour | Report p50 / p95, ms | SoC p50 / p95, ms | Complete p50 / p95, ms | Paired R→D p50 / p95, µs |
|---|---:|---:|---:|---:|
| Idle, 3,595 | 22.8959 / 34.4232 | 22.9706 / 34.5341 | 23.0175 / 34.6108 | 150.4 / 219.7 |
| Loaded, 3,593 | 22.8029 / 34.1277 | 22.8861 / 34.1821 | 22.9346 / 34.2612 | 150.6 / 231.7 |

For the 7,906 assigned operations, R was present by processing mark P in all 7,906, S in 7,862 and D in 7,852. Of 7,902 accepted operations, 7,848 had all fields by P. That falls to 7,845 with an illustrative additional 100 µs of validation. The maximum R→D lead in the loaded hour was 26.5406 ms. Never infer complete evidence from the wait predicate or processing mark.

## A2 • Early warnings and their limits

At R the primary 20 ms command test flagged all 14 original extras, with 13 absent commands and one reused command. At S all seven unusual first members showed excess TSF movement. D matched the earlier classifications on every valid group, after checking the interface and low-word residue. The four late assignments had unused nearby commands too. The residue is an integrity check with a 32-bit alias, without independent evidence of freshness.

Across all 16 files and three lookbacks the C++ and Python implementations agreed on **117,342 stage outputs** from 13,038 report groups. The final decisions also matched the frozen reference. A generated competing suffix preserved every earlier output. A bad final field or premature reset refused the stream without committing the partial group. No provisional result has publication authority.

- In the seven other files with zero reported loss, all 22 reports from the eleven unfiltered transport pairs lacked a nearby command at 20 ms. All eleven first members showed excess movement. The first receipt across 4,192 reports was 86.2302 ms after its log. Ten pairs had complete joint observer coverage.
- The three prior scan trials without private requests retain their failed deadlines. All six groups had no command reference. The failed observer file has 920 groups and 425 recorded losses. Keep its single unfiltered match separate. No controller times are invented for these populations.

## A3 • Where the elapsed time went

All 17,228 recorded flush brackets and 7,906 assigned operations reconciled. The final companion was the limiting input to Q in every assigned operation. All last diagnostic logs were at or before first report receipt. The largest unresolved interval was **after the last log and before the first receipt**. The table sums per-operation time in each hour. It does not represent continuous system occupation.

| Observer path in seconds | Idle | Loaded |
|---|---:|---:|
| Submission to report log | 1.06985 | 1.13820 |
| Report log to last diagnostic log | 0.01022 | 0.00872 |
| Last diagnostic log to first report receipt | 89.71829 | 86.69718 |
| First report receipt to SoC receipt | 0.31323 | 0.32878 |
| SoC receipt to complete group | 0.19606 | 0.20582 |
| Complete group to Q | 0 | 0 |
| Q to later of Q and P | 22.46998 | 23.03672 |

Partitioning report-log-to-first-receipt time by recorded synchronous flush calls puts 2.896% idle and 1.922% loaded inside calls. Before the first call accounts for 44.206% and 47.357%, between calls 51.819% and 49.589%, after the last call 1.079% and 1.132%. The receipt itself fell after the final call in 3,553 of 3,589 idle and 3,573 of 3,585 loaded operations. An elapsed overlap cannot establish a cause. The data cannot isolate kernel buffering, scheduling, observer handoff, pipe transit and reader work. Controller totals overlap the observer timeline.

## A4 • Every-tick current-time coverage

The primary simulation joins the controller and completed diagnostic streams without the future schedule. The joined 7,906 provisional candidates and 7,902 timely cases agreed with the retrospective ledger. This consistency does not prove ownership. The model assumes a fresh sample inside its submission-to-log window, one continuous station source per retained epoch, a 1 µs bin, ±200 ppm progression and at most 25 µs discrepancy over any anchor-to-query interval. Revoke on a late candidate at Q. Stop support 3 s after the latest accepted submission. Use every QPC tick in the full sampler lifetime, including startup, interruptions and the tail.

| Strict target | Idle midpoint | Idle whole µs | Loaded midpoint | Loaded whole µs |
|---|---:|---:|---:|---:|
| ±100 µs | 0% | 0% | 0% | 0% |
| ±250 µs | 39.6658% | 39.5498% | 36.5794% | 36.4658% |
| ±500 µs | 98.7458% | 98.7385% | 98.1863% | 98.1783% |
| ±1,000 µs | 99.9147% | 99.9147% | 99.8069% | 99.8069% |

The idle horizon was 3,602.089358 s with 3.070907 s unavailable. The loaded horizon was 3,604.0572023 s with 6.9598394 s unavailable. Every exposed tick satisfied the conditional 1 ms bound. A stricter 1 s age cutoff reduced full-session 1 ms coverage to 97.0428% and 96.9327%. All rates are conditional coverage, never a measured percentage of correct UTC timestamps.

### Why 100 µs fails

The smallest midpoint radii after receipt were 132.71867 µs idle and 129.42851 µs loaded. Keeping every true TSF at its bin center gives **lower bounds on worst-case error of 107.21867 and 103.92851 µs** respectively at the most favorable ticks. The witness separation is nondecreasing between updates. Witnesses were feasible for every primary prefix in all five sessions. Every one of the 80,922,360,524 exposed ticks therefore fails the strict 100 µs guarantee under that host-only information set. No estimate is asserted on the remaining ticks. An independently established source, narrower placement, SoC relation or extra continuity information changes the problem.

An instant update at window close still yielded zero midpoint coverage at 100 µs. It would raise 250 µs coverage to 41.9954% and 38.7961%. Consuming at R instead of Q with perfect foreknowledge of the final fields increases that target by only 0.0131 and 0.0137 percentage points. The [post hoc command-bound test](COMMAND-B14.11A.md) raised 250 µs coverage to 47.3517% and 43.6150% while 100 µs midpoint coverage remained at zero. In that sensitivity the no-jump witness alone leaves some ticks undecided. No physical command fence was verified.

### How much would better placement buy?

For the hypothetical latest-only sensitivity, keep all actual Q receipt times and the same gaps. Assume a verified tighter capture interval at the center of each recorded host window. These are single-anchor sufficient fractions. They do not cap what another estimator with independent information might achieve.

| Hypothetical placement | Idle below 100 µs | Loaded below 100 µs |
|---|---:|---:|
| Exact center | 34.5852% | 34.5878% |
| ±10 µs | 29.6047% | 29.6184% |
| ±25 µs | 22.1341% | 22.1643% |
| ±50 µs | 9.6854% | 9.7430% |

The latest observed anchor alone yields only 97.4037% and 96.4420% at 500 µs. Intersecting the available history helps at this threshold. It never imports a future bracket. Under the original placement, delay alone adds 6.9121 and 6.8409 µs p95 of radius from window close to Q. Even the smallest individual lower bound on the lag of an unpropagated TSF bin center at receipt was 8.5840 ms idle and 8.6295 ms loaded. Preserve the sample epoch and advance the value.

## A5 • Decision

Prioritize a supported, owned record with bounded capture placement, event identity, generation and early availability. A rejection signal at R is useful for fault handling. Waiting for the integrity field is inexpensive in typical operations compared with the earlier delivery interval, and it remains mandatory for the existing diagnostic contract. The [producer design](PRODUCER-B14.11A.md) specifies the missing observables, age and cadence budget, and validation stops. Keep both acquisition holds. No hardware, AP, UTC, operational or application-use qualification follows.
