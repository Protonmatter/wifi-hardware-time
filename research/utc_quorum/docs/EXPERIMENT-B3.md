# Experiment B3.1 • Windows adjustment transitions

**Protocol frozen 17 December 2026 before implementation and collection.** Baseline [PR 19 at 8617b48](https://github.com/Protonmatter/wifi-hardware-time/commit/8617b48036084a424fbf6e6b03a66c8951de825d). Archive this exact file with the runner and observer. Report any deviations separately. All collection is local, diagnostic and read-only with respect to the clocks.

## Motivation and questions

In B2 one second of 960 had a signed residual outside zero after read placement. Under a continuous clock with just one rate switch, its 77 reads admitted a change 18.1–47.5 ms before the first new value returned. A post hoc explanation of one extreme second cannot establish frequency, effective time or prospective improvement. The first loaded recording also had a lower p95 in all four pairs. Keep 4 Hz as the standard cadence.

1. Which timing information is exposed by the Windows query and the existing audit log? Can we narrow the interval in which a reported value changed by polling independently of the wall reads?
2. Do rate changes applied when their observations become available reduce one-second local error? A live estimator may use only information available by its target.
3. Can a continuous piecewise-linear history jointly explain multiple changes? How often does that model agree with rate observations withheld from the reconstruction and with wall readings left out of the fit?
4. Does the first-versus-second pattern persist at fixed cadence after worker or desktop warm-up?
5. Can the results be aligned safely with station TSF and the UTC quorum? Recheck holds, source pins and offline integration. Keep live station collection on hold unless its separate prerequisites are actually resolved.

## Evidence sources and limits

The [precise Windows adjustment query](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimeadjustmentprecise) reports the two frequencies and disabled state. The documented outputs have no transition timestamp. The [Windows time traceability description](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/windows-time-for-traceability) describes throttling of recorded frequency changes. Inspect the installed event metadata, channel availability and counts for system-time and frequency events during collection. Preserve missing, inaccessible or disabled logs as unknown. No log configuration changes. The absence of an event cannot rule out a rate change.

Use B2 to reproduce the earlier exception with its original files, then as historical context. Analyze a prospectively ordered B3 series. All QPC coordinates use the existing integer ns conversion. The local ratio f is nominal divided by adjusted frequency under the v1 empirical model. The fast query stream shares the same Windows source. It provides a separate sampling schedule, never an independent time standard. Do not infer AP, station or absolute UTC accuracy, firmware drain or a release decision.

## Files and compatibility

| Component under `research/utc_quorum` | Deliverable |
|---|---|
| `verification/transition_trial.py` | Explicit opt-in Windows collector, versioned design and completion receipts, supervised worker and clock-query sidecar |
| `clock_observer/piecewise.py` | Pure rational constraints, projections and held-out intervals |
| `clock_observer/transitions.py` | Evidence validation, sparse and dense as-of estimates, withheld observations, statistics and offline CLI |
| `verification/verify_transitions.py` | Separately implemented difference-constraint oracle and causal arithmetic checks |
| `tests/test_transitions*.py` | Positive, adversarial, metamorphic and integration tests with synthetic inputs |
| `docs/LOCAL-CLOCK.md`, `docs/FINDINGS.md`, README and generated indexes | Runbook, decision record, measurements and limitations |

Use standard-library Python 3.11+ only. Reuse the v1 writer, default policy, B2 AC guard and bounded worker. Leave the v1 model, raw record semantics, B1 and B2 sources, production network evaluator, conservative endpoints and pinned station code unchanged. No SDK, driver, policy, system clock or sampling-default change. No network probe. Never launch a sampler from a clean clone to escape an acquisition hold.

## Prospective schedule

One Windows host and boot on AC. Each recording lasts 60 s at 4 Hz with seven bracketed precise wall reads, 241 planned groups and 60 one-second blocks. Divide the continuous recording into 0–30 s and 30–60 s halves, with no process or clock restart at the boundary. This isolates cadence from elapsed position. It does not replicate B2's two separate one-minute processes. Workload alternates, and each workload has two direct starts and two preconditioned starts in a symmetric order.

| Recording | Workload | Precondition before collection |
|---:|---|---:|
| 1 | Existing desktop | 0 s |
| 2 | One CPU worker | 20 s |
| 3 | Existing desktop | 20 s |
| 4 | One CPU worker | 0 s |
| 5 | Existing desktop | 20 s |
| 6 | One CPU worker | 0 s |
| 7 | Existing desktop | 0 s |
| 8 | One CPU worker | 20 s |

The 20 s interval is a fixed wait after worker readiness or an equal desktop wait. It preconditions elapsed workload, not an oscillator or a separately measured thermal state. Direct starts still include setup. Target 480 measured seconds, 80 preconditioning seconds and 13,496 wall reads. One worker at a time, ordinary priority, in-memory SHA-256 with a 135 s independent deadline. Require readiness and receipts bracketing collection. Stop on loss of AC, worker failure, reversal, capture failure or cancellation. Never retry selectively. Preserve partial folders. There is no forced sleep, power switching, roam, restart, elevated trace, firmware request or WLAN change.

## Recording contract

Use a new private parent for the trial. Write the immutable plan and source digests before the first reading. In the v1 source's sleep periods interleave an additional read-only adjustment query approximately every 5 ms. Bracket each query with QPC and preserve both raw frequencies, the disabled flag and API error. Query immediately before each seven-read group as a guard. Retain the usual v1 post-group adjustment. The v1 model receives only its usual observations. Avoid catch-up bursts. This fast observer may alter scheduling. No claim about uninstrumented energy cost follows.

Keep each run's native plan, observations, completion, supplementary queries and receipt. Bind them with SHA-256, schedule, workload, QPC frequency and ordered time ranges. Reject malformed, missing, duplicate, changed, mismatched or overlapping evidence before any aggregate decision. Verify source hashes and replay every v1 point. Preserve excluded blocks, reasons, bracket widths, availability delay, worker intervals, scheduled and missed slots. Reject mixed power or unsupported clocks. Never convert missing rates into zero. All diagnostic outputs are exclusive creations. Hashes are integrity checks, not authentication against a malicious producer.

## Causal comparison

For each scheduled one-second block use the same endpoint observations at both cadences. Require all five native groups with a single valid epoch and a 0.95–1.05 s midpoint span. Keep the original v1 midpoint-based integral as a reference. For the primary two as-of calculations initialize the measured starting wall anchor with its returned rate when it becomes available. Integrate that initial rate from the anchor midpoint. Thereafter propagate the old rate through each new query's availability and use the new rate only from then on. Stop at the final midpoint. Exclude queries available later. The target wall reading is used to score the estimate, never to predict it. This tests a continually updated estimate at the target, not a one-second-ahead open-loop forecast.

- Sparse input uses only the native post-read rates. Fast input additionally uses the extra query returns and pre-read guards.
- Require valid input, uninterrupted freshness and no gap over 20 ms in the combined stream, including distance to the target. Individual fast query brackets over 5 ms invalidate that comparison. Require pre/post agreement on the rate around each wall group for the primary comparison. Report all withheld or ambiguous groups.
- Retain exact arithmetic using fractions or conservative integer rounding. Record signed residual and endpoint placement sensitivity. With availability times fixed, the two endpoint coefficients of a residual are the initial ratio and the negative final ratio if no update occurs inside a read bracket. Refuse ambiguous placement across a bracket. Preserve the v1 reference interval separately.
- Use nearest-rank p95 of absolute signed midpoint residuals, peak magnitude, paired direction counts and coverage by recording and workload. Require at least 57/60 usable seconds per recording. For a positive result require lower pooled p95, no larger peak and lower p95 in at least three of four recordings in each workload. Retain negative and insufficient results. Compare the two halves separately within each recording when both have at least 28 supported seconds. The order check is descriptive. It cannot identify warm-up causality.

## Retrospective reconstruction

Partition each recording into six nonoverlapping ten-second spans of 41 groups with shared endpoints. No fit crosses a native discontinuity, invalid sample, missing slot or expired state. Each maximal run of equal observed sparse ratios forms one segment. Assume continuity, no hidden changes or steps, exactly one switch between distinct adjacent segments, and that each group's wall reads belong to its reported rate. Evaluate e = 0 ns as primary, then e = 100 ns per wall value as a declared sensitivity check. Do not select the tolerance by outcome.

Use relative wall and QPC coordinates. For an observation W bracketed in [a,b], the line W = f q + c permits c in [W − e − f b, W + e − f a]. Intersect all seven constraints in each included group. For consecutive segments j and k, continuity gives c_k − c_j = (f_j − f_k) τ. Bound τ between the last old query's return and the next group's first read, conditional on that ordering. Sort both products for negative changes. Never substitute query return for effective time. Reject empty boxes or empty joint constraints.

Propagate the reachable intercept interval forward from the first segment, then backward from the last. For an edge, intersect its allowed difference with the right suffix interval minus the left prefix interval. Divide by the signed rate difference, sort and round displayed times outward. This enforces consistency through shared segments. A local two-line solution alone need not satisfy the entire chain. Report switch widths and how often the joint constraints narrow the observation gap. Distinguish an interval left essentially unchanged from a localized switch.

Use additional queries only **after** fitting. Compare each inferred switch interval with the separate interval from the last old query's beginning to the first new query's return. Flag stale support, guard disagreement, reversals, extra hidden transitions and intervals with no comparable switch. Also count excursions returning to the same sparse ratio. Do not silently intersect either interval to make them agree. Compatibility is conditional evidence only. The query may lag the effective rate.

For independent wall checks, omit every half-second group in the ten-second span from intercept fitting. Retain its sparse rate and QPC coordinates. Propagate constraints across a segment with no training wall value from the anchored neighbors. Compare each omitted group's seven possible intercepts jointly against its feasible range. Count unevaluable and infeasible cases separately. Mask only after v1 admission. Keep retrospective fits out of predictions, the UTC vote and every acceptance verdict.

## Verification, delivery and rollback

First reproduce B2's exceptional second and baseline offline tests. Use deterministic synthetic clocks covering exact known switches in both directions, multiple changes, an empty local or joint fit, signed slopes, exact boundary contact, holdouts, gaps, stale state, late API results, order reversals, power changes, damaged hashes, invalid columns and interruption. Prove a changed future cannot change an earlier causal prediction. Check exact extrema with a separately written shortest-path difference-constraint solver. Recompute all admitted one-second scores from raw observations without calling the estimator. Require identical repeated reports and no discrepancies. A mismatch blocks the result until explained.

From the module run `python -B -W error -m unittest discover -s tests -t . -q`, replay B2 and check the pinned four-series rehearsal. From repository root run `python -m compileall -q research tests` and `python -B -m unittest discover -s tests -v`. Run the four frozen suites, Ruff and mypy on runtime and verification code, documentation and diagram checks, knowledge index regeneration and check, `git diff --check` and hosted Windows/Linux jobs. Compare the original source and hold-marker hashes at completion. Update PR 19 without merging and publish aggregate findings and limitations to Obsidian. Keep raw timestamps, machine identifiers, traces and private markers local.

### Operator sequence

Use an existing private parent and fresh destinations. The first command intentionally starts the bounded CPU workloads. The other two commands are offline.

```powershell
python -B -m verification.transition_trial --execute --output runs/b3-001
python -B -m clock_observer.transitions runs/b3-001 --output results/b3-001.json
python -B -m verification.verify_transitions runs/b3-001 results/b3-001.json
```

Exit 0 indicates a completed diagnostic, including a negative scientific result. Exit 1 means an independent verification mismatch. Exit 2 indicates malformed inputs, setup or storage errors. Exit 3 means a hold or inadequate evidence. No outcome authorizes acquisition. Interrupt with Ctrl+C. The bounded supervisor cleans up its worker. Retain partial records separately. To roll back, revert the B3 changes and regenerate the indexes. No Windows or network settings require restoration.
