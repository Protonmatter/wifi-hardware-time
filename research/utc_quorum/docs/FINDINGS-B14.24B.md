# B14.24B • Select validated observations or wait for more?

[Plan](EXPERIMENT-B14.24.md) · [Consumer](../verification/pace24.cpp) · [Independent audit](../clock_observer/pace24.py) · [Delay derivation](READINESS-B14.24B.md) · [Reproduction](REPLAY-B14.24.md)

**Both workers delivered all 2,400 scheduled labels per arm in the longer trials.** When a single validation was delayed by 300 ms in each of two short excerpts, waiting lost twelve deadlines. Using only the validated constraints kept all twelve, with wider intervals. The evidence supports testing the latter as a fallback at ±500 µs. There was no delivery gain in ordinary, undisturbed excerpts.

## B1 • Two consumers, one cutoff

Each target x has a fixed cutoff C = x + 480 ms and deadline D = x + 500 ms. This is the alternate B14.23 contract. Neither worker includes withdrawals after C. Both preserve the earlier host brackets, TSF bin, epoch support, nominal ±200 ppm rate envelope, conditional 25 µs pairwise phase allowance, 3 s retention, strict <999 µs width and original unflushed 500 ms tail.

- **WAIT** considers the ordered positive observations with represented receipt Q + 25 ms strictly before C. It waits for every selected observation to be ready under the replay schedule. Modeled readiness is the effective replay receipt R plus 25 ms plus any injected delay. The first eligible tick is one tick later.
- **READY** uses only positives whose modeled readiness is strictly before C. It checks each active observation separately. Later validated words can remain available when an earlier one is pending. Waking late never moves C.
- Both workers apply withdrawals and expiry through C even when they remove data that previously supported a label. The feeder supplies the ordered prefix, including ties. Original event ID, input membership mask, actual feeder, preparation, computation, queue and output marks are retained. The input has 16 pending positions. The private output worker has four waiting slots and one item in service. Drops, refusals, late completions and ties earn zero service credit. No public result is issued.

Neither a modeled validation time nor the ordered replay prefix establishes that a live device delivered a complete, validated history. In a generated conflict control, removing the pending positive made a contradiction appear eligible. The independent audit marked this inconsistent and gave zero credit. A real consumer would not know the hidden contradiction at C.

## B2 • What happened to event 54,053?

The [original measurement](FINDINGS-B14.23B.md) remains 232 µs late. All 2,760 original positions from B14.23 were audited again, including 1,800 at 20 ms margin. Of 1,393 nominally eligible occurrences, 1,390 kept identical endpoints, three grew wider and all remained width eligible. The other 407 positions were unserved. At ID 54,053 the two remaining observations moved the lower endpoint −3.75348 µs and the upper endpoint +23.26844 µs. The old completion time was never reclassified.

The new unscaled trials included the same ID twice per policy. Positive values in the final column mean time remaining.

| Replay order | Worker | Modeled wait still required after preparation | Width | Time left at completion |
|---|---|---:|---:|---:|
| First | WAIT | 9.9025 ms | 524.99858 µs | 4.6226 ms |
| First | READY | 0 | 552.02050 µs | 10.1209 ms |
| Reverse | READY | 0 | 552.02050 µs | 12.0583 ms |
| Reverse | WAIT | 0 | 524.99858 µs | 5.7504 ms |

All four met the deadline. WAIT needed no extra sleep on the second pass because the observation was already ready when its preparation finished. READY still excludes a positive that did not meet the earlier fixed cutoff. Each process experienced its own scheduling and receipt times. A different elapsed time cannot be assigned solely to the policy.

## B3 • What the archived inputs tolerate

The [full-record calculation](../verification/readiness24.py) keeps the 480 ms cutoff, 500 ms hard tail and every withdrawal fixed. It adds a common upper bound J to the nominal 25 ms positive-validation cost. Each observation may independently experience delay between zero and J. On compatible inputs the minimum eligible coverage occurs when all incur J. This is an interval-availability calculation before processing and delivery costs. See the [proof and restrictions](READINESS-B14.24B.md).

| Recording | Time at J=0 | Grid count at J=0 | First lost grid position at J | Last J meeting time | Last J meeting grid |
|---|---:|---:|---:|---:|---:|
| Idle 146 | 88.928181% | 5,354 / 6,024 | 9.8490 ms | — | — |
| Idle 289 | 98.033103% | 5,903 / 6,022 | 30.9430 ms | — | — |
| Idle 297 | 99.100068% | 5,985 / 6,040 | 8.7289 ms | — | — |
| Idle hour | 99.827560% | 71,913 / 72,042 | 6.3849 ms | 294.1318 ms | 292.8992 ms |
| Loaded hour | 99.579235% | 71,776 / 72,082 | 7.8459 ms | 83.4405 ms | 85.6444 ms |

The target is 199/200 of **each** full population. The short sessions miss at zero. A first time tick is lost with just 100 ns of additional cost on all five sessions. The first lost grid position and failure of the aggregate threshold are different events.

Both hours meet both thresholds through **83.4405 ms of additional positive delay**. At that point loaded time is 39 ticks above the minimum. At 83.4406 ms it is four ticks short. The loaded event count is 71,727 in both cases. The [prior cutoff result](FINDINGS-B14.23B.md) moved the evidence cutoff itself. Here only positive readiness changes. Neither number grants extra time to deliver the label. Twenty-eight separate native comparisons checked the relevant boundaries. The 81,103,990,302 target ticks and 162,210 original event IDs were retained, with no nominal contradictions.

## B4 • Observed delivery and pressure

The [driver](../verification/pace24.py) used 16 preselected matched pairs and alternating policy order. Each process warmed source history from its archive and started with an empty application queue. Long trials used 600 original targets each, at 20 Hz for 30 s, beginning three quarters through each hour. The repeat reversed arm order for each source. Idle and loaded name the original acquisitions, not measured load on the replay host.

| Workload | Scheduled per arm | WAIT early | READY early | READY intervals wider |
|---|---:|---:|---:|---:|
| Startup | 240 | 114 | 114 | 0 |
| Four 30 s trials | 2,400 | 2,400 | 2,400 | 14 |
| Clean midpoints | 240 | 240 | 240 | 0 |
| Output worker stalled for 600 ms | 240 | 213 | 216 | 0 |
| Positive validation delayed by 300 ms | 240 | 228 | 240 | 12 |
| Four withdrawal crossings | 240 | 127 | 127 | 0 |
| **Descriptive total** | **3,600** | **3,322** | **3,337** | **26** |

Each of the eight longer runs separately cleared 99.5%. These are two distinct 30 s sections repeated in both orders. There is no independent full-hour timed run. Startup and withdrawal refusals stayed in the denominators. Each arm retained the same 3,361 nominally eligible positions. No measured contradiction was hidden. The synthetic controls show why this outcome cannot be assumed.

In the longer runs, WAIT required additional validation time after preparation three times. READY required none. The smallest observed delivery margins were 0.4726 ms for WAIT and 2.2771 ms for READY. The respective p95 computation times were 2.4 and 2.5 µs. Cutoff dispatch lateness was 15.3907 and 15.3658 ms at p95. These values describe this host and measurement method. They cannot identify timer policy or predict the next worst delay.

**Validation pressure.** A single delayed input in each recording caused a serialized wait in WAIT. Original IDs 36,034–36,039 idle and 36,053–36,058 loaded missed their deadlines. Subsequent cutoff dispatch lateness reached 240.3573 and 228.2333 ms. READY delivered all these positions early. On the same recorded receipt histories, dropping unready inputs could only maintain or widen a compatible interval. The maximum increase among the twelve widened intervals was 424.41394 µs.

**Output pressure.** Across the two stall trials WAIT dropped 16 and delivered 11 eligible results late. READY dropped 14 and delivered ten late. One WAIT miss, loaded ID 36,076 at position 35, preceded the stall at position 41. All four waiting slots filled. Both trials recovered at local ID 54 for WAIT and 53 for READY. The two workers used identical intervals during these trials. Different scheduling can change which arrivals hit a full queue. This three-event difference does not isolate a selection effect.

### Exploratory tighter radii

After timing, filter the originally credited positions in each arm by width < (2r − 1) µs for each integer radius r from 1 through 500 µs. Keep all scheduled IDs in the denominator. The width array in each run uses millionths of a microsecond. No timing mark changes.

| Radius | WAIT long trials | READY long trials |
|---|---:|---:|
| ±100 µs | 0 / 2,400 | 0 / 2,400 |
| ±250 µs | 1,982 / 2,400 | 1,973 / 2,400 |
| ±400 µs | 2,378 / 2,400 | 2,377 / 2,400 |
| ±475 µs | 2,400 / 2,400 | 2,399 / 2,400 |
| ±500 µs | 2,400 / 2,400 | 2,400 / 2,400 |

For these combined long-trial positions the smallest whole radii clearing 99.5% were 423 µs and 427 µs. This is a retrospective filter. The worker was run at ±500 µs only.

## B5 • Decision and audit

Keep both paths for further study. Test a strictly budgeted choice between an already valid interval and a potentially tighter one. Require explicit handling of later conflicts, invalidations and delayed consumers. A new experiment should vary the cost and frequency of unavailable inputs with a known reference, measuring lost intervals and deadline failures independently. Do not presume a crossover or select the best cutoff from the same test set.

Review reproduced a reporting corner case in which a reset could remove a delayed observation before it was ever selected. The older summary used its nominal due time alone. The revised check requires membership in the actual WAIT mask. Both measured injections really were selected. All 32 trials, 16 comparisons, generated controls and the native image were unchanged. The original reserved schedule and exact source identities are checked as described in the [replay guide](REPLAY-B14.24.md).

These data do not establish hardware simultaneity, physical station accuracy, an access-point mapping, continuous delivery or UTC. No new acquisition, network experiment, system setting or operating clock change occurred.
