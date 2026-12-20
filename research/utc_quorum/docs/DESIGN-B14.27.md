# B14.27 design and proof boundaries

[Plan](EXPERIMENT-B14.27.md) · [Earlier evidence model](DESIGN-B14.26.md) · [Earlier result](FINDINGS-B14.26B.md)

## A • A finality assertion remains an external claim

The B14.26 record binds the target, exact integer-picosecond interval, every selected QPC bracket and separate named continuity witnesses. A later consumer checks the original expiry, the issue proof, the retained notice suffix and its own observed head. A local sequence can show which messages arrived. It cannot show that an upstream sender withheld no relevant message.

The two-world control fixes one visible record and delivered notice log. In one world no further relevant notice exists. In the other, a notice is withheld that describes a clock break inside the record's closed dependency span. Both worlds give the consumer identical local bytes and the same deterministic local decision. Their historical support differs. A positive guarantee therefore needs an externally trusted completeness or finality claim covering that span.

The versioned assertion names the record digest, session, incarnation, epoch, evidence source, asserting issuer, notice head, assertion time, final effective-time watermark and every selected observation and continuity witness. At use the consumer requires the configured trusted issuer, an exact source relationship with the issue and coverage assertions, the current notice head and an observed time between the record cutoff and the local decision. The watermark must reach the last bracket end or target and cannot claim a later effective instant than the assertion's observation time. The issuer and source are plain strings in this fixture. An external verifier would have to establish their authenticity.

A relevant retraction or break arriving beyond the asserted notice head is classified as a source breach and refuses. An unrelated new notice makes the assertion stale until a fresh assertion is supplied. Missing identities, a one-tick-short watermark, unknown scope, expired record and lost retained history refuse. The historical numerical interval remains available as the original recorded estimate after refusal. No present Windows or station research producer supplies the trusted finality assertion. The source audit names the code paths inspected and limits that conclusion to the repository.

## B • Cost and delivery on the same saved marks

The P26 event row contains represented Q arrival and validation marks, one scan mark, computation start and end, output push, sink pop and completion. B14.27 parses those columns separately from the P26 audit. The computation component is `computed − begin`. The preceding `ready` column contains a validation-completion mark and does not measure processing time. The parser checks `frontier ≤ begin ≤ computed ≤ push` and the sink's strict FIFO operation sequence before using a mark.

On each DISPATCH trace, calculate both policy intervals from the same represented Q, validation completion and first scan. The independent integer projection uses each selected bracket's lower and upper cone and intersects all selected constraints. The result must agree with the P26 mask, native interval, earlier Python audit, strict radius and retrospective nominal contradiction rule. The READY counterfactual keeps the DISPATCH trace's push, pop and completion marks. It therefore measures a change in selected evidence under one saved history.

For an event with an eligible interval and a completed sink operation, let `S = D − done` in 100 ns ticks. The full pass-through scenario shifts completion to `done + δ`. It retains strict credit precisely when `δ < S`. A second one-item scenario uses the event's saved queue wait `W = pop − push` under fixed sink availability and order. It shifts completion by `max(0, δ − W)` and retains credit while `δ < S + W`. Equality ties the deadline and refuses credit. The plan's phrase about a fixed sink is interpreted here as an explicit saved-timeline sensitivity calculation. Neither scenario establishes how a changed producer computation would propagate through the real queue, later Q marks or other events. The cost grid is declared in the plan. Exact first-loss thresholds are calculated separately between grid points.

The observed component distributions come from separate elapsed READY and DISPATCH programs. A matched target ID therefore shares the original station history but can have a different Windows dispatch and queue history. Differences between their measured computation components describe this sample of runs. They are not a causal estimate of the policy's added cost.

## The output queue has a separate threshold

After the 600 ms sink stall at position 41, the first free waiting slot depends on the ordering of `push53` and `pop42`. Define the signed margin `M = push53 − pop42`. Under a fixed-sink thought experiment, an additional producer delay `p` and sink delay `s` give `M' = M + p − s`. A positive margin gives a free slot. A negative margin leaves the queue full. At equality, the declared operation order decides. A common producer and sink shift cancels from the margin.

The reader checks all six earlier and eight current stall histories against their sealed reservations before applying this relation. It reports the exact margin and both tie outcomes. It cannot infer how a real computation delay would propagate through both threads. An extra delay that opens a queue slot could also make the event miss its 500 ms deadline. The separate deadline and queue frontiers must both be considered.

The previous acquisition holds, radio capture uncertainty, Windows adjustment separation and independent UTC voting remain unchanged. Neither track produces a physical timing certificate.
