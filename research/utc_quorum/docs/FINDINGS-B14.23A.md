# B14.23A • Conditional application transactions

[Plan](EXPERIMENT-B14.23.md) · [Native sink](../verification/commit23.cpp) · [Generated scripts](../verification/commit23.py) · [Independent replay](../clock_observer/commit23.py) · [Commands](REPLAY-B14.23.md)

**The sink retained zero obsolete mutations after an applied withdrawal. It retained two while the withdrawal was waiting for the lock.** The distinction matters for any application promising cancellation from the instant someone asks for it. Keep this mechanism experimental. It orders one reversible update with the application of a notice.

## A1 • What actually changes

The fixture owns a private integer accumulator, a commit count and consumed flags. A successful write adds 41 plus the request number. This generated value makes each effect auditable. It stands in for an earlier validated action. No clock is read from a device or set. The prior clock estimator is outside this measurement.

A ticket binds the source instance, frame number, era, original Q, cutoff, request, deadline and action. Its usable life ends at the earliest of frame cutoff, Q + 500 ms, 900 ms trial horizon and request deadline. Queued work keeps its original limits. A refused enqueue also consumes that request ID for the incarnation, preventing a retry from obtaining a later deadline. Slots are bounded and never recycled during a script. A fresh incarnation may reuse the numeric IDs without authorizing an old ticket.

One mutex serializes the notice, frame and sink. The worker samples time after acquisition, checks the ticket, stages the accumulator, count and consumption marker, then samples time again. It restores the previous values before unlocking if the closing sample plus one 100 ns tick reaches the limit. The successful operation takes effect at the guarded write, conditional on that final test. First possible visibility to another locker falls between the pre-unlock and reply marks. A delayed caller can observe an answer later still.

## A2–A3 • Failure controls

- An intentionally separated check, revoke and write retained a stale update. The guarded path refused a ticket after revocation. Equal values in different frames did not authorize replacement. Sealed eras stayed closed under replay. The script exercised explicit authority loss, a hidden change, a restart and an old notification sent to a new incarnation.
- A paused lock acquisition consumed the original lifetime. The exact-deadline check refused, the one-tick guard rolled back and the two-tick positive control succeeded. A delayed private update crossed its deadline and rolled back. A distinct valid write returned late in simulation.
- The producer worker actually returned and was joined before consumption in the timed fixture. It left an original Q of zero, a 680 ms frame cutoff and a 500 ms lease. Its return alone did not imply withdrawal. This is a controlled worker exit in one process.
- An independent sequential replay checked each operation and state after sorting by serialized order. The model allows one tick of cross-thread sampling ambiguity. A second pass over the measured data found no inversion between consecutive critical sections and no earlier invocation starting after a later reply. A failed try-lock is a recorded attempt, which can fail spuriously. The forced waiting trials also used an explicit rendezvous.

## A4 • Measured on this ARM64 host

Eight 512-request trials used solo, pressure, delayed notice and blocked notice, then the reverse order. Each request started 200 µs after the previous one, with a take scheduled at +60 µs and a deadline of +110 µs. The first request was due at 5 ms. The queue is keyed by ticket, so a failed put can leave the corresponding take without work. All 4,096 takes are counted.

| Workload | Retained | Expired at check | Rolled back | No queued ticket | Authority refused at take |
|---|---:|---:|---:|---:|---:|
| Solo | 1,019 | 2 | 0 | 3 | 0 |
| Pressure | 863 | 64 | 32 | 65 | 0 |
| Notice 5 ms after change | 512 | 0 | 0 | 510 | 2 |
| Notice forced to wait | 513 | 0 | 0 | 511 | 0 |
| Total | 2,907 | 66 | 32 | 1,089 | 2 |

Pressure included a 300 µs lock hold every 16 requests and a 100 µs pause inside every 32nd selected write. The 32 crossings were all undone. With 2,907 retained transactions, the measured interval from completed check to the post-write counter sample was 0.1 µs median, 0.2 µs p95 and 3.9 µs maximum. These include instrumentation at 0.1 µs resolution. Across **all** 4,096 take calls, invocation to reply was 0.7 µs p95, 280.0 µs p99 and 487.7 µs maximum. No retained transaction returned at or after its deadline in the timed runs.

The delayed cases placed the hidden change at 51.2 ms and requested withdrawal at 56.2 ms. Both retained 25 effects after the hidden change. The blocked cases deliberately started the withdrawal after validation and before the write. The notifier waited 2.5 and 2.4 µs from invocation to acquisition. Both writes preceded the serialized withdrawal. Counting these as post-withdrawal successes would conflate requesting the operation with applying it.

## A5 • Decision

Keep the original deadline check, rollback and serialization for a reversible local effect. If the promise starts at notice invocation, the current protocol is insufficient. Test an independently published pending signal, the race between the final signal read and mutation, timeout and starvation with both writer and consumer activity. Treat a missing notice separately. No lock or signal provides knowledge of an unreported change.

The test does not establish crash persistence, an independent notification channel, a physical time bound, exactly-once external I/O or qualification of irreversible actions. The [paced study](FINDINGS-B14.23B.md) addresses a different application promise.
