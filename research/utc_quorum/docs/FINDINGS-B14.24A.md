# B14.24A • When withdrawal can still cancel a private write

[Plan](EXPERIMENT-B14.24.md) · [Native fixture](../verification/intent24.cpp) · [Sequential checker](../clock_observer/intent24.py) · [Trials](../verification/intent24.py) · [Reproduction](REPLAY-B14.24.md)

**Two forced writes survived in the control and both rolled back when the consumer honored pending intent.** In all four cases the notifier had published its withdrawal while waiting for the application lock. The minimum time remaining at the closing sample was 48.5 µs. Deadline expiry cannot account for these decisions.

## A1 • Authority before the mutex

B14.23A ordered the application of a withdrawal and the application write under one mutex. The notifier could already be waiting while a consumer retained an update. The new notifier publishes the withdrawal on a separate sequentially consistent atomic word before trying to acquire that mutex. A monotone withdrawal token seals its era. A terminal token of 65,535 marks known loss until a new incarnation. An old owner's message cannot revoke the new owner.

The word contains an operation ordinal in its high 32 bits, the owner in the next 16 and the withdrawal watermark in the low 16. Each observation is itself an atomic read-modify-write, so two operations with identical host counter readings still have an explicit order. Bounds on the script length and token values keep each field within range. This is an instrumented protocol. Both arms pay for these operations. Only the guarded consumer acts on the pending watermark.

## A2 • Decision, expiry and visibility

The transaction still owns a private accumulator, count and consumed flag. It checks incarnation, immutable frame, era grant, request identity and time under the mutex. If permitted, it writes the staged state and observes intent again. Retention requires that the final observation allow the action and the following clock sample plus 100 ns fall strictly before the earliest original deadline. That deadline remains the minimum of frame cutoff, original Q plus 500 ms, request deadline and trial horizon. The consumer restores all staged fields on failure while holding the mutex. A refused enqueue consumes the request ID for that owner.

For a retained action the final atomic observation is the decision point, conditional on the closing time check. A withdrawal published before that observation can block the action even before lock acquisition. A withdrawal can also arrive **after** the observation but before unlock or reply. A request to withdraw can precede publication. Neither of these earlier or later client-visible boundaries defines cancellation here. First visibility to another locker lies between the pre-unlock and reply marks.

## A3 • Controlled interleavings

| Publication placement | Guarded attempt | Control |
|---|---|---|
| Before first observation | Refused as pending | Retained |
| After validation, before the write | Rolled back | Retained |
| After write, before final observation | Rolled back | Retained |
| After final observation, before closing sample | Retained if timely | Retained if timely |
| After closing sample | Retained if timely | Retained if timely |

The generated scripts also exercise combined expiry and cancellation, restart, replayed, stale and out-of-order signals, explicit loss, missing notice, duplicate requests and producer exit. At 200 ns remaining a matching signal alone undid the action. At 100 ns remaining, at equality and 100 ns after expiry both checks rejected it. Grant and frame validity is assessed when applied. The fixture does not establish restart-safe transport or rejection of every grant issued in advance for a future owner.

## A4 • ARM64 measurements

Each workload ran with the guard off and on, followed by the reverse sequence. All 24 trials used 512 requests at 200 µs spacing, starting at 5 ms. The take was due 60 µs after enqueue was scheduled and its deadline was 110 µs after that scheduled enqueue. Each row contains 1,024 attempts per arm. The producer returned before the concurrent workers began in the exit and concurrency trials. A hidden change is an audit annotation unavailable to the consumer.

| Workload | Retained with guard off | Retained with guard on | What was exercised |
|---|---:|---:|---|
| Solo | 1,017 | 1,014 | Same-thread publication and actions |
| Producer exit | 1,023 | 1,021 | Retained state after worker return |
| Delayed notification | 509 | 512 | Hidden change at 51.2 ms, notice due at 56.2 ms |
| Blocked notification | 511 | 508 | Forced publication after validation |
| Consumer pressure | 958 | 958 | Every sixteenth take holds the lock an additional 100 µs |
| Notifier pressure | 892 | 894 | Every sixteenth notice holds the lock an additional 300 µs |
| **All** | **4,910** | **4,907** | **6,144 attempts per arm** |

Guard off retained two actions with applicable pending intent. Guard on retained zero. In each of the four forced cases a write actually occurred, the first observation was ordinal 1,033, withdrawal publication 1,034 and final observation 1,035. No forced write failed expiry. Throughput differences across separately scheduled trials do not isolate the effect of the guard.

Under pressure, 64 staged writes per arm crossed their deadline and rolled back. The designed 100 µs pause alone exceeds the nominal 50 µs left at the take. Across all attempts the invocation-to-response p95 was 0.9 µs in each arm, p99 was 276.8 µs off and 275.4 µs on, with maxima 350.3 and 313.6 µs. For retained actions, the p95 from completed validation to the closing time sample was 0.3 µs in each arm. The 100 ns sampling resolution matters at this scale.

Under consumer pressure the longest observed notifier wait from invocation to lock was 154.3 µs. Under notifier pressure the largest gaps between consumer completions were 410.0 µs off and 373.0 µs on. The progress calculation includes idle time and trial edges. A failed try-lock can be spurious. All scheduled operations reached a disposition. This finite stress test cannot prove starvation freedom. Neither latency nor throughput describes an uninstrumented implementation.

## Reduced ordering check

As a separate follow-up to the observed races, [orders24](../verification/orders24.py) enumerates every merge of one transaction, one withdrawal and one effective expiry. It preserves order within each lane. Application of the withdrawal cannot occur while the transaction holds the mutex. The transaction lane orders lock, first observation, tentative write, final observation, closing time sample, unlock, reply and hypothetical later use. The withdrawal lane orders invocation, publication and application. Expiry before the closing sample includes equality and the one-tick guard. A refused operation leaves its unused positions in the schedule.

The independent insertion test found the same 1,320 sequences. The control kept 628 actions, including 150 with publication already before the final observation. The guarded model kept 478, with zero such violations. Among those, 450 schedules allow a later unguarded use after revocation or expiry. These are counts of orderings, not estimated probabilities. One witness is an honest reply followed by withdrawal publication, application and only then external use. The example shows why a second consumer must enforce its own contract.

The enumeration models a single matching withdrawal, no process failure and one effective time boundary. It checks the decision rule. It does not verify a hardware memory model, the complete native program or a real external device.

## A5 • What remains

The two delayed-notice trials per arm each retained 25 actions after the unreported transition. Publishing cancellation earlier in software cannot expose an unknown transition. A second audit checked 28,748 operations and 57,512 atomic marks including publication order, consumed state and accumulated values. It found no stale guarded retention in the recorded scripts.

The local result is useful for a reversible private operation. A consumer handing work to a second owner needs a separate consumption decision. Test cancellation between the first decision and that second commit, including a lost receiver, duplicate request and restart. No guarantee is made for a crash, real irreversible effect, transport authentication, physical freshness, Wi-Fi hardware, AP or UTC.
