# B14.4B • Can host latency identify the Qualcomm capture phase?

18 December 2026 · Design frozen on the B14.3 baseline · [Procedure](PHASE-B14.4B.md) · [Findings](FINDINGS-B14.4B.md) · [Earlier clock geometry](SOC-B14.3.md)

## Objective and decision

Determine whether existing timestamps reveal where the firmware sampled its counters inside the request interval. Separate changes in sample placement, absolute phase and timestamp delivery. Quantify what additional information a narrower hardware read would buy at the original sampling cadence. Preserve the existing QPC window, 200 ppm instantaneous TSF rate allowance, ±25 µs phase-jump allowance, original offline screen and application policy.

The five campaigns were inspected previously, including in B14.3. This is a new analysis of known data. No new blind collection, captures, network requests, device commands, firmware changes, elevation, clock changes, on-host service, dependencies or purchases. Do not combine the separate Windows residual recordings with these station events. Both acquisition holds remain unchanged. Keep device identifiers, timestamps and original bytes private.

## Design review

- **P0 · Unobserved target.** The precise physical capture instant X is absent. A regression against the center of [submission, report] could learn its own labels perfectly. Use an independently stated conditional constraint on changes in X. Never convert a small delay residual into a phase bound.
- **P0 · Association and time available.** Require the five exact recording digests, pinned reader, command/report order, valid counter arithmetic and distinct recorded receipt times. A report log, I/O completion, controller receipt, final ETW receipt and scheduler completion can occur in different orders. Never infer an ordering from their field names. No feature may require an observation that comes after the stated decision.
- **P1 · Confounding.** The recorded delay word equals the low 32 bits of TSF minus SoC. A common time base or a periodic pattern cannot supply a missing calibration point. A BSS cache read has unknown age. Do not use these as independent labels. Examine both directions of workload transfer.
- **P1 · Model and cadence.** Carry gap boundaries through training, bounds and eligibility. Keep an intentionally favorable full-session sensitivity distinct from prior-only estimation. Test the original and +500 ms grids. A mathematical limit of a specified interval algorithm cannot prove the hardware's absolute limit.
- **P1 · Concurrent work.** B14.4A belongs to the Windows investigation. Use isolated files and a separate checkout. Recheck PR #19 and the handbook before publication. Preserve concurrent work, reconcile shared navigation and regenerate indexes before a non-forced update.

## B14.4B.1 · Reconstruct latency

Use the archived B14.3 roster and the same pinned verifier at 10 MHz. Retain every scheduled request in coverage and count rejected samples separately. Rebind each analysis input by SHA-256 when reading it. Validate types, order within each serial stream, sample identity and selected report groups. Fail closed on incomplete inputs. Analyze only accepted observations. For each record retain internally

- L, the QPC immediately before submission, C, the command record, and R, the report record.
- I, completion observed by the caller, K, controller receipt, E, report receipt, and D, receipt of the last required delay record.
- P, completion of the schedule processing entry. The earliest availability for the existing pair is max(K,D,R+1). For this analysis use max(P,K,D,R+1) and require it before the following submission.
- S and T, the co-reported SoC and station counters. Use only the last beacon cache read completed strictly before L. No beacon timestamp is a physical QPC anchor.

Report the minimum, median, p95, p99 and maximum of each observable stage, including L→C, C→R, R→E, E→D, L→I, I→K, L→P and the two availability delays. Preserve parallel branches rather than summing overlapping operations. Check the additive decomposition of the serial path per row. Report the frequency of crossing orders, widths under 150 and 200 µs, previous-window and short-versus-long regimes. Retain the full denominators.

## B14.4B.2 · Conditional placement variation

Assume both counters were sampled together for the sensitivity test only. At successive screened tags within one continuous segment, model the command-to-capture delay change in picoseconds as

```text
Z = 1,000,038 × ΔS − 100,000 × ΔC
W = 100,000 × (R − C)
```

At the B14.3 sensitivity range of +37 through +39 ppm relative to 10 QPC ticks per unit, widen Z by ΔS ps plus one counter bin at the upper rate and one QPC tick. All absolute errors and bounds use integers or fractions. Quantize presentation outwards. An additive shift of every X leaves Z unchanged.

The candidate with fraction f attributes f × ΔW to the change before capture. Test command-relative constant delay (0), midpoint (1/2), report-relative constant delay (1), and a constrained least-squares fraction learned on the training set. Calculate the intersection of all fractions in [0,1] compatible with the individual change intervals. A nonempty intersection is a necessary consistency check only.

Also compare a regularized linear predictor on standardized features. Use exact normal equations with a diagonal penalty of 1% of each feature's training sum of squares and no intercept. Remove zero columns. Compare width alone, width plus submission overhead, the complete set and leave-one-feature-out versions. Include changes in submission overhead, delivery time, completion time, the preceding width, previously observed TSF-minus-SoC change, previous SoC-to-command rate innovation and a signed circular feature based on the latest returned beacon and a hypothetical 102.4 ms period. For absent cached context record missing support and use zero contribution. A period proxy cannot establish beacon reception phase. All models are post-report diagnostics. Never feed the hidden target combination or the current SoC rate innovation to a predictor.

Require three adjacent records for lagged features. Split after floor(n/2) accepted samples per recording. Keep triples wholly inside each half, separate the halves and freeze all weights before testing. Include midpoints, upper sensitivity, worst cases, sample counts and paired comparisons on the same evaluation population. For the two principal hours also fit on one hour and evaluate the other hour's test half in both directions. A learned candidate must reduce p95 upper discrepancy by at least 10% versus the best fixed reference in all four evaluations with no increase in maximum upper discrepancy. No test result changes the live estimator. Empty or singular evidence cannot be counted as a win.

## B14.4B.3 · Identifiability and timing geometry

1. Reconstruct the two B14.3 variable-rate histories constrained by L and, separately, the C hypothesis. Both use the recorded counters and identical host-side data. Recheck all recorded feature values remain functions of the same observations. Check whether each history also satisfies a one-sided cached beacon sanity test at cache return for in-range reads. Report unsupported reads and both exact and 1 ms tolerance discrepancies. Never reject a genuine reading solely on an unverified AP relationship.
2. For each proposed delay model evaluate why identical inputs force an identical prediction in both histories. Count station event separations >200 µs and direct sample separations >200 µs. Test how much common translation remains possible even with perfect relative increments, maximizing a constant offset between two compatible trajectories with identical increments. Compute the exact maximum via propagation or integer bisection. Include ±1 ps boundary checks. Loss of a counterexample would not qualify a model.
3. Compute a lower bound on v3 half-width at each planned event even if an oracle revealed the exact sample instants. For every sample take the intersection over possible placements in [L,R+1] of its individual rate and jump envelope. Intersect these common subintervals across all samples in the continuous segment, including future samples for this deliberately optimistic limit. Use extremal endpoints of each monotone envelope. Count empty intersections as zero lower bound, hence inconclusive. Exclude events whose original enclosing pair crosses a gap. Report median and tail lower bounds and counts where even this floor is ≥100 µs. Do not use this to narrow a live interval.
4. Provide an engineering sensitivity table for a new bounded latch. Use an observation at distance d from the center of a reported half-window p. A sufficient single-sample radius in µs is 25 + 0.5 + 1.0002 × p + 0.0002 × d. Compare p = 0, 10, 25, 40, 50 µs, ideal immediate and settled cadence and the effect of recorded delivery. Require strict <100 µs. Name the missing driver evidence. Hardware timing remains unverified.

## Implementation order, checks and rollback

- Freeze and hash this plan before code. Write adversarial tests and positive controls. Implement pure calculations in `clock_observer/capture_phase.py` and `clock_observer/phase_windows.py`, and offline intake and a versioned report in `verification/phase_study.py`. Keep B14.3 code and report unchanged. Add targeted tests, findings, procedure, README and research index links.
- CLI controls use `--simulate`. Historical mode requires `--wht` and the five `--station` directories. Both require an exclusive `--output`. Use exit 0 for successful controls or numerical screens, 1 for mathematical disagreements, 2 for invalid inputs or I/O and 3 for a completed hold. No exit certifies physical accuracy.
- Verify order crossings, bad types, hash substitution, train/test separation, future mutation, counter wrapping, change of origin, fixed and learned slopes, singular inputs, zero width, segment resets, alternate histories, cache exclusions and shifted phases. Compare exact propagation to a separate checker, use an exhaustive small oracle for interval floors, and reproduce earlier outputs and diagnostic totals. Check output collisions, ordering and a fresh export.
- Run `python -B -m compileall -q .`, `python -B -W error -m unittest discover -s tests -t . -q` in the module with ARM64 compiler support, the four frozen timing suites, pinned rehearsal, scoped Ruff and mypy. Check the root tests, navigation, indexes, diagrams and `git diff --check`. Verify published tree, CI, handbook links and hashes. Preserve a pre-edit snapshot. Rollback is a scoped revert with generated indexes and restoration of touched notes after checking for intervening edits. No system state to restore.
