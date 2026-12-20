# B14.25B • Did the second wait pay for itself?

[Plan](EXPERIMENT-B14.25.md) · [Methods](DESIGN-B14.25.md) · [Worker](../verification/hybrid25.cpp) · [Checker](../clock_observer/hybrid25.py) · [Commands](REPLAY-B14.25.md)

**Keep READY as the simpler reference for the tested ±500 µs buffered application.** Bounded refinement helped some virtual schedules at stricter radii. In the ten measured comparisons HYBRID did not earn an additional delivered label over READY. Two positions were lost in separate output-stall runs. That small difference does not establish a causal disadvantage.

## Three policies

At the same event position x, freeze represented receipts and withdrawals at C = x + 480 ms. The hard deadline is D = x + 500 ms. WAIT waits for the nominal positive observations to finish validation. READY selects those already validated at C. HYBRID can also use observations ready by its actual scan, stops at the first sufficient interval and limits membership to validation completed by x + 490 ms. A worker waking after that horizon cannot add a newer observation. This is a deadline on eligibility, not a bound on when Windows wakes the thread.

Preserve the earlier 25 ms modeled validation cost, ±200 ppm envelope, one-count station bin, 25 µs pairwise phase allowance, 3 s retirement, original epoch rules and strict width below (2r−1) µs. No policy can credit a late or tied completion, a dropped ID or a result exposing a nominal contradiction in retrospective verification. The last test is an offline audit, not information available to the consumer.

## Timed Windows ARM64 replay

Each arm runs once per selected source section, in cyclic order. All 30 programs ran against original station schedules at 1× elapsed speed. The table combines the two source recordings per scenario. The source names describe acquisition conditions. Background activity on the replay host was uncontrolled.

| Workload | Scheduled per policy | WAIT | READY | HYBRID |
|---|---:|---:|---:|---:|
| One minute per recording at ±500 µs | 2,400 | 2,400 | 2,400 | 2,400 |
| Narrow ±250 µs | 240 | 209 | 209 | 209 |
| All new positives +100 ms at ±500 µs | 240 | 215 | 240 | 240 |
| Alternate positives +300 ms at ±400 µs | 240 | 204 | 239 | 239 |
| 600 ms output stalls at ±500 µs | 240 | 215 | 216 | 214 |
| **Descriptive total** | **3,360** | **3,243** | **3,304** | **3,302** |

All six individual one-minute programs credited 1,200 of 1,200. They share two source sections. Their smallest observed delivery margins were 1.5149 ms WAIT, 2.9832 ms READY and 2.4770 ms HYBRID. There is no basis to claim uninterrupted one-hour performance.

On the sustained-delay workload WAIT lost 25 labels to late completion. With an additional 300 ms on alternate positives, WAIT lost 30 to lateness and six to overflow. The two alternatives each refused one interval as too wide. In the output-stall workload the three policies respectively lost 15, 14 and 16 to overflow and ten each to late completion. The second wait cannot cure an output bottleneck.

### Event 54,053

During the ±500 µs trial the oldest two inputs supported a 552.02050 µs-wide interval. HYBRID had a third input ready at its first scan and reproduced WAIT's 524.99858 µs width. All three delivered early, with 12.6189, 4.7757 and 7.4901 ms remaining for WAIT, READY and HYBRID. The distinct dispatch times prevent treating these differences as an effect of policy alone.

At ±250 µs the width limit is 499 µs. Even WAIT's result was wider. HYBRID dispatched 2.1395 ms after C and scanned again 15.9617 ms later, 18.1012 ms after C. The eligibility horizon stayed fixed. This event and the intermittent loaded ID 36,058 were the only two timed positions with an additional HYBRID scan. Both remained too wide. At ID 36,058, only 38 µs remained when the private refusal arrived. Neither earned credit. The original B14.23 miss remains in its earlier record.

WAIT's width refusal at 54,053 also arrived 132.7 µs after D. Width takes precedence when assigning one reason per event. WAIT had 66 late completions and 65 dispositions labeled late. The revised checker counts recovery only if the sink actually served the scheduled stall. All six recorded stalls ran.

### Same-receipt arithmetic

A separate pass reconstructed every selected interval directly from the original brackets and replay receipt marks. Under the specific HYBRID histories, 3,315 positions produced the same eligible endpoints as a fixed READY selection, twelve tightened, one gained eligibility and 32 were unusable by either. The twelve tighter results were in the longer sections. Maximum reduction in full width was 323.36638 µs. This answers what the alternate arithmetic would have done with identical arrivals. Running each policy again changes actual receipts. In the timed runs no paired ID was credited by HYBRID alone relative to READY.

## Deterministic sweep

The cost sweep covers 594 combinations and 261,360 positions. It includes two 600-position original midpoint sections and a 120-position generated reset and gap example. It varies the extra cost, frequency, radius and policy. The following virtual results use the idle midpoint, an extra cost on every new positive and a ±250 µs radius. They exclude real dispatch and compute time.

| Extra cost | WAIT | READY | HYBRID |
|---|---:|---:|---:|
| 0 ms | 519 | 519 | 519 |
| 5 ms | 519 | 514 | 519 |
| 10 ms | 519 | 511 | 519 |
| 15 ms | 519 | 510 | 514 |
| 25 ms | 514 | 508 | 510 |
| 50 ms | 507 | 491 | 498 |
| 100 ms | 479 | 462 | 470 |
| 300 ms | 363 | 346 | 354 |

HYBRID recovered eight labels relative to READY at 10 ms, but WAIT still led at 300 ms in this tighter-radius example. A count advantage in a deterministic workload is not evidence that a Windows worker will realize it. In the measured schedules the refinements that tightened intervals were already available on the initial scan.

## What a reset can change

A generated control uses an observation sampled 90 ms after x. Without it the interval is too wide. A reset received exactly at C blocks the label. The same reset one tick later leaves the historical result unchanged. The fixture cannot say when the break took effect. If it occurred at x + 50 ms, the later observation could already belong to a different epoch.

An eventual consumer would need to know the contributing observations, the entire interval spanning them and x, and the evidence that the clock was continuous across that interval. A later break inside that span or withdrawal of its only continuity witness must block reuse. A proven unrelated change can leave the historical interval intact. Unknown timing or dependencies cannot authorize action. These are proposed use conditions. This study exercises neither a complete retraction channel nor an external consumer.

## Decision

Evaluate a no-sleep refinement that uses inputs available at dispatch, always bounded by the fixed upper eligibility horizon. Retain READY and compare them at tighter real-time radii on preselected segments. Require independent evidence of validation completion and a complete withdrawal channel before considering deployment. In the synthetic hidden-conflict control a private early result looked eligible while the full nominal intersection was empty. The audit rejected it. No such contradiction was observed in the timed runs.

All original clock and acquisition policies remain intact. No probe, device timestamp capture, AP comparison, system adjustment or UTC measurement occurred.
