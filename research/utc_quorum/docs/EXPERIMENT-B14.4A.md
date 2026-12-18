# B14.4A • Windows residual persistence, decay and holdover selection

Frozen 18 December 2026 on PR #19 at `5bfae5b`, after the B14.2 review and a read-only check of the current checkout and available schedules. [Reproduction](PERSISTENCE-B14.4A.md) · [Findings](FINDINGS-B14.4A.md) · [Previous residual study](FINDINGS-B14.2.md) · [Separate radio study](FINDINGS-B14.3.md)

## Decision and boundaries

Test whether a recently observed Windows residual rate persists, whether allowing it to decay reduces the cost of a reversal, and whether to select any correction for another local Windows study. The B8 slot 4,220 error informed this design. The B1 and B8 data are development evidence. Reserve the six recorded B9 periods for a separate check after fixing candidates and decisions. B9 has been examined for caller latency but was excluded from B14.2 model selection. It is historical evidence from the same host, with no prospective blinding or physical UTC reference.

No new recordings, host probes, timing packets, hardware access, acquisition, driver or service changes. Use only Windows records. The Qualcomm observations and SoC mapping are separate research. Never join radio and Windows clocks, infer an oscillator rate against UTC, change W32Time or export a rate to the voting or application path. Preserve the 100 ppm nominal envelope plus absolute fitted motion, 400,000 ns application cap, expiry, system time, earlier code and both acquisition holds. Publish only aggregate findings, controls and reproducible code. No merge.

## Risks and implementation order

1. **P0 · Future information.** Write tests first in `tests/test_persistence*.py`. Add `clock_observer/persistence.py` for the rate law, outward sensitivity and hypothetical aging. Add `clock_observer/persistence_series.py` for pre-cut preparation, matched scoring, trend persistence and model comparison. Reuse B14.2 observations, segments, return-time integral and frozen decisions. Keep all targets out of model selection at their cut. Mutation of a future reading or adjustment must leave the prepared forecast unchanged. Check against exact prior decision digests.
2. **P0 · Model selection.** Add `verification/persistence_study.py` with separate simulation, development and validation modes. Write development decisions to an exclusive destination before scoring B9. Recompute and compare the entire canonical development artifact before opening the reserved trial. Bind the exact original B9 seal, replay the B9 consumer reader and validate its file and binary hashes. Do not execute recorded code or load the DLL. B9 statistics cannot replace the chosen method or adjust parameters. Refuse duplicate, changed or partial inputs. Export model, source and plan digests, support and conditional decisions. Leave UTC fields null and promotion false.
3. **P1 · Uncertainty.** Bound elapsed placement, the integrated exponential, the adjustment timing variation, rounding and the hypothetical growth rule separately. Demonstrate that decaying the extra term limits that term's contribution alone. The persistent rate and the unknowable future still matter. Include an irreversible surprise, a transient, a persistent shift, a reversal, contamination, a zero-residual clock and indistinguishable hidden futures in deterministic controls. Test both rate signs and a guarded fallback.
4. **P1 · Support.** Show missed starts and incomplete windows, fully resolved past direction, unresolved future direction, persistence and reversal, method comparisons, evidence seals and separate workload counts. Require the same starts per model. Keep no-correction decisions in all denominators. Check the known B8 adverse case at its actual duration. Retain worse results. Never select by an aggregate that hides a failed period.
5. Run arithmetic, leakage, failure-path, regression and historical checks. Record findings, examples, formulas, status meanings and rollback in `docs/FINDINGS-B14.4A.md` and `docs/PERSISTENCE-B14.4A.md`. Extend README, local-clock and findings links and regenerate the knowledge indexes. Verify the intended tree, live branch and PR body immediately before publication. Preserve the parallel work, use an expected-head update and verify both hosted workflows. Update Obsidian chapter 38, existing navigation, experiment log, reproduction, next step and evidence after snapshot and concurrent-edit checks. Verify links and digests. Reserve the radio chapter for the separate conversation.

## Evidence protocol

- Use the B14.2 B1 desktop and worker-label 40 Hz series and B8 passive 4 Hz series with exactly the same worker and power segmentation. Reproduce all 1,858 prior prepared decisions by digest before accepting the development data. Preserve the original adjustment-only and B14.2 adaptive scores on matched support. Prior results are known. No parameter search on those results.
- Reserve B9 receipt `49ffa9dfe6622d88fe9c5086a3d7407acc70fe962a11088b2d784af43effeddb`. Keep each of its six 120 s, 4 Hz periods separate, in idle, loaded, loaded, idle, idle, loaded order. Use the established seven-read reconstruction, excluding the eighth witness. Use only the wall and post-read adjustment observations for this comparison. B9's extra calls and wait strategy differ from B1/B8. Require the last finished status before the first read, within the power reader's freshness allowance, a valid matching reported line and an unbroken power epoch. Never use the next power observation to train a forecast. Split on invalidity, clock discontinuity, power or worker change, lost slots or stale observations. No crossing independent periods.
- Evaluate on the one-second scheduled start grid. End training at i−1. Require 30 s of history in six five-second blocks with the prior adjustment available, and latest relevant receipt strictly before start i. The initial frozen state survives an isolated late delivery, with no forecast at that cut. Use the actual measured duration in every test. Track open-loop wall prediction using only the last available adjustment separately from assisted reconstruction using adjustment changes at their return times.
- Score 5, 30, 60, 100, 110 and 120 s on development. The latter three have no possible B9 support after training. Retain empty cells explicitly. The B8 worker subgroup also lacks long-interval support. Do not count overlapping windows as independent trials. No data are imputed.

## Models fixed before comparison

Let Y be Windows movement relative to QPC after subtracting the return-time adjustment integral. Fit rates to Y in integer parts per trillion, using nearest-even rounding. For the open lane add the pre-cut adjustment rate to the forecast, for the assisted lane score Y directly. Use these references and candidates on identical targets.

| Name | Pre-cut definition | Selection |
|---|---|---|
| baseline | Zero residual correction | Default |
| rolling | Latest 30 s slope | Reference |
| adaptive | B14.2 latest 5 s when disjoint from previous 25 s, otherwise rolling | Reference |
| decay5 | B14.2 adaptive rate decays toward zero with time constant 5 s | Eligible |
| robust | Median of the 21 pairwise slopes through seven five-second block boundaries, held constant | Eligible |
| two_state | Robust slow rate plus the last five-second slope's departure from it, decaying with time constant 5 s | Eligible |
| confirmed | Apply the last five-second rate decaying to zero with time constant 5 s only when both last five-second rate intervals exclude zero with the same sign. Otherwise use zero. | Eligible |
| decay1, decay20 | Same as decay5 at one and twenty seconds | Sensitivity only |

A positive signed residual means the observed movement exceeded the prediction. For persistence, classify the latest five-second residual direction using its full uncertainty. Compare it with the future assisted residual interval at each horizon. Report unresolved history separately. Among directional starts count same sign, reversal and unresolved outcome. A single direction or magnitude change is insufficient to infer lasting drift. The gating rule withholds an extra correction, never a served clock value.

## Projection and age

For observed duration D, slow rate s, initial rate f and decay time T, integrate the rate over the whole interval.

```text
K(D,T) = T × (1 − exp(−D/T))
C(D)   = sD + (f−s)K(D,T)
```

Use integer femtoseconds and ppt. Divide rate products by 10¹². Keep the constant case exact. Use a fixed high-precision Decimal context for the exponential, enclose the result by adjacent representable values and check the rounded effective duration is within 1 fs. Bound the correction error from that approximation by |f−s| times 1 fs. Bound placement with the largest absolute applied rate at either end of the rate range, including the frozen adjustment in open mode. Add the B14.2 uncertainty term before taking an absolute upper magnitude. Score before point rounding. Compare error intervals with the 2 ppm diagnostic at the actual duration.

For a **conditional sensitivity**, use the B12 illustrative initial guard of 127,026 ns. E is the maximum of 2 ppm and the six prior blocks' uncertainty-adjusted discrepancies from s. Charge E × age and |f−s| × min(age,T) in a single outward ceiling. The latter follows from 0 ≤ K ≤ min(age,T). This deliberately conservative age calculation is monotone. Report the first invalid whole nanosecond, the count within the 400 µs cap and the count also containing measured movement within the proposed growth. Equality is allowed. This budget assumes future discrepancies remain within E. Demonstrate a counterexample. No projection, deadline or successful reconstruction becomes a live guarantee.

## Selection and independent checks

For each lane, require at least 20 common comparisons in each recording at both 5 and 60 s. Development requires six supported cells. For each eligible candidate require strictly lower absolute point p95, no larger upper p95, no worse maximum point magnitude and more paired wins than losses against the baseline **in every cell**. Ties fail strict criteria. Rank qualifiers by smallest worst absolute p95 across the decision cells, then by name. With none, retain baseline. Lock that choice before B9. Apply the identical per-cell rule to all twelve B9 cells. Report the fixed comparison matrix even if no development candidate qualifies. Do not choose a replacement on B9. No decision here authorizes promotion. Use nearest-rank whole-ns statistics and compare individual absolute errors before output rounding.

- Check sign symmetry, zero and limiting cases, contact of uncertainty intervals, fast reversals, unequal block durations, robust fits, missing power and late records, no target access, explicit fallback, empty support, one-ns aging boundaries, malformed input, artifact mutation and refusal to overwrite. Independently cross-check high-precision integration, persistence counts, budgets, B14.2 regression geometry and the selection decision.
- From `research/utc_quorum` run `python -B -m compileall -q .`, `python -B -W error -m unittest discover -s tests -t . -q` with the existing ARM64 compiler, the four frozen suites, pinned offline rehearsal, scoped Ruff and mypy. From the root check documentation, navigation, knowledge indexes, diagrams, TSF headlines, `python -B -m unittest discover -s tests -v` and `git diff --check`. Replay in a clean export. Preserve pre-existing comments, evidence, inputs and holds.
- Rollback is a scoped revert of this milestone with regenerated indexes. Restore only the touched handbook files after checking for later changes. No hardware, service or system state needs reversal.
