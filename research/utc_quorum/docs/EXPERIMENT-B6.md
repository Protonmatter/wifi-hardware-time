# B6.1 • Where does the Windows clock residual improve?

**17 December 2026. Frozen before implementation and new sampling.** Starting revision [58eee18](https://github.com/Protonmatter/wifi-hardware-time/commit/58eee18079693a2f2d6247d8ec691bdc0823eab3). Keep this file byte-for-byte reproducible. The collector records its SHA-256 with the design and source digests before recording. Label any later analyses separately.

## 1. Decision and prior evidence

B5's seven-read center lowered one-second absolute midpoint p95 from 186.8 to 112.3 ns on the desktop and from 194.6 to 114.6 ns under load. Both ends of each difference changed. A smoother reference can improve a score without improving the prediction. B5 also missed two control coverage minima and failed the loaded overall p95 rule. Preserve its failed verdict, both original control recordings and the original default.

B6 asks three questions in order.

1. With exactly the same rate returns, how much of the change comes from the starting estimate, the target used to score it and their interaction?
2. Does a better starting estimate predict a separate held-out Windows read? Can measurement uncertainty resolve the direction? How much read allowance is necessary for all the groups in a continuous segment to agree with one rate trajectory?
3. Can we compare both starting estimates to a calibrated external interval at the same QPC coordinate? Establish readiness separately. Shared-clock data cannot establish UTC, AP synchronization, firmware sampling or Wi-Fi path asymmetry.

The sole possible local recommendation is further independent evaluation. No result modifies the default observer, UTC vote, conservative bound, admission or station code.

## 2. Implementation and sequencing

Work in `research/utc_quorum` with the existing Python 3.11+ standard library. Keep older sources immutable so recorded digests still work. Sequence the changes as follows.

| Component | Responsibility and failure boundary |
| --- | --- |
| `docs/EXPERIMENT-B6.md` | Fix design, thresholds, math, controls and rollback. Copy the same bytes to the private report bundle. |
| `verification/placement_trial.py` | Opt-in read-only Windows field runner. Reuse the B5 clock with B4 adaptive scheduling, B2 worker, AC checks and v1 observation format. Seal ordered receipts. |
| `clock_observer/placement_evidence.py` | Verify source and receipt chain, chronology, AC, worker, rate calls, deadlines and v1 replay. Construct the seven-read stream and keep the witness separate. |
| `clock_observer/placement.py` | Exact paired predictions and intervals, group geometry, continuous-segment constraints and local decision. |
| `clock_observer/placement_report.py` | Offline report, ranks, exclusions, per-recording and workload results, input and analysis digests. |
| `verification/verify_placement.py` | Independent standard-library arithmetic using raw events and absolute clock intercepts. No production estimator imports. |
| `verification/placement_reference.py` | Optional independent interval comparison with a separate uncertainty for mapping onto QPC, exact identity, provenance and synthetic labeling. |
| `tests/test_placement*.py` | Synthetic positive and negative controls, missing or modified evidence, threshold boundaries, source isolation and end-to-end replay. |
| README, local clock runbook, findings and generated indexes | Publish reproducible methods and aggregate outcomes only. Update PR 19 without merging. Add the next numbered Obsidian chapter, chart, aggregate JSON and links. |

First replay the B5 primary and independent reports against their original digests. Check the two original acquisition holds and existing independent evidence. Check collector behavior with short private smoke trials before the one complete series. No changes to collector files or the plan during collection. Offline analysis can be developed while the sealed producer runs. Defer full suites, heavy batch replays and publication until collection finishes. Ordinary desktop activity remains uncontrolled.

## 3. Data collection and operating envelope

The user authorized B6 implementation and testing. This experiment uses local Windows read APIs and a bounded CPU workload. It makes no radio request, public time query, trace change, system adjustment, elevated call, power transition, affinity, resolution or priority change. Preserve the historical markers. No firmware or driver interaction.

- Six continuous 120 s recordings, each twice the B5 recording length. Use desktop, worker, worker, desktop, desktop, worker. Three paired blocks alternate which workload starts. Precondition each for 5 s. Allow 12.5 minutes plus setup and validation. This is one session, with three recording-level replicates per workload.
- Ordinary desktop means no extra experimental worker. Loaded means exactly one ordinary-priority local hashing child. Reuse the B2 worker's 64 KiB buffer, 512 hashes per batch and independent 135 s timeout. Require ready, complete overlap, positive work, clean stop and zero exit. No detached worker. Stop on AC loss or an operational failure. Preserve partial evidence and do not replace a bad recording.
- Schedule 4 Hz wall groups, 481 groups per recording, 2,886 total. Each group has eight ordered QPC-before, precise Windows time, QPC-after triples. Reads 1–7 are the estimation set. Read 8 is always last and is withheld from both estimators. This creates 23,088 planned reads and 720 one-second scores. A fixed last position can have different latency. It shares the Windows clock and remains a local control.
- Choose B4 adaptive polling for all six recordings. Its deadlines use reported rates and their availability alone. Ordinary spacing is 50 ms, with 5 ms bursts around four anticipated opportunities. Native guards and post-group calls remain. This avoids using either placement estimator to select the rate stream. Do not compare B5 costs or p95 to this different acquisition as a matched treatment.
- Every rate query has begin, return, raw frequencies, disable/error status and optional guard slot. Retain actual waits. Cap auxiliary calls and waits at 14,000 each per recording. Persist native files, rate and wait sidecar, monotonic brackets for process accounting and worker receipt per run.
- Store independent run IDs, positive common QPC frequency, protocol and source hashes, ordered digests and a final completion record. Demand canonical bytes and strict types. Reject swapped, truncated, overlapping, contradictory or unfinished series. Recompute every stored v1 point on its original eight observations. Then reconstruct all analysis epochs from the first seven alone. Never select the best of eight for B6 estimation. A hash verifies a binding, not authenticity.

## 4. Exact estimators and uncertainty

Use integer QPC ns, doubled midpoint coordinates and the existing f = nominal / adjusted empirical rate. Each change first enters the causal estimate on return. Work with exact fractions and relative wall readings. Round signed results once to nearest integer fs with ties to even. Round interval endpoints outward. A calculation unit conveys no physical resolution.

For group j, let m be the midpoint of the narrowest of the first seven QPC brackets, breaking ties by first position. For a triple [a,b] with value w and allowance e the feasible wall interval at m is

```text
[w - e + f(m - b), w + e + f(m - a)].
```

S uses the single narrowest reading. I uses the center of the intersection of those seven intervals. Use e = 100 ns per reading for the primary local analysis. Report feasibility also for e = 0, 50, 100 and 200 ns. An empty interval is unavailable. The same e expands every interval symmetrically and cannot move a feasible center. Do not treat smaller widths or repeated steady rates as proof of accuracy.

For each scheduled second use its first and last native groups A and B. Let M be the integrated elapsed wall time from mA to mB, initialized by A's post rate and changed only at subsequent query returns through B's guard. No target post return and no intervening wall correction may enter M. The four signed errors, target minus prediction, are

```text
SS = S_B - S_A - M         IS = S_B - I_A - M
SI = I_B - S_A - M         II = I_B - I_A - M
```

Always name the start first. Test the exact identity II = IS + SI - SS before rounding. For the absolute-error p95 values L, publish the two one-factor changes and the mean marginal reduction from each endpoint in both orders.

```text
start  = ((L_SS - L_IS) + (L_SI - L_II)) / 2
target = ((L_SS - L_SI) + (L_IS - L_II)) / 2
interaction = L_II - L_IS - L_SI + L_SS
```

Retain doubled fs for half units. Start plus target equals L_SS minus L_II. These describe the scoring calculation. They are neither causal treatment estimates nor independent observations.

## 5. Held-out and external controls

Predict at the eighth midpoint of B using the same causal rate returns, with no input from B's wall readings. S8 and I8 use A's S and I respectively. Score against the eighth value and record the full possible witness interval using its bracket and e. Predictions are two specified point estimates. For the comparison, vary one common target over that interval. If the two predictions coincide the result is equal. Otherwise the sign of the improvement can change only at their bisector. Require strict improvement throughout the interval for a resolved win. An endpoint tie is unresolved. Report absolute error p95, median, maximum, per-run direction, sign counts and nearest-rank lower and upper p95 using each witness interval. Also report the native transition and unchanged-rate subsets. This checks local prediction with a different read, without establishing a reference independent of Windows.

Independently look for a same-boot, calibrated external reference outside the shared hop. Accept only exact recording identity, trial digest, QPC frequency, target doubled coordinate and zero-based second. Require a matching provenance file with a bound digest, mapping and calibration evidence, separate path and an explicit per-observation nonnegative QPC-transfer allowance expressed in equivalent time ns. Expand the reference interval by that allowance exactly once. A bound on the reference clock alone does not cover its alignment. Reject missing, duplicate, contradictory, unbound, cross-recording or misaligned inputs. Emit signed prediction-minus-reference intervals, strict paired decisions, and separate synthetic/external labels. Do not use any target wall value to construct predictions. A declaration cannot certify physical provenance. Keep UTC accuracy null and campaign pass false, even in the presence of input. Without a real independent reference, validate the bridge on controlled synthetic observations and report the field comparison unavailable.

## 6. What can be constrained about the clock model?

The 100 ns read allowance and 100 ppm blind rate departure remain assumptions. Measure visible adjacent rate changes, counts above 100 ppm, query widths and return gaps. Record the smallest wall allowance consistent with raw triples within each group, and across a whole continuous segment. Include all eight readings for this retrospective diagnostic only. Do not use the diagnostic to change the primary sample or select a better threshold.

At a group midpoint let [l,h] be the intersection before adding read allowance, retaining l > h if necessary. The minimum symmetric read allowance there is max(0,l-h)/2. For a visible change from f to g between adjacent calls, the earliest possible change is the previous call's begin b and the latest is the current return a. Relative to applying the new rate at a, add the sorted endpoints of [0,(g-f)(a-b)] to the causal movement. Sum these signed ranges to obtain [dlo,dhi] between adjacent groups. Assume constant rate through each guarded group, no hidden switches or steps and at most one effective change between reported observations. Let successive switch times range independently. Overlapping brackets can relax ordering, so infeasibility is informative and feasibility is only a necessary condition.

Propagate unexpanded constraints over each segment.

```text
L_j = max(l_j, L_previous + dlo)
H_j = min(h_j, H_previous + dhi)
minimum uniform e = max across j of max(0,L_j - H_j)/2
```

An equal allowance e commutes with every max and min above. Keep negative widths until testing feasibility. Split at missing slots, invalid groups or queries, guard disagreement, late gaps, observed rate breaches and epoch boundaries. Include singleton segments and count rejected edges. Report the number of incompatible segments at each allowance, and the worst required e. A nonzero lower bound can falsify an allowance under the stated assumptions. Zero does not calibrate the host. Compare this result independently using absolute intercepts and pairwise constraints.

## 7. Admission, decision and verification

- All six receipts are mandatory. Score scheduled, non-overlapping seconds with shared boundaries and five consecutive first-seven groups in one valid epoch. Require a 0.95–1.05 s span, positive frequencies, enabled valid calls no wider than 5 ms, agreeing guards, and successive returns no later than the scheduled deadline plus 15 ms from the opening guard through the last post. Demand feasible starting and ending seven-read intersections at e = 100 ns. Require the witness width at most 250 µs. Count all exclusions. Native transition means more than one distinct post ratio among the five groups. Never use the target return to predict arrival.
- Require 114/120 eligible seconds in every run and at least 30 eligible transition and 30 unchanged seconds per workload for adequate evidence. Preserve the raw statistics if coverage fails. Use nearest rank ceil(0.95 n) and compare integers before display rounding. Pool observations within workload only. Adjacent seconds share endpoints. No independent-sample confidence claim.
- A local signal for further testing requires, in each workload, at least 5% lower I8 absolute p95 than S8 with a positive S8 p95, no higher median and strictly lower p95 in at least two of three runs. Report separately whether the upper I8 p95 is strictly below the lower S8 p95. No automatic promotion. No network, physical accuracy or calibration conclusion follows.
- The independent checker must reconstruct the schedule, classifications, factorial and witness scores, bounds, ranks, decision and consistency statistics from raw records after the primary integrity check. Require byte-identical repeated reports. Use synthetic controls for exact-rate changes, hidden bias, invalid and stale state, odd ticks, empty intersections, held-out isolation, tie handling, conflicting multi-group constraints, exact thresholds, malformed receipts, missing worker evidence, uncertainty expansion and reference rejection.
- Check Python compilation, focused and full module suites, frozen regressions, synthetic station rehearsal, Ruff, mypy, parent tests, generated indexes and diagrams, diff, both hosted workflows and handbook links. Preserve prior recordings and original hardware holds. Keep raw timestamps, endpoint identity, hardware artifacts and private paths out of Git and Obsidian.

## 8. Commands and recovery

From the module directory, use matching source bytes and an existing private parent. Only the first command starts native acquisition and bounded worker load.

```powershell
python -B -m verification.placement_trial --execute --output runs/b6-001
python -B -m clock_observer.placement_report runs/b6-001 --output results/b6-001.json
python -B -m verification.verify_placement runs/b6-001 results/b6-001.json
```

0 indicates a completed diagnostic, including a negative test of the hypothesis. 1 indicates an independent mismatch, 2 a refused input or operational failure and 3 an interruption, hold or insufficient evidence. Ctrl+C stops the foreground acquisition and cleans up its owned worker. Retain partial output and never reuse an existing destination. Rollback consists of reverting only the B6 changes and their generated indexes. The default observer and operating system require no restoration.
