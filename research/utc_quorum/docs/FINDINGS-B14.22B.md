# B14.22B • Native buffered station timestamps

[Plan](EXPERIMENT-B14.22.md) · [Native queue](NATIVE-B14.22B.md) · [Exact audit](PARITY-B14.22B.md) · [Prospective validation](PROTOCOL-B14.22B.md) · [Reproduce](REPLAY-B14.22.md)

**The native queue reproduced the Python station intervals at the frozen setting.** With a 500 ms lag and 25 ms allowed for evidence validation, guarded ±500 µs coverage reached 99.832557% idle and 99.591798% loaded. The longest continuous uncovered intervals were 2.0555356 s and 3.9956698 s. Neither measurement supplies independent station-time truth. The program currently operates on represented schedules inside an offline harness.

## B1 • Exact rate intersection

The [C++17 kernel](../verification/label22.cpp) uses signed integer picoseconds and the pinned multiword arithmetic from B14.18. For each eligible word it projects both ways using 99,980 and 100,020 ps per host tick, includes the one-count TSF bin and expands by a pairwise phase range of 25 µs. The label is the intersection of all eligible intervals. The guarded acceptance test is strict width below 999 µs. There is no fitted frequency, slew interpolation or future-derived calibration in this decision.

For target x, D=x+500 ms must precede session close. A positive row requires Q+25 ms strictly before D. Its eligibility ends at L+3 s. An explicit revocation at Q takes effect at Q, including equality with D. Changing the value of an ineligible positive observation left the earlier output unchanged. The same observation could produce a contradiction one tick later. A same-tick revocation refused the label.

Review found that direct synthetic inputs could place a delayed positive capture on the wrong side of an earlier reset. The archive joiner already requires serialized captures. In the direct C++ and Python inputs, a new capture must now begin strictly after the latest reset. Leading, consecutive and active-epoch reset controls exercise both sides of equality. Original inputs passed without alteration.

## B2–B3 • All-tick evidence and the actual queue

The queue releases accepted events in FIFO order and reports rejected IDs immediately on a separate path. It drains items due at the same tick before admitting a new event. Overflow never replaces a previously accepted item. End-of-session tail items receive explicit refusals. An application requiring one stream across both types of output needs bounded backpressure or a reserved acknowledgement scheme.

The all-tick certificate and the queued inputs have separate denominators. The [independent Python checker](../clock_observer/labels22.py) reconstructs eligibility from original receipts. It checks the whole partition, all slope changes, winning anchor IDs, exact endpoints at both ends of each affine piece, strict state and longest loss. The same affine winners at both endpoints dominate throughout a region where no candidate changes slope. It also checks the reference scorer and the per-event delivery stream in emission order.

The 30 combinations cover all five sessions at 0 and 25 ms verification costs and ±100, ±250 and ±500 µs. **248,720 pieces** account for all 81,103,990,302 original target ticks under each common setting. All comparisons agreed. The replay retains 7,906 requests, 7,902 timely samples, four revocations, 194 skipped slots, 14 unassigned groups and 18 epochs. No setting produced contradictory intervals. No original session passed the ±100 µs guard at any tick.

| Recording | Guarded time, ±500 µs | 20 Hz events labeled / offered | Event share | Longest time loss |
|---|---:|---:|---:|---:|
| Idle 146 | 89.125371% | 5,365 / 6,024 | 89.060425% | 2.4351684 s |
| Idle 289 | 98.039746% | 5,904 / 6,022 | 98.040518% | 4.3006396 s |
| Idle 297 | 99.106691% | 5,985 / 6,040 | 99.089404% | 1.9250437 s |
| Idle hour | 99.832557% | 71,919 / 72,042 | 99.829266% | 2.0555356 s |
| Loaded hour | 99.591798% | 71,793 / 72,082 | 99.599068% | 3.9956698 s |

The 20 Hz events are generated application targets on the original timelines. They add no station observations. Of 162,210 offered IDs, 160,966 received a label. All 1,244 other IDs had explicit dispositions. Peak occupancy was 10 of 16. There were zero overflow drops. Both hours met the retrospective time and event targets. The three shorter inputs missed both. No pooling for qualification.

## B4 • ARM64 queue workload

One native timing block used all six permutations of three workloads, 24,000 offered events per batch, 432,000 total. Each batch represents 120 s. An untimed reference checks outcomes, order and checksum. Timing includes queue dispatch, signed projection and result accounting. It excludes parsing, formatted output, compilation and time spent waiting for real events. The median is over six independently timed batches per workload.

| Workload | Slots / peak | Labeled / accepted per batch | Drops per batch | Median compute time | Median labels per second |
|---|---:|---:|---:|---:|---:|
| Steady 200 Hz | 128 / 100 | 23,899 / 24,000 | 0 | 10.30975 ms | 2,318,543 |
| Exactly full | 100 / 100 | 23,899 / 24,000 | 0 | 10.01515 ms | 2,386,296 |
| Bursts and recovery | 100 / 100 | 13,800 / 14,000 | 10,000 | 6.02360 ms | 2,292,337 |

The burst case offered 200 simultaneous events per second for 100 s, then 200 evenly spaced events per second for 20 s. The last rejection was ID 20,000. The first subsequently credited ID was 20,001. The shorter processing time includes cheap overflow refusals. Compare credited rates separately from offered rates.

The checked 64-bit layout has 872 bytes of rolling state and 16 bytes per event slot. That is 1,128 bytes with 16 slots, 2,472 with 100 and 2,920 with 128. These are structural sizes. They exclude allocation overhead, stack, output sink, original inputs and the separate certificate and audit tooling. The [benchmark](../verification/throughput22.py) establishes local batch capacity. It cannot establish real-time scheduling or a worst-case delivery guarantee.

## B5 • How much can a shared source validate?

Withhold every fifth eligible position by original event index in five folds, retaining revocations. Fit on the remainder. For each hidden observation, require coverage for every possible target tick in its own original bracket. Check the entire one-count TSF bin for containment. A disjoint result requires incompatibility at every possible position. The calculation is a same-source consistency check.

| Omission scheme | Fully contained | Partial or mixed overlap | Disjoint | Incomplete | Testable |
|---|---:|---:|---:|---:|---:|
| Interleaved | 6,974 | 310 | 0 | 618 | 7,284 / 7,902 |
| Contiguous 30 s blocks | 236 | 8 | 0 | 7,658 | 244 / 7,902 |

The [follow-up test](SENSITIVITY-B14.22B.md) addresses detection sensitivity. None of the 7,284 testable interleaved records had a later eligible anchor. The 500 ms reporting lag still required extrapolation in these cases. A deliberate +10 ms shift of the withheld word yielded disjointness in all 7,284 testable cases. Smaller shifts tell a different story.

| Magnitude applied only to the withheld TSF word | Negative shift disjoint | Positive shift disjoint |
|---|---:|---:|
| 100 µs | 0 | 0 |
| 250 µs | 0 | 0 |
| 500 µs | 6,134 | 155 |
| 750 µs | 6,968 | 7,136 |
| 1,000 µs | 7,267 | 7,283 |

The interleaved test reached permanent disjointness for at least 95% of testable observations at +664 µs and −718 µs. Even disjointness for every testable observation could cover only 92.18% of all omissions because 618 were incomplete. The block thresholds, +636 and −618 µs, describe only the 244 testable cases. All shifts are synthetic.

Shifting both retained and omitted station words by +1,000 µs moved the corresponding projected intervals together. Every classification stayed unchanged. The directionality above can reflect rate and bracket geometry, and does not identify a physical bias. Same-source agreement cannot establish absolute station placement.

## Decision

Retain the rate intersection as a candidate for **buffered events**. The next qualification question requires independent same-event references and actual completion deadlines. The [frozen future protocol](PROTOCOL-B14.22B.md) separates six untouched hours, full denominators, reference quality and the 20 Hz application workload. It grants no permission to collect them. The assumptions about source identity, placement, clock behavior and revocation timing remain open. No change to the operating clock, AP synchronization or UTC qualification follows.
