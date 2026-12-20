# B14.25A • Permission at the second consumer

[Plan](EXPERIMENT-B14.25.md) · [Design](DESIGN-B14.25.md) · [Native receiver](../verification/receiver25.cpp) · [Auditor](../clock_observer/receiver25.py) · [Reproduction](REPLAY-B14.25.md)

**The receiver's own decision eliminated 1,280 deliberately obsolete actions across 3,456 offers in the guarded arm.** Every action retained by that arm was valid at the tested decision boundary under the local model. This still permits an unreported source change and withdrawal after the final observation.

## What the receiver tested

An earlier owner validates a generated timestamp and enqueues an immutable ticket. After acknowledgment, a second thread dequeues the work and conditionally updates an in-memory sum. The producer never performs that final effect. All arms reject altered identity, changed interval or deadline, and duplicates. The control trusts the earlier time and authority decision. The guard also checks the current receiver and source, frame, era, known loss and published withdrawal, original expiry and a 100 ns guard. A notice during the private write undoes it before release. The clock bracket and state update are bound to that effect. Worker creation is inside the measured acknowledgment-to-reply interval.

## Measured outcomes

Four blocks used 64 repeats each, in control, guard, guard, control order. All 6,912 attempted deliveries have a disposition. The scenarios have fixed multiplicity and intentionally exercise hazards. The table gives counts, not an estimate of failures in a production workload.

| Scenario | Earlier decision only | Receiver recheck |
|---|---:|---:|
| Offers per arm | 3,456 | 3,456 |
| Reached receiver | 2,944 | 2,944 |
| Retained private effects | 2,432 | 1,152 |
| Known obsolete effects retained | 1,280 | 0 |
| Duplicate refusals | 256 | 256 |
| Changed interval or deadline refused | 256 | 256 |
| Overflow, unavailable or too wide | 512 | 512 |
| Rolled back during private write | 0 | 256 |

The rolled-back actions are included in the receiver dispositions. Of the 1,280 obsolete controls, 256 crossed or had already passed their time limit, 512 used an old receiver, source, frame or era, 128 followed known loss and 384 followed published withdrawal. The matching guarded cases all refused or rolled back. The stale-grant test issues a second atomic probe of the sealed token. The independent transcript reader explicitly accounts for that ordinal.

Both arms retained 128 writes in the hidden-change scenario. They also retained 128 when publication came after the final atomic observation. A timeout cannot establish that a change did not occur. Stopping an operation after its private decision requires participation by the eventual owner.

Across the guarded records, the median time from acknowledgment to the receiver's take mark was 32.0 µs, with a 1,000.8 µs p95 including the deliberately delayed receiver. For the 1,152 retained guarded effects, the median from first observation to closing sample was 0.2 µs, p95 0.5 µs and maximum 7.8 µs. This comparison excludes rejected writes and is conditional on the test workload. It does not measure an externally observable effect.

## Independent order model

The [model](../verification/orders25.py) and a separate construction by gap insertion identified 5,220 legal orderings. In 3,077 the first decision succeeded. The unchecked consumer would act on 2,627 obsolete decisions. The guarded model retained 450 and no obsolete decisions. Among the retained orderings, 228 permit withdrawal after the second decision but before the second unlock. These counts describe the reduced model, not probabilities.

One witness is a successful first reply, followed by withdrawal invocation, publication and application before the second owner locks. The control executes. The guarded consumer refuses. Another is publication after the second final observation but before unlock. That action remains permitted under the chosen guarantee.

## Post-study checks

The original checker could accept a fictitious 2 ms sender expiry in a virtual
equality trial, a queue time moving backward or a take 100 ns before acknowledgment.
It also applied the early withdrawal test only to admitted offers. The revised
checker verifies the producer clock before a refusal, all 24 virtual outcomes
in each arm and the worker's own sequence. It rejects negative residence times.
Only the first transfer may use the one-tick cross-thread allowance relative
to handoff. Each accepted take still has to follow its acknowledgment.

An offer can see a full queue before its final acknowledgment crosses the
deadline. The initial sample is absent from the trace. Overflow remains
possible only if the previous acknowledgment still allowed admission.
The timed fixture always used the request deadline as the earliest limit.
A separate build of the same Ticket definition tests nine combinations
where the request, frame or Q plus 500 ms wins or ties. This adds functional
coverage without changing the measured native program.

## Limits

The receiver restart changes a generation while the shared consumed-request set remains in memory. No operating-system process was killed. There is no test of durable duplicate suppression, a remote transport, cryptographic identity, an external actuator or a crash between mutation and rollback. No clock, hardware, network or service setting was changed.
