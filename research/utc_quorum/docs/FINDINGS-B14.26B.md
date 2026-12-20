# B14.26B • One scan at dispatch and the first free queue slot

[Plan](EXPERIMENT-B14.26.md) · [Design](DESIGN-B14.26.md) · [Native worker](../verification/scan26.cpp) · [Independent checker](../clock_observer/scan26.py) · [Recovery reader](../verification/recovery26.py) · [Reproduction](REPLAY-B14.26.md)

**A single scan at dispatch delivered nine more positions than READY across this one set of separate paced trials.** It retained the same evidence cutoff and delivery deadline, and no DISPATCH trial delivered fewer positions than its matched READY trial. The trial timing histories differ. On DISPATCH's own marks, the changed evidence selection made one additional position eligible and narrowed 13 already eligible intervals. Keep READY as the measured application baseline while checking whether that one direct gain persists across controlled timing histories.

## Worker and admission rule

Each policy freezes represented receipts and withdrawals at C = x + 480 ms. READY uses nominal positive observations validated by C. DISPATCH performs exactly one scan and can add nominal observations validated by the earlier of that scan and H = x + 490 ms. D = x + 500 ms is the hard deadline. The worker cannot read an unavailable observation's timestamp word. The earlier 25 ms modeled validation, three-second retirement, reset, epoch, ±200 ppm projection, 25 µs jump and strict interval-width rules remain conditional inputs.

The native P26 output echoes paced mode, policy, cost, stall and roster. The independent Python checker reconstructs each mask, exact integer-picosecond interval, queue operation and completion. A delayed nominal contradiction vetoes retrospective credit. Every scheduled event stays in the denominator. A result exactly at D fails the strict completion test.

## Elapsed Windows ARM64 results

The 36 programs replayed original station input schedules at 1× in one sequential local session. There were 18 matched pairs. The four long programs each had 1,200 positions. The 32 short programs each had 120. Each policy therefore faced 4,320 scheduled positions. The short pairs reverse policy order on the same source segment. Background host activity was uncontrolled.

| Workload | Scheduled per policy | READY | DISPATCH |
|---|---:|---:|---:|
| Two one-minute sections | 2,400 | 2,397 | 2,400 |
| Narrow ±250 µs, two pairs per source | 480 | 416 | 418 |
| New positives delayed 100 ms | 480 | 477 | 480 |
| Alternate positives delayed 300 ms | 480 | 478 | 478 |
| 600 ms output stalls | 480 | 428 | 429 |
| **Descriptive total** | **4,320** | **4,196** | **4,205** |

All four one-minute programs met the earlier 99.5% criterion of at least 1,194 timely compatible results. READY had one late result in the idle section and two in the loaded section. DISPATCH delivered 1,200 of 1,200 in each. This evaluates the selected one-minute excerpts. It cannot establish uninterrupted one-hour delivery.

Across the 18 pairs, nine positions were delivered by DISPATCH alone and zero by READY alone. Eight of the nine changed under separate execution marks despite unchanged width eligibility on DISPATCH's own marks. One narrow idle position gained width eligibility and conditional delivery when both policies were scored against the identical DISPATCH receipt, scan, queue and completion history. Holding those marks fixed also showed 13 narrower intervals, all in the long sections. That arithmetic comparison excludes any change in computation time under the alternative policy.

The eight timed gains with unchanged eligibility include three READY latenesses in the long sections, three in the sustained loaded sections, one narrow idle lateness and one loaded stall overflow. They do not establish a causal service advantage of DISPATCH. The native controls do show a generated benefit when a positive finishes validation exactly at H and the single scan occurs there. A validation one tick after H remains ineligible even if the worker wakes later. A 30 ms generated oversleep produced an eligible interval but no timely delivery.

## Position 53 after the output stall

The recovery reader independently audited all 30 prior B14.25 transcripts and all 36 new P26 transcripts against their reservations, then inspected the six old and eight new stall programs. Every one followed the intended queue history. Position 41 was served, positions 42–45 filled four waiting places and positions 46–52 were rejected. The first possible new slot depended on whether the position-42 dequeue occurred before the position-53 push. Exact timestamp ties use operation sequence.

| Stall cohort | Position 53 accepted and timely | Position 53 dropped |
|---|---:|---:|
| Original six programs | 3 | 3 |
| New eight programs | 1 | 7 |

The original idle READY and HYBRID runs straddled this threshold by +8.9 µs and −23.7 µs. The original loaded READY and HYBRID margins were +7.1 µs and −15.0396 ms. In the new loaded first pair, DISPATCH's margin was +12.8 µs and READY's was −15.1842 ms. Their selected intervals at position 53 were identical. A signed positive margin means the dequeue preceded the push. The recovery output separates dispatch lateness, scan, computation and enqueue from the consumer's delay and verifies that these terms sum to the observed margin. The first acceptance after overflow and the first timely valid delivery both occurred at position 53 when the slot opened, or at 54 when it did not.

The 18 virtual queue controls held the producer push fixed while testing 550, 600 and 650 ms sink service, one-tick offsets and both operation orders at equality. Those controls establish the boundary in the modeled FIFO. They are separate from the Windows trial observations. The queue crossing helps explain particular delivery outcomes. It cannot establish that one policy consistently causes a shorter or longer consumer delay.

## Decision

Retain READY as the baseline for the tested buffered application. DISPATCH is a viable next candidate because it changed the interval monotonically under identical receipts, earned one direct conditional credit and showed no observed matched regression here. A larger result would need repeated and independently witnessed validation-completion histories, an accounted processing-cost comparison and controlled queue recovery. Both clock accuracy and the validity of underlying radio capture remain separate questions.
