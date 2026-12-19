# B14.8B • Notification, decision and return timing

19 December 2026 · [Frozen protocol](EXPERIMENT-B14.8B.md) · [Runbook](NOTIFICATION-B14.8B.md) · [B14.7 results](FINDINGS-B14.7.md)

**Keep both blocked designs for investigation.** Neither reached the prespecified 100 µs quiet p95 through return. The condition-variable path had the lower pooled p95 at 137.7 µs. The Windows event path measured 176.0 µs but was faster in seven of twelve rounds. Neither won the required nine rounds. The separate inline control used an already-signaled event with no second thread. Its 19.4 µs quiet p95 is a useful comparison, not an achievable worker wake guarantee.

## Experiment

The ARM64 executable reused the B14.7 owner and its complete generated eight-event operations. Stream hands them off individually. Condition and Event provide a complete copied batch to an enrolled consumer and require a matching acknowledgment. Preposted signals and consumes an auto-reset event locally, then evaluates the same owner. Batch availability was assumed. Waiting for a real group to be assembled would be additional work.

All four paths ran in each of twelve rounds per profile in a balanced order. Each occupied each position three times. The active run was followed by 200 ms absolute deadlines within each quiet block. The workload included 20,400 scored operations and 576 warmups. No scheduled slot was skipped. The 10 MHz host counter and nanosecond representation are separate properties. The machine was in normal use. Other analysis in the shared workspace may have contributed to timing variation. No attempt was made to control power, scheduling, CPU placement or the Windows timer period.

## Dispatch to return

All figures below are microseconds from the producer's actual dispatch, excluding producer lateness. Quantiles use integer nearest rank. The quiet p95 is the 285th ordered observation of 300 per arm. Results are descriptive measurements from a single local campaign.

| Profile and path | Count | Median | p95 | p99 | Maximum | Over 100 µs | Over 2 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Active stream | 4,800 | 5.2 | 9.8 | 13.0 | 49.2 | 0 | 0 |
| Active condition | 4,800 | 2.0 | 7.1 | 9.7 | 57.8 | 0 | 0 |
| Active event | 4,800 | 5.6 | 9.3 | 13.8 | 180.6 | 1 | 0 |
| Active preposted | 4,800 | 0.5 | 0.6 | 0.7 | 6.1 | 0 | 0 |
| Quiet stream | 300 | 42.2 | 162.8 | 460.3 | 952.6 | 31 | 0 |
| Quiet condition | 300 | 25.6 | 137.7 | 326.3 | 716.6 | 23 | 0 |
| Quiet event | 300 | 35.9 | 176.0 | 315.7 | 515.4 | 33 | 0 |
| Quiet preposted | 300 | 4.9 | 19.4 | 56.6 | 139.5 | 1 | 0 |

The event path had a smaller quiet maximum and p99 than the condition path. Their rankings change with the statistic used. The protocol fixes quiet p95 through return as primary. The preposted path is excluded from that selection. None of the four paths kept every quiet return within 100 µs. All 20,400 measured returns fit 2 ms from dispatch.

## Where the 100 µs budget ran out

Use the first boundary at which a given operation exceeded 100 µs. Each late return is counted once. The work column begins at first handling. In stream it also includes possible waiting for additional records. The last column counts operations that crossed only while returning a completed decision.

| Quiet path | First handling p95 | Through decision p95 | Return p95 | First handling late | First late during work | First late during return |
|---|---:|---:|---:|---:|---:|---:|
| Stream | 51.2 | 144.2 | 162.8 | 8 | 15 | 8 |
| Condition | 88.3 | 89.4 | 137.7 | 12 | 0 | 11 |
| Event | 124.8 | 125.9 | 176.0 | 19 | 0 | 14 |
| Preposted | 15.0 | 19.3 | 19.4 | 1 | 0 | 0 |

For the condition arm the decision was complete within 100 µs in **288 of 300** operations. Only **277 of 300** were back at the producer within that limit. For event the equivalent counts were 281 and 267. No operation on either blocked batch path first crossed the threshold inside the decision work. Once handling began, that work took 1.7 µs p95 with condition and 1.4 µs with event. This is a reason to investigate validated consumption on the worker side while retaining all ownership and expiry checks.

### Signal call versus consumer observation

The sender bracketed the notification call under the mailbox mutex. Subtract the later call mark from first handling for a lower elapsed estimate and the earlier mark for an upper one. The quantiles of those endpoints delimit a caller-side interval. Synchronization and lock reacquisition are included. Neither arm measures the internal Windows wake instant.

| Quiet path | Preparation p95 | Signal call p95 | Lower signal-to-first p95 | Upper signal-to-first p95 | Decision work p95 | Return leg p95 |
|---|---:|---:|---:|---:|---:|---:|
| Condition | 3.7 | 1.2 | 58.7 | 59.6 | 1.7 | 38.0 |
| Event | 2.9 | 28.6 | 60.2 | 122.6 | 1.4 | 66.6 |
| Preposted | 1.5 | 3.2 | 0.8 | 4.2 | 1.3 | 0.1 |

The larger signal-call bracket makes the event result much less precise. Do not add the columns. They are different order statistics. On the slowest condition row, first handling occurred at 705.5 µs, the decision at 707.1 µs and the return at 716.6 µs. On the slowest event row, the corresponding values were 507.7, 508.9 and 515.4 µs. The single preposted miss had already consumed 136.1 µs before signaling. It cannot be ascribed to a blocked consumer.

## Producer timing was separate

All values in this table are milliseconds beyond the requested target. Intentional waiting up to the target is excluded. The handoff begins at actual dispatch. The experiment targets absolute slot times within each block and therefore differs from the B14.7 relative wait following each prior return.

| Quiet path | Dispatch median | Dispatch p95 | Target to return p95 | Target to return max | Target to return over 2 ms |
|---|---:|---:|---:|---:|---:|
| Stream | 8.1904 | 15.2674 | 15.2972 | 16.5351 | 280 |
| Condition | 8.2230 | 15.5662 | 15.5887 | 16.5828 | 278 |
| Event | 8.7816 | 14.9683 | 15.0352 | 21.2910 | 271 |
| Preposted | 7.9266 | 15.5819 | 15.5862 | 26.1734 | 275 |

Even the local preposted path retained a 15.5862 ms target-to-return p95. Its worst target-to-return row included 26.1656 ms before dispatch and just 7.8 µs afterward. Handing work to another primitive after dispatch cannot recover the earlier scheduling delay. A real hardware source that notifies independently of a sleeping measurement thread could have a different timing path. No such source was exercised.

## Integrity and conclusion

The four Windows paths agreed with the exact reference on 4,312 generated traces, the same 4,312 traces under the archive restriction and 7,920 historical groups. The original ledger remains 7,902 screened associations without the required proof, four late and 14 unassigned. All remain ineligible. The 54 later companion arrivals and B14.6B's service counts were preserved. Changing the notification path supplies no new evidence of physical source identity. Earlier B14.7 controls and historical output were reproduced byte for byte.

The next discriminating software test is to timestamp actual validated use on the consuming thread and compare it with an acknowledged return to the producer. Require immutable ownership, current health and publication generation, expiry at actual use, and bounded cancellation and loss handling. The producer deadline experiment should remain a separate variable. The [B14.6A hardware evidence requirements](IDENTITY-B14.6A.md) and the [B14.6B observation gap limits](FINDINGS-B14.6B.md) remain open. No acquisition, system-clock, publication or qualification setting changed.
