# Experiment B5.1 • Observation deadlines from an uncertainty budget

**Frozen 17 December 2026 before implementation or sampling.** [PR 19 starting point](https://github.com/Protonmatter/wifi-hardware-time/commit/74d90bf41dc35ababdf772187ce80649eb23d8cd). Preserve these bytes. A protocol digest, schedule and source hashes precede collection. Analyze all completed arms under these rules. Label additional analyses separately.

## Decision and scope

B4's adaptive policy used roughly 40–42% of the fixed 5 ms collector cycles. Its 95th-percentile change window was about 50 ms, and the 15 s recording p95 was just the maximum. One recording failed coverage. Reproduce that status as a regression. Do not replace its failed arm or tune the new policy on B5 outcomes.

Test a local uncertainty deadline combined with B4's phase predictor. Keep the existing 4 Hz, seven-read wall observer and its causal model intact. Compare the B4 adaptive and fixed 5 ms controls with the new policy under ordinary desktop and single-worker conditions. Score whole seconds and seconds with observed transitions separately. Test whether the intersection of wall-read constraints reduces read-placement uncertainty. No field result changes defaults, steers Windows, narrows the independent network bound or qualifies radio, AP or UTC timing.

## Components

| Component under `research/utc_quorum` | Responsibility |
|---|---|
| `clock_observer/budget.py` | Exact read intersection, causal outstanding error allowance, deadlines and exposure audit |
| `verification/budget_trial.py` | Opt-in bounded collection, extra rate queries, actual wait returns, worker and process receipts |
| `clock_observer/budget_evidence.py` | Version, source and input binding, continuity, arm order, deadline and accounting validation |
| `clock_observer/budget_report.py` | Common-read predictions, transition and stable subsets, placement sensitivity, timing, cost and decision |
| `verification/verify_budget.py` | Independent arithmetic, reconstruction, endpoint checks, pooled statistics and decision |
| Reference bridge and tests | Compare reviewed external intervals if available. Keep simulation separate. Test negative and positive controls. |
| Existing runbook, findings and generated indexes | Commands, decision, field results and limits. Update the same PR and the numbered Obsidian handbook. |

Use standard-library Python 3.11+ on Windows. Reuse the immutable v1 reader, B2 AC guard and supervised worker, B3 query interface and B4 phase schedule and accounting methods. Bind all dependencies used by the recording. Do not edit previous recording or scoring code to enable the experiment.

## 1. Measurement and read placement

Use QPC ns throughout with doubled coordinates for half ticks. For positive nominal N and adjusted A, use f = N/A, the v1 empirical rate. The reported value can first affect the estimator when its query returns. A usable native group has seven ordered QPC-before, precise Windows time, QPC-after triples and agreeing valid pre/post ratios. Assume a continuous wall and this rate throughout that short group. Use the same nominal wall-value allowance e = 100 ns on every read for scheduling and placement comparisons. This is a sensitivity assumption. Also report the zero-added-allowance case offline.

For each triple [a,b] and wall value w, project onto the narrowest read midpoint m. The possible wall value there lies in

```text
[w − e + f (m − b), w + e + f (m − a)].
```

Intersect all seven intervals. Keep the narrowest single-read interval as the matched reference, using the same e. The intersection's center is the experimental anchor. Its outward half-width rounded up to whole ns is U0. Preserve empty intersections as unavailable and count them. Never substitute zero or drop inconvenient readings. Compare exact centers and widths using relative coordinates to avoid rounding away sub-microsecond differences. A narrower conditional interval alone cannot prove improved accuracy.

## 2. Deadline model and its assumptions

Set a **5,000 ns local budget B**, **100 ppm unobserved rate allowance R** and **1,000,000 ns scheduling reserve J**. The B4 p95 sleep overshoot was around 0.6 ms in the adaptive and fixed 5 ms arms. J is an allowance for dispatch and read latency, not a guaranteed maximum. These are declared engineering parameters. No parameter is calibrated by this trial.

Let a query have QPC bracket [b_i, a_i] with return a_i and rate f_i. Between a_i and the next return, use

```text
U(t) = U0 + D + ceil(R × (t − b_i) / 1,000,000) ns.
last_safe = b_i + floor((B − U0 − D) × 1,000,000 / R)
target = last_safe − J
```

D starts at zero at each accepted wall anchor. At a new return charge D by ceil(abs(f_new − f_old) × (a_new − b_old)) ns. This covers the completed interval's possible delayed change under the following assumptions. Each effective rate is seen during its own query bracket, the rate is piecewise constant, and at most one change occurs between observations. Equal sampled ratios must have no hidden excursion. No step is allowed. R must cover the maximum departure from the last observed ratio while blind. Effective update times and undetected excursions are unobserved. This is a conditional estimate of local exposure.

A rate reading cannot reset accumulated past error. Carry the charge through every extra query. A valid native post-group reading reanchors the local budget from fresh wall evidence. A missing or invalid query clears trusted state. A changed rate over R is an explicit assumption breach, including the preceding gap. Withhold support until a fresh valid wall anchor. A read stall, invalid group, time step, power change or missed slot cannot bridge a prediction. Keep native v1 epoch flags.

Use the exact B4 adaptive deadline as a second cap. It polls every 50 ms except near the next four predicted one-second opportunities after a reported rate change. Its 5 ms bursts span −80 to +40 ms. The B5 proposal is the earlier of that deadline and the uncertainty target, with a minimum 5 ms interval after return. While the budget is unavailable or exhausted, request 5 ms and retain the unavailable time. Honor the native wall deadline first when within 0.5 ms. Never reissue missed work in bursts. Scheduling is best effort.

For **all three** policies compute the same shadow budget offline. Count observed QPC time from the first native return through the last. For each successive pair of query returns, count the portion at or before last_safe with valid state. Separately count time past the deadline, unavailable state and intervals invalidated by a visible violation. Keep the entire denominator. Exclude no over-budget exposure because its error score was declined. Report worst excess, deadline clipping, invalid anchors and changes outside R. This tests a design assumption. It does not bound UTC or the absolute error of the unreset one-second estimator.

## 3. Prospective order and resource limits

One Windows host on AC. Use three policies, each in three 60 s recordings per workload, for 18 recordings. Each recording has its own five seconds of preconditioning after setup or worker readiness, fresh schedule and exclusive files. The three rows per workload form a Latin square. Each policy occupies each position once per workload. Reversing the other workload balances adjacent directions across the whole experiment. This is a single session, not a population study.

| Block | Workload | First | Second | Third |
|---:|---|---|---|---|
| 1 | Desktop | adaptive | budget | ms5 |
| 2 | One worker | ms5 | budget | adaptive |
| 3 | Desktop | budget | ms5 | adaptive |
| 4 | One worker | adaptive | ms5 | budget |
| 5 | Desktop | ms5 | adaptive | budget |
| 6 | One worker | budget | adaptive | ms5 |

Plan for 1,080 one-second scores, 4,338 native groups and 30,366 bracketed reads. Allow 19.5 minutes plus setup, replay and persistence. Count collector process cycles, process CPU time, completed software waits, actual return spacing, native slot lateness, read width, extra queries, output sizes and deferred write cost. The primary acquisition cost excludes worker, setup, replay and sidecar persistence. Report both the physical units and the cycle and wait ratios to ms5. Wait counts cannot establish physical wakeups or energy.

One ordinary-priority child per loaded recording, hashing a 64 KiB local buffer in batches of 512. Require readiness, AC, nonzero CPU time and batches, complete overlap, clean exit and an independent 135 s deadline. Stop the entire series on worker failure, lost AC, filesystem failure, cancellation or counter reversal. Never resume or replace an individual recording. No service, driver, firmware, clock, registry, sleep, roaming, timer-resolution or priority changes. No public time query or new hardware session.

## 4. Integrity, scoring and decision

Require the declared schedule, source and plan hashes, all ordered receipts, canonical fields, positive common QPC frequency, distinct identities, non-overlapping lifetimes, bracketed counter snapshots, guarded native groups, sidecar digests, replayed deadlines and validated worker receipts. Recompute every v1 point and verify actual waits against the policy state before each call. Reject changed, absent, contradictory or reordered evidence. Hashes do not authenticate a fabricated bundle.

Use non-overlapping scheduled seconds with shared endpoints. Require all five native groups in one valid epoch, midpoint span 0.95–1.05 s, agreement between guard and post-group rates and usable queries no wider than 5 ms. Reject gaps longer than the scheduled interval plus 15 ms. Use the same eligibility rules for all policies. Do not exclude a second simply for budget exhaustion, a visible R breach, or a failed intersection. Count those separately. Retain the native timing score wherever its inputs are valid.

The primary error uses the B4 narrowest read midpoints. Compare sparse-only and policy estimates on identical endpoints within each recording. Initialize at the first anchor once its rate is available, apply later changes only from each return and stop at the final midpoint. No future correction. Use exact rational arithmetic and a single final rounding to integer fs. A transition second is one with at least one changed ratio among its five **native post-read** observations. The last rate may classify the second but cannot predict its own preceding interval. Report stable, transition and overall absolute midpoint p95, peak and coverage. Use nearest rank ceil(0.95 n). Retain paired direction sensitivity using shared endpoint placement. Separately assess the intersection estimator on matched valid endpoints and compare its error interval with the single-read method on the same uncertainty assumptions.

1. Evidence requires all 18 receipts, at least 57 of 60 eligible seconds in every recording, and at least 20 eligible transition seconds per policy and workload. Otherwise return insufficient evidence while preserving every valid result.
2. In each workload the budget arm must cover at least 99% of measured time under the conditional allowance. Its unsupported time fraction must be at most half that of B4 adaptive, including unavailable time. Use exact fractions. If adaptive has no unsupported time require none in B5. No visible rate allowance breach is acceptable for a positive decision.
3. Within each workload the budget arm must have lower transition p95 and no higher overall p95 than its matched sparse calculation. At least two of three recordings must lower overall p95. Report peaks and the two controls even when the rule fails.
4. Require no more than 60% of ms5's pooled cycle rate and wait rate in each workload, no more missed native slots than adaptive, and positive reference accounting. Compute ratios by integer products before display rounding.
5. All conditions must pass for a follow-up recommendation. No automatic default, synchronization, hardware release or UTC claim follows. Check sensitivity to B = 1, 5 and 10 µs and R = 50 and 100 ppm on the same measured observation times. Alternate budgets are descriptive shadow scores only. Do not infer their native cost.

## 5. Independent evidence and radio readiness

Use an independent, standard-library verifier without production scoring imports. Derive deadlines and exposure directly from raw records. Reconstruct residuals by superposition or equivalent independent integration, check four shared endpoint corners, intersection bounds, ranks, totals and eligibility. Require identical repeated reports. Synthetic tests must cover known switches, invalid/zero frequencies, a hidden excursion, accumulated debt, an expired budget, exact thresholds, a missing guard, stale state, reversal, tampering, missing worker evidence, causality and an independent clock with known bias. Reproduce B4's decision and the pinned station rehearsal.

Look for a contemporaneous independent reference with documented provenance, calibration, QPC alignment and a separate path. Extend the B4 offline comparison for the new recording contract and exercise it with controlled synthetic observations. Reject claims from unmatched recordings, unreviewed calibration or shared paths. Keep UTC accuracy unqualified without a real independent measurement. Review the two original acquisition holds and the documented persistent sampler prerequisites. Preserve both markers. Recheck the stored evidence and exact session names where accessible. Provide a separate go/no-go summary. Do not treat preflight or historical cleanup as permission to start ETW or issue a device command.

## 6. Commands, validation, delivery and rollback

Run from `research/utc_quorum` with standard-library Python 3.11+ on Windows, ordinary user permissions and existing private parent folders. Only the first command samples the host and launches bounded CPU work.

```powershell
python -B -m verification.budget_trial --execute --output runs/b5-001
python -B -m clock_observer.budget_report runs/b5-001 --output results/b5-001.json
python -B -m verification.verify_budget runs/b5-001 results/b5-001.json
```

Exit 0 means a completed diagnostic including a negative result, 1 an independent mismatch, 2 invalid input or operational failure and 3 a hold or inadequate evidence. Use fresh paths. Stop the foreground runner with Ctrl+C. It cleans up the owned worker. Preserve partial evidence. Roll back only B5 code and its regenerated indexes if necessary. No OS rollback is needed.

Run `python -m compileall -q research tests`, nested and parent unittest suites, frozen checks, Ruff, mypy, documentation/index/diagram checks, whitespace and source-digest comparisons. Inspect both hosted platforms. Update the existing PR without merging. Update Obsidian with aggregate evidence, chart, decision and limitations. Keep precise timestamps, private identities and radio records outside the public PR and handbook.
