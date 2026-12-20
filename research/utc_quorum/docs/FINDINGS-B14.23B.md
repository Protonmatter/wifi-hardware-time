# B14.23B • Paced station labels under a delivery deadline

[Technical plan](EXPERIMENT-B14.23.md) · [Native consumer](../verification/pace23.cpp) · [Independent checker](../clock_observer/pace23.py) · [Calculation](CUTOFF-B14.23B.md) · [Replay](REPLAY-B14.23.md)

**A 20 ms processing allowance delivered 719 of 720 interior labels early. One missed by 232 µs.** The worker had already passed the deadline when computation started. At startup, just 228 of 480 scheduled events earned credit at that margin. All were offline, real-time replays using archived source schedules on one Windows ARM64 host. These experiments do not establish physical accuracy.

## B1 • What an earlier cutoff changes

For an event at x the deadline remains D = x + 500 ms. Under the [original rule](PROTOCOL-B14.22B.md), a withdrawal at D must count. Two source histories can be identical until that last tick and require opposite decisions. The worker cannot issue an irrevocable early answer for both. Waiting through D leaves no time for positive-duration processing.

The other variants label the same x using the history through C = D − m. With m=20 ms that is x + 480 ms. A subsequent withdrawal can change the answer at D. Neither the measurement nor the exact-D comparison amends the answer. Any downstream implementation must carry C explicitly. Keep the original 25 ms modeled validation, 3 s expiry, ±200 ppm, 25 µs pairwise phase displacement and strict <999 µs width for the guarded ±500 µs claim. Every D at or beyond the original close remains unserved. The original prospective requirements remain open.

## B2 • Fixed recording schedules

Across five recordings the [sweep](../clock_observer/cutoff23.py) covered all 5,000,001 possible integer margins, 81,103,990,302 target counter ticks and 162,210 application positions per margin. The 7,906 original requests supplied 7,902 timely observations and four withdrawals. At the selected margins and the measured threshold neighbors the native calculation agreed with the independent profiles after clipping the original tail. Gains and losses below compare the individual outcomes at 20 ms against the frozen schedule.

| Recording | Coverage at 0 ms | Coverage at 5 ms | Coverage at 20 ms | 20 ms event count | Lost / gained |
|---|---:|---:|---:|---:|---:|
| Idle 146 | 89.125371% | 89.077224% | 88.928181% | 5,354 / 6,024 | 11 / 0 |
| Idle 289 | 98.039746% | 98.038085% | 98.033103% | 5,903 / 6,022 | 1 / 0 |
| Idle 297 | 99.106691% | 99.105035% | 99.100068% | 5,985 / 6,040 | 0 / 0 |
| Idle hour | 99.832557% | 99.831308% | 99.827560% | 71,913 / 72,042 | 7 / 1 |
| Loaded hour | 99.591798% | 99.588745% | 99.579235% | 71,776 / 72,082 | 20 / 3 |

Both hour recordings simultaneously satisfy the time and original-grid 199/200 thresholds without contradictions from m=0 through **105.8949 ms**. No larger margin passes both. At that boundary the loaded recording has 71,722 credited events. At 105.8950 ms it has 71,721, while continuous coverage still exceeds 99.5%. The idle recording alone clears through 313.8860 ms. No short session clears at any margin. At the chosen 20 ms the loaded schedule can lose 54 more events or 2.8556718 s of separate time coverage before falling below threshold. These are aggregate margins, never an individual timing guarantee.

Earlier eligibility also affects interval content. At 20 ms on the two hours, 2,127 idle and 2,253 loaded retained intervals widened. Three loaded positions changed from unsupported at D to eligible at C. The station data did not improve. The worker used a different evidence cutoff.

### How much does application phase matter?

The [post-sweep extension](PLACEMENT-B14.23B.md) varied the start phase and perturbed scheduled event instants, keeping each schedule's denominator. At 20 ms both hours clear 99.5% of events at all 500,000 phases of the 20 Hz grid. Even allowing independent movement by up to 20 ms per event, every nominal phase still clears under the model. The loaded timeline has 35 outages. At least 50 ms spacing permits at most 318 missed targets on that timeline with no fixed population. One arrival per second is a different population. At 20 ms only 8,496,639 of the 10,000,000 one-second phases clear the event threshold on the loaded recording.

At 105.8949 ms just 301,255 of the 500,000 loaded 20 Hz phases clear, despite a pass at the original phase. No phase at that boundary guarantees a pass against every allowed ±20 ms event perturbation. The calculation makes no distributional assumption and models the target instants, not when a thread happens to wake.

## B3 • First 15 real-time trials

The [driver](../verification/pace23.py) scheduled the first 120 original IDs of each hour at the original 20 Hz cadence for all margins, then reversed the order. Two separate trials stalled the sink for 600 ms at local ID 41. Another centered on the first archived withdrawal. Idle and loaded name the original acquisitions. Host activity during these replays was uncontrolled.

The feeder uses ordinary waits and the local 10 MHz counter. It dispatches receipt, cutoff and admission in that order on ties. Only the ordered receipt prefix through C is passed to the interval logic. The worker also waits through simulated validation of the required observations from their actual replay receipt times. A separate thread takes items from four waiting positions and writes a private result cell. The completion mark follows that copy. Any late or tied output receives zero service credit. A full queue rejects the new item. A completed private copy is an audited candidate, never a production release. Refusals, overflow and original IDs remain observable. There are 16 separate pending input positions.

| Processing time reserved | Credited / scheduled | Eligible labels delivered early | p95 completion minus D | Latest completion minus D |
|---|---:|---:|---:|---:|
| 0 ms | 0 / 480 | 0 / 230 | +15.4393 ms | +25.7729 ms |
| 5 ms | 69 / 480 | 69 / 230 | +10.3560 ms | +14.0562 ms |
| 20 ms | 228 / 480 | 228 / 228 | −4.6464 ms | −2.7822 ms |

The table excludes the distinct stall and withdrawal trials. Latencies include every completed output, even a refusal. Each idle startup had 42 unsupported positions and each loaded startup had 80. None of these startup excerpts met the scheduled 99.5% criterion. In the withdrawal excerpt 91 of 120 earned credit, 28 were unsupported and one interval was too wide.

## B4 • Backpressure and the interior check

At both startup stalls the waiting queue rejected IDs 46 through 52. The idle trial credited 67 of 120 and first recovered at ID 54. The loaded trial credited 40 of 120 and first recovered at ID 81. All seven loaded overflow IDs were already unsupported. This prevents a clean inference about loss of usable loaded results.

We therefore specified a [separate exploratory follow-up](INTERIOR-B14.23B.md) after seeing those results. The same worker and image replayed six fixed quartile excerpts and two additional midpoint stalls. The station history was warmed, the application queues started empty, and all IDs were retained. The results are separate from the first 15 trials.

| Interior trial | Credited | Late | Dropped | First recovery |
|---|---:|---:|---:|---|
| Idle quarters, no stall | 359 / 360 | 1 | 0 | — |
| Loaded quarters, no stall | 360 / 360 | 0 | 0 | — |
| Idle midpoint stall | 108 / 120 | 5 | 7 | local ID 53 at +604.5867 ms |
| Loaded midpoint stall | 108 / 120 | 5 | 7 | local ID 53 at +607.8356 ms |

Of six unstalled interior excerpts, five earned 120/120 and one earned 119/120. That excerpt missed 99.5%. The combined 719/720 is descriptive only. Both midpoint stalls lost 12 otherwise useful labels compared with their separately measured matched positions. Recovery times start at the take of the stalled item.

### Account for the 232 µs miss

Idle third quarter, global ID 54,053, local position 22. Times below are relative to the as-of cutoff C.

| Mark | Time since C |
|---|---:|
| Feeder reached the cutoff | 4.5648 ms |
| Modeled input validation due | 13.9968 ms |
| Hard delivery deadline | 20.0000 ms |
| First computation mark | 20.2121 ms |
| Computation complete | 20.2253 ms |
| Enqueue | 20.2261 ms |
| Dequeue | 20.2318 ms |
| Sink completion | 20.2320 ms |

The worker began 6.2153 ms after the modeled readiness time. The subsequent computation and handoff took 19.9 µs. Even zero-cost arithmetic at that observed start would miss. Across the 720 unstalled interior outputs, p95 cutoff dispatch lateness was 15.4293 ms, computation 2.9 µs and queue wait 33.9 µs. Those percentiles need not refer to the same event. This does not identify a Windows timer policy, scheduler, power or service cause.

## B5 • Decision

Keep as-of-C labels a separate research option. The next useful comparison is a consumer that selects only inputs already validated at the cutoff and never performs a second serialized wait. Test the cost in lost or wider labels, preserve withdrawal ordering and compare both approaches at the same event IDs. A missing or late withdrawal cannot be treated as a positive. Run a deliberate late-output rejection control and measure external consumption separately before proposing any real release.

The 23 excerpts are not 23 independent hours. They demonstrate software timing under replay, with a simulated complete frontier and a modeled validation cost. No live acquisition, system change, physical mapping, access-point reference or UTC verification occurred. The [independent protocol](PROTOCOL-B14.22B.md) still requires fresh same-event observations and separate authorization.
