# B14.20A • What the application can consume

[Protocol](EXPERIMENT-B14.20.md) · [One-tick check](ORDERING-B14.20A.md) · [Reproduce](REPLAY-B14.20.md) · [Physical evidence](FINDINGS-B14.20B.md)

**Keep both implementations experimental.** Both served 7,185 of 7,200 reader deadlines in steady generated time. Neither reached 99.5% on both compressed hours. Publication timing relative to each reader mattered much more than the four observed busy returns in those hours. The snapshot pool did not earn a switch.

## A1 • Independent operation

One native ARM64 producer processes receipts in order. Three threads request station time on separate fixed schedules. There is no acknowledgement between publications. The producer can revoke or replace a publication even while the reader computes. Each reader skips fully missed opportunities and makes at most one attempt for its current slot. Logs stay in memory until the threads finish. The loops yield or poll near deadlines and can use several cores. This is an active workload.

The two 12 s generated workloads issue nominal observations every 500 ms with 23 ms delivery from bracket center. The readers run every 5 ms. In five additional replays each recorded second corresponds to 5 ms of physical runtime. Each 2 ms reader period represents 400 ms on that historical axis. A fast-forwarded microsecond of work costs 200 µs of replay time. The words idle and loaded describe the original recordings. The local host workload during replay was uncontrolled. No time compression or simulated data can substitute for a live trial.

## A2 • Shared reads and bounded ownership

The [native harness](../verification/stream20.cpp) uses the same early generation change, exact arithmetic and validator in both variants. The [build](../verification/native20.py) pins the older sources and derives the pool version in a temporary directory. A single writer claims a non-current slot before filling it. A reader increments its claim count only if no writer owns the slot, rechecks the active index and checks the generation. It copies out the segment while pinned. One current frame, three possible reader pins and a spare fit in five slots. A failed claim refuses the read. A failed installation ends the trial. Generation numbers cannot wrap or repeat within the bounded run.

Controls keep an old frame pinned across 23 replacements and test supersession, altered cutoff, wrong domain, reuse of equal data, expiry at equality, invalidation during provisional use and recovery. The first release builds varied across temporary directories even with RTTI off. The linker map showed two equivalent unnamed test callbacks exchanging positions. Both now use one named function. Six fresh ARM64 builds produced the same byte sequence, also required on replay. No fairness or worst-case latency claim follows.

## A3 • What a successful action means

Each worker evaluates a private interval at a sampled action tick. It checks the after-mark against the exclusive cutoff and accepts the provisional result only after the board still reports the same generation. No irreversible operation occurs. The returned interval describes that sampled instant. Its validity does not extend to later output or a future action.

The [independent integer checker](../clock_observer/stream20.py) refits the unexpired suffix from original rows. Every one of 144,880 native successes matched its epoch, suffix, cutoff and scaled endpoints. The checker found no definite success after invalidation. But 1,347 successes were already past the next nominal receipt by the after-mark. The producer had not necessarily executed the invalidation yet. These answers lose service credit. A separate guard spans the projected low at action to the high at the after-mark, in mapped ticks.

Across all 14 runs there were 150,460 scheduled slots, 150,221 attempts, 239 missed slots and 143,533 primary credits. [Microsoft's QPC guidance](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps) calls cross-thread differences of one tick ambiguous. All observed marks used the local 100 ns grid. The [additional replay](../verification/ordering20.py) withheld 11 more credits near publication, six shared and five pool, all in the idle hour. The decision held. The table uses this stricter count. The action span is a subset. Neither denominator is the continuous elapsed-time coverage measured in B14.19.

| Workload | Board | Strict credit / scheduled | Share | Full action span | Scheduled to finish p95 | Longest completion gap |
|---|---|---:|---:|---:|---:|---:|
| Generated steady | Shared | 7,185 / 7,200 | 99.7917% | 7,185 | 2.534 µs | 28.3362 ms |
| Generated steady | Pool | 7,185 / 7,200 | 99.7917% | 7,185 | 2.867 µs | 28.3348 ms |
| Generated disturbed | Shared | 4,823 / 7,200 | 66.9861% | 4,823 | 3.234 µs | 2,160.0021 ms |
| Generated disturbed | Pool | 4,823 / 7,200 | 66.9861% | 4,823 | 2.967 µs | 2,160.0028 ms |
| Idle hour at 200× | Shared | 26,775 / 27,016 | 99.1079% | 26,758 | 1.934 µs | 18.6700 ms |
| Idle hour at 200× | Pool | 26,748 / 27,016 | 99.0080% | 26,727 | 2.267 µs | 12.0012 ms |
| Loaded hour at 200× | Shared | 26,890 / 27,031 | 99.4784% | 26,862 | 1.700 µs | 22.0014 ms |
| Loaded hour at 200× | Pool | 26,893 / 27,031 | 99.4895% | 26,867 | 1.667 µs | 22.0010 ms |

Times in the table are physical durations. The nearest-rank p95 includes all attempted slots, including refusals. Missed slots have no recorded latency. Gap is the largest interval between credited completions for a single reader, including both ends of the run. The three shorter archives also stayed in the report. Their strict shared / pool credits were 1,677 / 1,678 of 2,259, 2,182 / 2,184 of 2,259 and 2,240 / 2,239 of 2,265.

## A4 • Preemption and recovery

- In steady time all 15 losses per board occurred before the first publication. Each reader then served every slot. Maximum scheduled-to-finish was 46.667 µs shared and 1,030.667 µs pool. The workload is short and these maxima do not estimate a tail bound.
- One reader paused 550 ms after validation on each disturbed board. Both boards refused that provisional result on replacement. The pause cost 109 completely missed slots each. The other two readers had no missed slots.
- A 1.1 s delay before the fifth invalidation left the old board usable in software. Each board recorded 660 native successes with no nominal credit. The queued updates then ran in order. Seven omitted source slots, a separate revocation, expiry and recovery stayed in the denominator. Both boards recorded 300 revoked, 614 stale and 678 over-width calls. The longest lost streak was 431 slots.
- Across both compressed hours and both boards, 27 more successes were nominally obsolete. This gap between receipt and software awareness is still open. A consumer needing a hard deadline would need an independently valid generation lease or earlier trusted invalidation. Faster reclamation alone cannot provide either.

## A5 • Why the reader phase matters

In the compressed idle hour the third reader accounted for 155 of 165 unpublished returns with shared access and 181 of 193 with the pool. For that reader, 155 and 176 lookup intervals, respectively, intersected the producer's before-invalidation to release interval expanded by one physical tick. The other five pool cases preceded the first nominal receipt. The two idle boards recorded only one and three busy responses.

An exploratory calculation held the producer marks fixed and moved a hypothetical 2 ms reader grid through 2,000 offsets spaced 1 µs apart. For each offset count distinct grid points inside the union of half-open intervals from nominal due time to the in-lock visibility stamp. The idle shared counts ranged from 2 to 207, median 6. The pool ranged from 0 to 231, median 3. The third reader's actual nominal phase gave 161 and 182 such overlaps. This is a schedule diagnostic. Changing the actual threads could change the producer marks. There was no phase selection or rerun for credit.

The pool had three additional credits on the loaded hour but lost 27 on the idle hour after the one-tick screen. Its latency advantage reversed between the two hours. Neither won the predeclared comparison. Next, separate a hard freshness lease from a performance comparison and balance reader phase across repeated blocks. Keep hardware acquisition, the operational application clock and UTC policy unchanged.
