# B14.27 • Finality claims and the cost of one dispatch scan

20 December 2026 · Parent [61e106e523fe](https://github.com/Protonmatter/wifi-hardware-time/commit/61e106e523fe16564846f2778132cea1f6248217) · Freeze this plan before implementation

## Decisions to make

1. Which externally supplied facts would make a B14.26 historical interval safe to reuse at a later consumer? Show what the local notice sequence cannot prove and identify whether any current research producer supplies the required facts.
2. How much additional processing or queue delay can DISPATCH tolerate before its one fixed-history benefit and the observed position-53 queue crossings change? Separate arithmetic on common marks from elapsed measurements made in different processes.

Both tracks are offline. Use the exact five archived station directories, two earlier reports and the sealed B14.26 ledger. Preserve the original manifest, reservation, transcript and result bytes. No adapter call, new radio capture, packet exchange, Windows clock adjustment, power change, priority change or service change is part of this study. Preserve independent UTC voting and the existing acquisition holds.

## A1 • Indistinguishable delivered prefixes

Construct two generated worlds with the same locally delivered notice prefix. One has no further relevant notice. The other withholds a notice that retracts a selected anchor or reports a break effective inside the complete observation span. A deterministic consumer sees the same local state in both worlds. State the resulting limit on any guarantee that relies only on receipt ordinals, local hash chains or a quiet period. Test direct retraction, a break between x and a later anchor, known loss and a delayed notice after the local decision. These are model counterexamples, not observed device behavior.

## A2 • Versioned finality assertion

Add an immutable `wht/finality27-v1` assertion that binds the B14.26 record digest, session, clock incarnation, support epoch, source identity, complete notice head, observation time and final effective-time watermark. Name every finalized selected observation and continuity witness. The assertion must cover the closed dependency span, including a later selected bracket. Require exact identity, an allowed configured issuer, a monotone head and a watermark at or beyond the final span tick. Treat a signed message and a plain string as equally untrusted until an external verifier supplies the assertion's authenticity. This fixture will accept trust as an explicit input and will make no cryptographic claim.

## A3 • Reauthorization and contradiction

Use B14.26's original issue proof, bounded notice ledger, coverage assertion and grant evaluation. A positive result requires those checks plus a fresh finality assertion. A missing dependency name, one-tick-short watermark, wrong session or epoch, stale head, unknown scope, expired original record or later relevant withdrawal must refuse. A new notice invalidates an old assertion even if it is unrelated, pending a new assertion. If a notice contradicts a supposedly final anchor or watermark, record a source-breach classification and refuse. Keep the historical numerical interval unchanged. Test positive and negative controls so a blanket refusal cannot satisfy the suite.

## A4 • Source capability audit

Inspect the current repository producers and archived schema boundaries, including the Windows adjustment observer, station input reader, session/reset representation, local receiver gate and NTP quorum. For each source, record the exact code path, facts it supplies, facts it cannot certify and how a gap is reported. A code search alone does not prove that an external source never sends a notice. The report must distinguish a missing contract in this repository from an impossible physical implementation. Do not infer a Qualcomm hardware latch or a complete loss feed from source names or counters.

## A5 • Evidence and advancement

Implement `clock_observer/finality27.py`, `verification/finality27.py` and focused tests. Generated controls need a separate simple truth oracle with zero unsafe approvals and genuine positive cases. A CLI produces a write-once result with plan, source and input identities. A private-input mode may summarize archived dependency geometry but must issue no real finality assertion. The result exits 0 for generated agreement, 1 for arithmetic or audit disagreement, 2 for invalid or changed inputs, and 3 for completed unqualified archived analysis. Current real-source finality remains an explicit unresolved condition.

## B1 • Exact B14.26 input admission

Read the original P26 manifest by its independently saved SHA-256. Verify the reservation, exact 36-name order, request digests, source binding, native image identity, five original input histories and every trace hash before computing a result. Rehash after the readback. Reproduce the B14.26 report's 4,320 scheduled events per policy, 18 pairs, 13 narrower intervals, one fixed-history conditional gain, nine separately paced DISPATCH-only deliveries and zero READY-only deliveries. Keep private raw counter marks outside Git and Obsidian.

## B2 • Measured processing components

Parse the P26 event columns independently from the prior checker. Verify `frontier ≤ begin ≤ computed ≤ push`, operation identity and sink order. Report the distribution of `begin − frontier`, `computed − begin` and `push − computed` in integer 100 ns ticks for READY and DISPATCH. Cross-check each parsed event against the published audit's credited IDs, disposition and strict deadline. Match the same original target IDs, while preserving separate process histories in the interpretation. Test a swapped-column parser and negative or reversed components as refusal controls.

## B3 • Fixed-history deadline frontier

On each DISPATCH transcript, reconstruct READY and DISPATCH intervals at the same represented Q, completion marks and first scan. Use the original nominal reset, three-second expiry, strict width, H and D rules. Verify exact selected masks and intervals against the B14.26 Python reader and a separate integer endpoint oracle. Apply declared additional DISPATCH processing costs of 0, 1, 2, 5, 10, 25, 50, 100, 250 and 1,000 µs. With the original sink completion fixed, a currently credited event remains timely only while its added cost is strictly less than `D − done`. Report the first cost that erases the one direct conditional gain and every other credit. This is a sensitivity calculation. It does not change the measured queue or claim a causal policy benefit.

## B4 • Queue crossing frontier

Re-audit the six B14.25 and eight B14.26 stall programs. Require the position-41 service, positions 42–45 waiting, positions 46–52 overflow and valid operation sequence before using the planned equation. For position 53 use the exact signed margin `M = push53 − pop42`. With a fixed sink, a producer delay `p` and sink delay `s` change that margin to `M + p − s`. Resolve equality by the recorded operation order. Vary each delay on the same predeclared integer grid and report first changes in acceptance. Include a common shift of producer and sink that leaves `M` unchanged. The observed event cannot reveal how a real computation delay would propagate through both threads. Keep first acceptance and first timely valid delivery distinct.

## B5 • Decision and evidence

Implement `clock_observer/frontier27.py`, `verification/frontier27.py` and focused tests. The reader writes one deterministic aggregate report and derived private tables. It must preserve all original input bytes and refuse source drift, an extra file, missing data or a malformed record. Compare the new aggregate with an independent readback that does not import the new checker. Keep READY as the application baseline unless a repeatable measured gain appears with an accounted processing cost and no unexamined queue regression. A mathematical frontier alone cannot authorize production use.

## Release checks and rollback

Run the generated and adversarial tests first. Verify Python syntax, Ruff, mypy, all repository timing tests, the root repository suite, four frozen external timing suites, offline rehearsal, exact B14.26 replay, knowledge indexes and Git diff. Test a clean extraction of the final Git tree. Update PR #19 only after an expected-head check and verify both hosted workflows. Add linked companion notes, aggregate evidence and a reproduction procedure to Obsidian. Preserve previous handbook pages and private ledgers.

Revert the B14.27 commit and regenerate the two knowledge indexes for repository rollback. Keep every private ledger and attempted output for audit. There is no system or device setting to undo.
