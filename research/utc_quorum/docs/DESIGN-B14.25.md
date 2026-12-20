# B14.25 • Study design and controls

[Original plan](EXPERIMENT-B14.25.md) · [Receiver implementation](../verification/receiver25.cpp) · [Refinement implementation](../verification/hybrid25.cpp)

## A • Delivery to another owner

The private producer validates an action with a 250 µs radius, hands off a copy through a four-slot FIFO and keeps the original for identity verification. For a request k, the accumulator changes by 41 + k. Synthetic intervals are 498 µs wide inside a strict 499 µs gate. An equality case confirms rejection. Time limits are the original Q plus 500 ms, the original frame cutoff and the original request deadline. A repeated submission uses the original request ID.

A fresh batch has its own source owner, frame, era and receiver. A new receiver generation is modeled without losing the shared consumed-ID set. A separate thread executes each measured batch. The recorded acknowledgment-to-reply interval includes worker creation and dispatch. The sender fills the FIFO before permitting consumption, with a deliberate six-offer burst to force two overflow cases. No real source or device is involved.

Both arms check payload binding, uncertainty and deduplication. The control deliberately trusts the earlier authority and time check. The guarded receiver additionally requires matching source and receiver state, active permission and an unexpired deadline. It samples the atomic cancellation word, stages a reversible private write under its mutex and samples again. A cancellation observed by that final operation or a closing sample plus 100 ns at or beyond expiry forces rollback. The successful decision belongs at the final atomic observation conditional on a passing time bracket. Holding the mutex through rollback keeps that state private.

A synchronized rendezvous forces a publication either after the write but before the last observation, or after that observation but before the closing clock sample. Each atomic mark carries an ordinal and signal bits. A notification can occur between decision and visibility without changing that decision. The hidden-change control is an explicit absent-message thought experiment. Its behavior equals an unchanged authorized source. A real uncontrolled process crash, durable acknowledgment, persisted deduplication, transport integrity and execution outside this fixture remain open.

### Frozen schedule

Use 64 repeats in each block. The order is control, guarded, guarded, control. Each repeat exercises fresh service, withdrawal before consumption, publication during the write and after the final observation, known loss, restart of the receiver, restart of the source, frame replacement, duplicate, overflow, timeout, a crossing inside the write, a changed bound, a renewed deadline, unavailable receiver, hidden change, a replayed grant, width equality, era change and a duplicate spanning a modeled receiver restart. One scenario can contain several offers. Add virtual cases on either side of deadline equality and at the one-tick guard. A late sender can produce a sender refusal. Do not silently count a refused handoff as a cancellation success.

The reduced ordering model places one notice invocation, publication and application in every gap around two ordered critical sections and a single effective expiry. Application cannot occur inside either section. The second sink runs only after the first reply. The model includes scheduled positions that become no-ops if work was refused. Counts therefore have no frequency interpretation.

## B • A worker with a refinement budget

The underlying model remains [B14.24](READINESS-B14.24B.md). The target is the station clock at x. An original event due at D=x+500 ms is refused if D is at or beyond the session end. Warm history contains the original receipts strictly before the first event. C=x+480 ms is the common boundary on represented source facts. Both positive constraints and revocations keep their original generation and three-second expiry semantics. A station constraint is nominally usable only if Q + 25 ms < C. Additional delay changes positive readiness without altering withdrawal order.

A positive becomes usable at the first 100 ns tick after the effective replay receipt plus the modeled 25 ms and any injected cost. Applying the same cutoff to all positive validation times would reproduce READY. Instead, HYBRID admits nominal positives that have become ready by dispatch, capped at H=x+490 ms. When a coherent interval meets the requested radius it stops immediately. Otherwise, with an unverified or wide interval and a pending positive, it waits for an emulated completion or H, whichever comes first. The simulation knows the completion time so it can schedule the wake. The policy never reads the unready word in order to estimate its potential improvement.

If the timer wakes late, the observation mask is still capped at H. The 10 ms limit is a selection boundary, not a limit on scheduling delay. Exact completion at D is a tie with zero service credit. No change to timer resolution, priority or affinity is made. The worker does not claim freshness with respect to a new withdrawal after C. The separate output worker has four waiting places and one in service. Rejected arrivals remain in the denominator.

### Checks and interpretation

At any one cutoff, for a common receipt history, the nominal WAIT constraint set contains the HYBRID mask, which contains READY. The interval inclusion is reversed when all three have compatible evidence. These relationships need not hold between separately paced runs with distinct receipt marks. The audit rebuilds every eligible set from the supplied original schedule, checks exact endpoints in integer picoseconds, inspects each wake and verifies delivery order and occupancy. It withholds credit if an apparently eligible answer excluded a nominal contradiction. That check is retrospective. It does not imply that a real application can predict a delayed contradiction.

The virtual sweep uses three radii, one unperturbed schedule and seven nonzero costs with three strides. Sources are a generated reset/gap test and two 600-position midpoint excerpts. Generated source length is 120 positions. Each of the three policies is evaluated separately. Warm history is unperturbed. After the start the first timely positive and then every stride-th timely positive receive the added delay. All virtual times remain simulated. The full timed workloads are specified separately in the [plan](EXPERIMENT-B14.25.md).
