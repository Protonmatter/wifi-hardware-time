# B14.12A • What can the SoC word tell us about station time now?

19 December 2026 · Baseline `7f23cf9304ad0c4968b7c8a26730ea8bfc9b8bb2` · [Prior current-time study](FINDINGS-B14.11A.md) · [Clock identity](FINDINGS-B14.8A.md) · [Skew](FINDINGS-B14.6A.md) · [Prior calibration](FINDINGS-B14.3.md)

## Decision and scope

Before scoring, save an exact copy and SHA-256 of this protocol. The observations have informed earlier experiments. This is conditional replay of known recordings. The question is whether joint TSF and SoC evidence available **now** changes the strict 100 µs decision. Separately test whether it makes the 250, 500 or 1,000 µs targets more available. Compare the *strongest* simultaneous premise with its removal and with plausible deviations. Preserve conditional statements even for a large improvement.

Offline only. No live observer, wireless request, device inspection, firmware, trace, driver, timer, power, clock or service change. No change to publication, quorum, cadence or either acquisition hold. Keep the application-use experiment separate. No external timing truth is supplied. Operational risk is low. An unsound timing conclusion would be high impact. Treat noncausal information, a hidden quantization reset, conflicting units, discarded prefixes and admission drift as blockers.

## Common record contract

Use the five immutable B14.11A station folders and pinned upstream replay in Windows. Verify their hash roster, observer loss and request ledger, reconstruct the earlier receipt-only join with the checked native diagnostic stages, then compare against the archived disposition. Preserve 7,906 assignments, 7,902 timely pairs, four late results, fourteen extra groups and the original sampler lifetimes. Other trace cohorts lack these controller boundaries and do not enter. Check the exact host-only coverage against B14.11A. Keep raw identifiers, logs and coordinates private.

Use 10 MHz QPC. Treat L (submission) to U+1 (one tick past driver report) as a possible closed physical window for both readings. This fresh, one-source, stable-generation hypothesis is unverified. Q is the later of the controller receipt, final diagnostic receipt and U+1. The measurement can constrain queries from Q forward. No backdating by sample time, waiting for the next receipt, future fit, use of a scheduled label in determining membership, interpolation or oracle knowledge of the next SoC tag. Stop support at L+3 seconds. Revoke a late assignment at its own Q. Keep the same clock history through a skip until actual expiry. Report an alternative one-second limit. Do not silently restart on an infeasible hypothesis or trim its denominator. Invalidate the tested whole-session hypothesis on a contradiction, retain the first conflict and exclude that scenario from performance conclusions. A missing fixed-center construction alone leaves the lower test undecided.

## A1 • Joint feasibility and lower bounds

Use separate host instants x for TSF and y for SoC, even in cases where equality is imposed. Put only an interval on y−x. The TSF bin is [T,T+1] µs. For any elapsed interval d in µs, require true TSF progression in [(1−r)d−J,(1+r)d+J] with nominal r=200 ppm and J=25 µs total per interval. The SoC bin is [S,S+1] with 1,000,037 to 1,000,039 ps per unit and no step. Allow both rates to vary. Do not fit them from either hour.

For a counter with observed word C and host durations a to b per unit, put the following restrictions on every earlier i and later j within an epoch.

```text
a(Cj − Ci − δ) ≤ tj − ti ≤ b(Cj − Ci + δ)
```

Here δ is 1+J for TSF and 1 for SoC. Reject ambiguous ordering, overlaps, reversals and unsupported wraps. Use an independent version with both words at bin centers, δ=0 for each, and no jumps. Any center solution gives a constructive pair of histories. End the witness test for an incompatible prefix until an observed epoch change. Never infer impossibility from the sufficient radius alone.

Astra 6.3 High recommended a constant-size projection of all pair constraints. Retain E=max(ti−aCi) and F=min(ti−bCi) for each counter by directed difference inequalities. Include the common host origin, cross-counter constraints and both signs. Eliminate old variables by exact shortest paths, checking negative cycles. Scale times by an integer common denominator. Compute the current lower endpoint from max F and the upper from min E. Never charge a new bin or jump at every edge. Compare against a direct full-history rational oracle on short prefixes. Require agreement of endpoints, contradictions and signs. Exhibit a case where adjacent-only tests admit an impossible history. Check endpoints with a second independent implementation and a common-translation control.

## A2 • Skew

At 200 ppm evaluate no coupling, exact simultaneity and symmetric skew caps of 1, 5, 10, 25, 50 and 100 µs. Include one-sided [0,10], [−10,0] and fixed +10 and −10 µs controls. Positive means SoC later. Include the simultaneous case with a much wider SoC conversion range of ±200 ppm about nominal. Separate consequences of rate and phase information. Check monotone inclusion wherever assumptions are nested. Distinguish constant skew from per-event variation. Solve the least symmetric variable cap on a whole-ns grid at ±100 ppm TSF if compatible within the original windows. Check the final passing and preceding failing value. Report conflicts and the signed convention. Do not assign physical skew from feasibility.

## A3 • Observed movement versus future rate

Search integer TSF half-widths from 0 through 200 ppm about nominal for the smallest jointly compatible value per recording with free skew, zero skew and ±10 µs skew. Test both sides of the boundary. Also evaluate ±100 ppm at zero skew and at ±10 µs. The fit is a retrospective lower requirement. Never use it as a measured ceiling. Check retrospective rate minima at chronological prefixes of each hour and test whether holding the first half's minimum survives the rest. Use a forked future to test why a past fit cannot certify subsequent rate. Preserve the 200 ppm prior unless explicitly labeled a sensitivity.

## A4 • Current clock over the entire session

Use [start,end) in recorded QPC ticks. Score the exact midpoint, nearest whole µs and uniform half-unit rounding guard. Count strict inequality using integer arithmetic, including the exact boundary, first availability, missing and expired time. Report constructive lower exclusions separately from unresolved ticks. Never transfer the old 51 µs width subtraction to the joint result. Check the first and last queries of spans, overlapping clocks, gap behavior, the longest uninterrupted period without support and first-order changes relative to the original host result. Provide an alternative with every second timely sample omitted and late revocations preserved. Preserve real elapsed time. Compare regular 1, 2, 5 and 10 Hz, zero to two missing positions, and worst-case service analytically. Do not create fictional archive observations. Interleave no B14.9B worker results.

## A5 • Independent phase information

Compute how a genuinely calibrated external tie between SoC and QPC could transfer to subsequent observations. Model fresh ties at the first usable pair of each epoch, at every observation, and at the next observation after 10, 30 or 60 s since the last tie. Test hypothetical 1, 5, 10 and 25 µs tie radii, 0 and 5 µs signed-skew magnitude caps and retain the declared TSF model. Budget conversion, quantization, time since calibration, verified identity and age through receipt, without inventing the value of any tie. Include the once-per-epoch case. State the sufficient coverage for a latest-only design and necessary evidence to make such a trial meaningful. Derive the center-age limit and largest permissible phase error at selected cadences. Include the effect of a lost update and application delay. No assertion that this producer exists.

## Independent challenge

An additional blind opinion from Mythos 5.2 High was requested with the published aggregates and constraints. No private samples were shared. Preserve this primary plan. Record any added test and its timing relative to scoring as a separate supplement. Distinguish a proposed future assumption from earlier evidence. Validate new predictions with separate control cases before accepting them.

## Implementation and falsification plan

1. Add tests first in `tests/test_joint_fit.py` and `tests/test_joint_replay.py`. Use an independent direct all-pair shortest-path oracle with fractions, seeded random tiny histories, adjacent-only traps, both skew signs, incompatible centers with valid bins, equal-rate and zero-skew reduction, translation invariance, stale/late/overlap and suffix mutation. Enumerate generated query ticks independently across cutoffs and rounding ties. Test malformed, mixed, duplicate, nonlocal and already-existing outputs within the applicable CLI modes.
2. Implement pure integer logic in `clock_observer/joint_fit.py` and `clock_observer/joint_replay.py`. Use Python arbitrary precision as the exact reference. The empty interval is explicit. The query algorithm receives no future observations. A future suffix may only affect later decisions. Reuse the existing native C++17 checks and Windows archive verification unmodified. A second language port of this experiment is outside scope.
3. Add `verification/joint_study.py`. Support deterministic public `--simulate` and private `--wht PATH --station DIR DIR DIR DIR DIR` modes, each requiring `--output` with a fresh filename. Pin code, plan, input and baseline digests. Exit 0 for generated checks, 1 on mathematical disagreement, 2 for refused inputs or processing failure, 3 for completed historical evidence. Report only aggregates with explicit false qualification, publication and acquisition flags. No new dependencies. Add portable tests to `tests/test_utc_quorum.py` at the repo root.
4. Write `JOINT-B14.12A.md`, `FINDINGS-B14.12A.md` and `DIRECTION-B14.12A.md` in `docs/` with notation, diagrams or tables where useful, reproduction, feasibility limits, corrected or rejected hypotheses and evidence requirements. Update the module README, FINDINGS and LOCAL-CLOCK, then the existing knowledge indexes. Never overwrite the original reports or study implementations.
5. Run syntax, focused negatives and controls, the full timing and parent suites, four frozen suites, rehearsal, Ruff, mypy and the repository index checks. Recompute B14.11A, compare every primary total and selected exact widths, and regenerate B14.12A on a clean export. Seek independent numerical checks before publication. Log discrepancies and deviations in the results without amending this protocol.
6. Verify both hold digests, expected PR head and a clean additive change. Update PR 19 with a linked comment, verify head, tree and workflows. Preserve the other thread's work and chapter 47. Use an Obsidian companion if numbering would leave a gap. Validate handbook links, evidence, rollback copy and local review package. For rollback remove only the new local outputs and reverse the reviewed changes to the PR and handbook in coordination with any later work. Do not merge.
