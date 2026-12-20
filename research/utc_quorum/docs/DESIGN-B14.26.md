# B14.26 design and conditional rules

[Plan](EXPERIMENT-B14.26.md) · [Previous receiver](FINDINGS-B14.25A.md) · [Previous delivery comparison](FINDINGS-B14.25B.md)

## Evidence record and lifetime

An application clock record carries the session, clock incarnation, support epoch, target tick, represented evidence cutoff, issue cursor and original expiry. Its closed interval uses integer picoseconds. Every selected observation has an identity, represented receipt Q and complete QPC bracket. The list retains observations that did not win either endpoint. Separate named witnesses cover the closed span from the earliest bracket start or target to the latest bracket end or target. This expresses the evidence needed to cross clock generations or gaps.

The model requires each selected observation to satisfy Q + 25 ms < C. Q is its represented receipt. The bracket locates the sampling instant. A selected observation may be sampled after the target. The issue proof asserts that the original interval and historical support were checked. Its digest binds the exact record bytes. The caller supplies the proof's trust. Neither the digest nor this fixture authenticates a physical source.

Notices have monotonically increasing receipt ordinals and nondecreasing receipt times. Their effective times may be earlier than receipt. A direct retraction of any selected observation or named continuity witness removes historical support. A known clock break removes support when its closed effective range touches the closed evidence span. A notice with proven different session, incarnation or epoch is outside this record. A relevant notice with missing identity, time or applicability cannot clear the check. Known loss also refuses. The original interval stays intact as a historical object after a refusal.

Retention has a fixed capacity, first retained ordinal and latest ordinal. The issue proof asserts a complete prefix through the issue cursor. A second trusted assertion covers the suffix known at the consumer. When the issue cursor precedes the retained floor, the consumer refuses even if the remaining notices appear harmless. A gap or backward receipt is invalid at append time. The model requires a fresh read of the current head at use. A new notice stales the previous grant, including when that notice is unrelated. A fresh grant binds record digest, owner, operation, head, observation time and original expiry. The use must occur strictly before that expiry.

These checks are conditional on the completeness assertions supplied to the model. A contiguous local sequence does not show that a sender delivered every relevant notice. A withdrawal after the final observation, a hidden change and an external effect after the local decision remain outside its guarantee.

## Archived geometry

For each position in both complete 20 Hz archived hour grids, the reference reconstructs the READY population at C = x + 480 ms. A reset received exactly at C is in that represented prefix. A positive enters the nominal set when Q + 25 ms < C. The original three-second lifetime, epoch start, strict 999 µs full-width threshold and hard tail at D = x + 500 ms apply. A separate piece oracle checks the population and independently calculated integer endpoints. Its own tail begins at C, so the 20 ms band between the two tail definitions is counted explicitly.

The output counts valid positions with a selected bracket after x and positions where a hypothetical break at x + 50 ms touches the selected bracket span. It does not assert that a break occurred or that any continuity witness was actually available. No grant is issued from the archived data.

## Single dispatch scan

The native P26 program uses the earlier 10 MHz counter, integer 100 ns schedule ticks, four waiting slots and private sink. Both policies freeze represented Q and withdrawal membership at C. READY chooses observations validated by C. DISPATCH scans once when the worker actually runs and can use nominal observations validated by the earlier of that scan and H = x + 490 ms. Both target D = x + 500 ms. A wake after H does not extend eligibility. A generated-only scan lag tests those boundaries. Timed programs use the observed dispatch time and have no artificial lag.

The P26 transcript echoes paced mode, policy, roster, injected cost, stall and generated scan lag. The Python checker independently reconstructs the selected mask, interval endpoints, reset and lifetime states, sink order, queue depth and completion. It keeps every scheduled position in the denominator. A delayed nominal contradiction vetoes credit in the retrospective analysis. The real worker cannot infer a pending timestamp word from its completion time.

The comparison uses two interpretations. Separate elapsed programs show the observed effects of each policy and its particular scheduling and queue history. On each DISPATCH transcript, a second calculation holds receipt, validation, scan, push, pop and completion marks fixed while selecting READY evidence. That calculation isolates interval changes. It does not account for a different computation time under the alternate policy.

## First free slot after the sink stall

For the planned stall at position 41, position 53 arrives twelve 50 ms grid steps later. If position 41 was served, positions 42–45 filled the waiting queue and positions 46–52 were rejected, the first possible free slot depends on the operation order of the position-53 push and position-42 pop. At equal marks, their sequence numbers decide.

The signed margin in 100 ns ticks is

~~~text
push53 - pop42
  = (push53 - C53) - (pop41 - C41)
    - (done41 - pop41 - 600 ms) - (pop42 - done41)
~~~

The first producer term is checked against dispatch delay, scan time, computation and enqueue time. The readback distinguishes the first acceptance after overflow from the first timely valid delivery. A separate virtual queue changes service duration and tie ordering while holding the push schedule fixed. Those virtual results describe the modeled queue and are not additional Windows measurements.
