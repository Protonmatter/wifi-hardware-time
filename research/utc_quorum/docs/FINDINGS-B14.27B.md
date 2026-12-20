# B14.27B • Processing cost and the queue boundary

[Plan](EXPERIMENT-B14.27.md) · [Method](DESIGN-B14.27.md) · [Integer model](../clock_observer/frontier27.py) · [Independent reader](../verification/frontier27.py) · [Reproduction](REPLAY-B14.27.md)

**The one direct DISPATCH gain has ample fixed-deadline slack, while some other results and queue crossings are more sensitive.** This analysis reuses the sealed B14.26 P26 marks. It does not run another elapsed trial. The independent parser verifies all 36 traces, 8,640 events, exact selected masks, integer-picosecond endpoints, queue order, deadlines and the original audit before computing a frontier.

## Same-mark selection

On the 4,320 DISPATCH event histories, a READY selection from the same represented Q, validation, scan, push, pop and completion marks would have delivered 4,204 positions. DISPATCH delivered 4,205. It selected additional validated evidence at 17 positions, narrowed 13 already eligible intervals and made one more interval eligible and timely. No interval became wider when both compatible selections were eligible. The original separately paced programs delivered 4,196 READY and 4,205 DISPATCH. The two comparisons answer different questions.

## Recorded processing components

The table uses 100 ns counter ticks converted to microseconds. Each column contains 4,320 events for one policy. A long tail can include scheduling interruptions inside a bracket. The paired difference uses the same original target ID across separate elapsed programs.

| Component | READY median | READY p95 | READY p99 | DISPATCH median | DISPATCH p95 | DISPATCH p99 |
|---|---:|---:|---:|---:|---:|---:|
| Frontier to first scan | 0.9 | 1.3 | 16.9 | 0.9 | 1.2 | 13.7 |
| First scan to computation end | 2.2 | 7.1 | 36.7 | 2.2 | 3.3 | 30.3 |
| Computation end to queue push | 0.5 | 0.9 | 5.0 | 0.5 | 0.8 | 5.5 |

The maximum computation bracket was 857.5 µs READY and 2,195.9 µs DISPATCH. The paired DISPATCH-minus-READY computation difference had a median of 0, p95 of +1.1 µs and p99 of +27.6 µs. Its extremes were −855.6 and +2,193.5 µs. These are observations of different process and scheduler histories. They do not measure a causal added cost of choosing DISPATCH. The parser deliberately rejects a swap with the `ready` column, which records validation completion and would give a nonsensical negative duration.

## Two saved-timeline deadline sensitivities

The full pass-through case applies an added cost `δ` to the saved sink completion. Credit requires `done + δ < D`. A second one-item case uses the saved queue wait `W = pop − push` and fixed sink availability and order. It applies only `max(0, δ − W)` to completion. These are declared sensitivity assumptions. At equality with D, credit is refused.

| Added cost | Full pass-through credits | Saved queue-wait credits | Direct evidence gain still timely |
|---|---:|---:|---:|
| 0 µs | 4,205 | 4,205 | 1 |
| 100 µs | 4,205 | 4,205 | 1 |
| 250 µs | 4,204 | 4,204 | 1 |
| 1,000 µs | 4,204 | 4,204 | 1 |

The first added cost that erases **any** credited DISPATCH result is 203.6 µs under full pass-through or 222.1 µs when that event's saved 18.5 µs queue wait is available to absorb the delay. The one result gained from additional evidence has 7.5901 ms of deadline slack and 52.9 µs of saved queue wait. Its exact erasure thresholds are 7.5901 and 7.6430 ms in the two scenarios. The predeclared grid ends at 1 ms, so these exact thresholds are calculated separately. The earlier loss cancels the aggregate one-credit advantage while the direct evidence gain remains.

The saved queue-wait case assumes that moving one producer push leaves earlier sink availability and FIFO order fixed. A real processing delay can change arrivals, occupancy, sink timing and later events. The two exact scenarios characterize sensitivity of the saved history. They do not bound a real coupled execution without further scheduling evidence.

## First free slot after the stall

The reader re-audited the six B14.25 and eight B14.26 stall programs against their original reservations. All 14 formed the declared position-41 through position-53 queue history. Four observed `push53` after `pop42` and admitted position 53. Ten pushed before the slot opened. Ten of the 14 signed margins lie within ±25 µs, four within ±10 µs, and none is exactly zero.

Under a fixed sink, an added producer delay `p` and sink delay `s` change the signed margin to `M + p − s`. A common delay to both leaves the margin unchanged. For an observed −6.4 µs margin, delaying only the producer by 6.4 µs creates an exact tie. A further 0.1 µs guarantees a free slot. For an observed +7.1 µs margin, delaying only the sink by 7.1 µs creates a tie. A further 0.1 µs guarantees overflow. The generated controls check both operation orders at equality and one tick on either side. These are conditional queue perturbations. They do not predict how the two real threads would react to a changed projection cost.

## Decision

Keep READY as the application baseline. DISPATCH's one direct evidence gain is robust to the predeclared 1 ms fixed-sink penalty, while another credited event is closer to its deadline and many queue crossings are within tens of microseconds. The logged component distributions cannot assign the observed nine separately paced delivery differences to the policy. A policy decision would need paired validation-completion witnesses and an execution design that accounts for both producer and sink changes. This result does not qualify station capture placement or UTC accuracy.
