# B14.24 • Pending cancellation and selecting validated observations

20 December 2026, New York · [Starting revision](https://github.com/Protonmatter/wifi-hardware-time/commit/c754e7714186736032e717615a0852dea91241b9) · [Prior transaction](FINDINGS-B14.23A.md) · [Prior delivery](FINDINGS-B14.23B.md) · [Original rule](PROTOCOL-B14.22B.md)

## Decisions before implementation

All seven prior reports reproduced from the original ledgers, sources and replay controls. The three Astra 6.3 High design reviews addressed intent ordering, native selection and independent replay. The continuing Mythos 5.2 High discussion challenged weak memory ordering, readiness assumed from a nominal delay, conditioning on a successful delivery and hiding a contradiction by omitting evidence. Preserve failures, denominators and separate populations. Freeze this plan before adding code.

A asks what withdrawal can prevent before the notifier gets the transaction lock. B asks if a consumer can discard a pending positive constraint and avoid the second serialized wait. Develop the tracks in parallel. Run official measurements one block at a time. Low host risk, material inferential risk. These are research fixtures, outside the operational clock and UTC quorum. Use standard-user C++17 and Python with the prior build chain. No new acquisitions, packet experiment, firmware or device calls, elevated operations, system changes, new dependencies, persistent service, priority or timer changes. Preserve the two collection holds, 2 Hz station ceiling, older code, inputs and frozen tests.

## A1 • Publication separate from application

Add an isolated verification/intent24.cpp worker, pinned builder, verification/intent24.py, clock_observer/intent24.py and reference/native tests. Use generated clock actions with the previous immutable work identity, initial frame, incarnation, era, original Q, deadline, horizon, 500 ms lease, request deduplication and one-tick guard. Explicit loss is sticky until restart. A new incarnation must obtain its own grant and frame. Reject stale owners, duplicates, old grants and delayed messages. A refused request cannot gain time by retry.

Publish withdrawal intent independently before acquiring the sink mutex. Use a sequentially consistent atomic order binding incarnation, monotone withdrawal or loss and an observation ordinal, or a single equivalent ordered primitive. Do not let application of an older message undo newer intent. Keep generation changes, applied grants and private mutable state under one mutex. Measure invocation, atomic publication, lock acquisition, application, write bracket, pre-unlock and response separately. Count pending and applied withdrawals independently.

## A2–A3 • Conditional retention and forced races

Read the intent around a reversible mutation, including a final observation after the write. Keep the state private under lock. Restore accumulator, count and consumed state on a matching signal or expiration before any observer can acquire the lock. The decision point is the final atomic observation conditional on passing the following closing clock sample plus 100 ns strictly before the earliest limit. Equality fails. A later signal can precede visibility. An invocation before publication or a hidden source transition cannot imply cancellation. No crash durability or external I/O guarantee.

Force the following cases with bounded synchronization or deterministic steps. Include a no-guard control, publication before validation, between validation and store, between store and final observation, immediately after the final observation and after the closing clock read. Include signal at expiry, simultaneous signal and expiry, one tick on either side, stale/replayed and out-of-order notices, duplicate work, explicit loss, silent missing notice, producer stop, restart, generation reuse and new-owner recovery. Demonstrate an exposed write with the signal ignored. Require the protected case to change outcome where the signal wins the order. Test that a controlled after-observation signal can arrive too late to undo a valid decision.

## A4–A5 • Timed comparison and falsifiers

Reserve matched guard-off and guard-on trials. Repeat in reversed order. Cover solo, producer exit, delayed and deliberately pending withdrawal, consumer pressure on the notifier and notifier pressure on consumers. Freeze exact counts and interleavings in the tested scripts before measurement. Bound waits and retain all attempts. Log per-worker progress, waiting, notification latency, retained and rolled-back actions, exposure and latency distributions (nearest ranks, maximum). Report forced and naturally racing operations separately. Absence of observed starvation in a finite trial is not a fairness proof.

Reconstruct both atomic and protected operation order in Python, checking marks, owner/era and state evolution independently. Reject malformed, missing, impossible and reordered data. A stale guarded retention after an applicable earlier atomic signal, a deadline crossing that remains visible, incorrect deduplication or a nonreproducible effect fails the mechanism. An intentional negative control is outside that candidate population.

## B1 • Compare two policies on one timeline

Add verification/pace24.cpp, verification/pace_native24.py, verification/pace24.py, clock_observer/pace24.py and focused tests. Reuse the pinned prior counter, queue and signed projection where possible. Freeze the host grid at 10 MHz and 20 Hz application targets. For x, C=x+480 ms and D=x+500 ms. This is the as-of-C experiment only. No claim through D. Retain strict width below 999 µs for the guarded ±500 µs criterion, original TSF bins, ±200 ppm, 25 µs pairwise allowance and 3 s expiry. Always refuse D at or beyond original session end. Preserve episode support and every withdrawal through C including equality even when the local replay worker is late.

Let Q be the represented receipt, R the observed replay receipt, and V = R + 250,000 ticks + any injected positive validation delay. Warm prehistory uses R=Q. This timestamp models completion. No unmeasured validation duration is asserted. A live implementation would need an actual completion witness.

- WAIT selects active positives with Q+250,000 < C and waits through the latest selected V+1. This is the prior algorithm. Check virtual controls against B14.23.
- READY selects exactly those active positives with V < C and never waits for an unready positive. A late worker cannot move C. A pending older observation may be followed by an already validated newer one, so preserve all holes in the mask.
- Both process Q through C first, then due cutoffs, then admission on ties. Maintain the original pending capacity of 16, four waiting positions and one output worker. Refuse overflow explicitly. Measure actual admission, prefix, validation mask, preparation, begin, computation, queue and completion. A private copy is only credited for an eligible interval completed strictly before D. Report exact ties separately. Keep the previous sink isolation. No label reaches an external consumer.

## B2–B3 • Independent checks

The Python oracle must independently establish active IDs and epoch support, due times, signed endpoints, selected masks and FIFO conservation. On the same receipt history compute both choices, including unserved and overflow cases. For two coherent answers the READY interval must enclose WAIT. Any improvement caused by hiding a nominal contradiction is a failure of retrospective consistency and never receives qualification credit. Test a deliberate conflict, equality and ±1 tick, an out-of-order hole, changes after C, stale and reset inputs, validation crossing C, deadline tie, overflow, recovery and corrupt transcripts. No retrospective answer drives an online decision.

Add clock_observer/readiness24.py, verification/readiness24.py and tests. Replay the complete two original B14.23 paced ledgers with independently retained manifest digests, check all 2,760 event positions and reconstruct the 20 ms subset, including idle ID 54,053. On the same receipt marks compare endpoints, eligibility, widths and validation delays. No new arrival times or delivery credits may be inferred for this reconstruction.

On the five original sessions hold the withdrawal and support history fixed and measure the effect of additional delay in positive availability. Compute the largest extra delay tolerated by each supported label, and the last inclusive delay that still clears both 199/200 tests per hour and jointly. Use event IDs and continuous time separately. Test the first loss and both sides of a threshold against separate calculations. Include 0, 5, 10, 15, 20, 25, 50, 100 and 300 ms extra delay. Treat these as sensitivity calculations. For a compatible nominal set, intersecting fewer positive constraints can only preserve or widen the interval. Any contradiction in the nominal set must be recorded separately and cannot be erased by a later subset. Verify with small enumerated examples. The model does not delay or conceal withdrawals.

## B4 • Reserved real-time comparison

Use actual elapsed host time at 1×. Each policy runs in a fresh process with identical original global IDs and warm source history. The application queue starts empty. Trial order alternates WAIT then READY and READY then WAIT by pair. Freeze the following populations. Use idle before loaded except where stated.

| Workload | Matched schedules | Events per policy per schedule |
|---|---:|---:|
| Original startup | First 120 IDs of each hour | 120 |
| Longer uninterrupted runs | Start 1+floor(3N/4) of each hour. Repeat loaded then idle, reversing policy order for each hour on repeat. Includes 54,053. | 600 |
| Midpoint comparison | Start 1+floor(N/2) of each hour, clean, then with a 600 ms stall at local ID 41, then a separate 300 ms extra delay on the first timely positive with Q in the excerpt | 120 |
| Withdrawals | Each of the four original withdrawals, in archive order, first C ≥ withdrawal Q near local ID 31, clipped to session boundaries | 60 |

N is the number of original application positions in that session. Keep the original interval tail. Reserve 16 pairs, 32 trials and 7,200 scheduled occurrences in all. Check arithmetic on these numbers before execution. A deliberate 300 ms wait may create a backlog in the feeder. Measure its effect on later dispatch separately. Retain all missing and late labels. Compare matched IDs, aggregate credited counts, late losses, full-queue drops, recovery IDs, widened and lost intervals, maximum outages and latency tails. The two arms can have different actual receipts, so the paired association alone cannot isolate a causal policy effect. The same-wire arithmetic comparison complements measured delivery. Do not introduce another timer policy to force a result.

## B5 • Interpretation and validation

The primary questions are whether READY eliminates waiting for selected positive data, preserves matched-set uncertainty, and improves credited service in these workloads. Report adverse and tied comparisons. Compare every long trial separately with the 99.5% target. Never pool short excerpts into an hour or infer independent trials. Neither host dispatch nor replay validates the timing source, hardware capture semantics, AP or UTC.

Use fresh, private, write-once output locations, fixed premeasurement order, pinned source and executable identities, request/transcript hashes, explicit reservations and externally supplied replay digests. Keep incomplete attempts. Exit 0 for generated agreement, 1 for discrepancy, 2 for invalid requests or execution failures and 3 for completed unqualified research. Preserve inputs and raw logs outside publication.

Validate MSVC ARM64 C++17 warnings as errors, focused adversarial and full unittest suites, four frozen checks, offline rehearsal, compileall, Ruff, mypy, knowledge refresh and diagram/index checks. Register portable tests and LF rules, update the research README, findings, clock guide and reproduction procedure. Regenerate reports from clean source and recheck measured rows independently. Compare PR #19 with the exact starting head and tested tree before publishing one revision. Verify push and PR jobs, leave unmerged. Re-read the handbook, install additive entries, check all links and package a verified local review copy. Rollback restores only the affected handbook pages from a pre-write snapshot and reverts this research revision. No host state needs restoration.
