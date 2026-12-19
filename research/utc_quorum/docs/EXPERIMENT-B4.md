# B4.1 • Cost and adaptive observation of Windows adjustments

**17 December 2026. Frozen before implementation and field collection.** Baseline [PR 19 at 5da4a80](https://github.com/Protonmatter/wifi-hardware-time/commit/5da4a80af471e528e847f2123862bd4ac4f27a79). The collector must bind this file's bytes before sampling. Record any deviations, failed sessions or post hoc comparisons separately. This is an engineering study of one host.

## Decision

Can a lower-cost observation schedule preserve the local midpoint benefit seen with frequent adjustment updates? Compare the actual collector cost of a 4 Hz wall reader with no additional rate queries, four fixed spacings and a causal adaptive schedule. Do not change the existing default regardless of the outcome. Keep all measurements independent of the UTC vote, conditional endpoint arithmetic, radio screening, acceptance profiles and userspace clock. No production actuator is in scope.

B3 reported a lower p95 midpoint error with extra queries in both workloads, but measured no uninstrumented cost. The full B3 dataset is development data. In its eight records, 188 of 270 successive gaps between changed auxiliary ratios rounded to 1,000 ms at 50 ms resolution. A repeating update is a hypothesis. No schedule receives the next rate, a later wall value or a retrospective switch fit. The new recordings are the prospective test.

## Architecture and files

| File in research/utc_quorum | Responsibility |
|---|---|
| `clock_observer/polling.py` | Deterministic policy, rate comparisons, expiry and next deadline |
| `verification/cost_trial.py` | Explicit opt-in local runner, counter and sleep measurements, workload supervision and exclusive private receipts |
| `clock_observer/cost.py` and supporting evidence reader | Replay the native writer, validate chronology and policy, compute causal errors, costs, exclusions and policy decisions |
| `verification/verify_cost.py` | Independent reconstruction of deadlines, one-second errors, ranks and cost decisions |
| Tests under `tests/` | Synthetic policy, integrity, numerical, workload, availability and reference cases |
| README, local runbook, findings and generated indexes | Reproduction, operating limits, results and decision |

Preserve previous source bytes and command interfaces. Use Windows and standard-library Python 3.11 or later. Reuse v1 wall reads, B2's AC check and single-process worker, B3's time-of-availability semantics and the existing source pins. Use new code for this protocol. No optional dependencies for the runner or replay.

## Policies

Every arm makes one native seven-read wall group at 4 Hz, using the same v1 post-group rate query. The baseline adds no rate calls, including no guard. It still counts its waits and has the same process accounting boundaries. This is the cost baseline for this instrumented runner. The other arms include a guard query immediately before each native group. Periodic queries run inside waits. Prefer the next wall group when a rate deadline is within 0.5 ms of it. Never catch up by bursting queries after lateness. Restart scheduling at each rate return, including post-group returns.

| Policy | Behavior |
|---|---|
| base | No extra adjustment reads |
| ms50 | Poll after 50 ms |
| ms20 | Poll after 20 ms |
| ms10 | Poll after 10 ms |
| ms5 | Poll after 5 ms, as in B3 |
| adaptive | Start at 50 ms. After an observed change, use 5 ms near four predicted opportunities, otherwise 50 ms |

For adaptive, compare positive nominal/adjusted ratios exactly by cross multiplication. On a changed observed ratio, set the origin to its availability. Use windows from 80 ms before through 40 ms after each of origin + 1, 2, 3 and 4 seconds. The early allowance covers up to one quiet polling interval of detection lag and 30 ms of timing variation. If a quiet deadline crosses a window's opening, wake at the opening. Inside the window use 5 ms. Reset the origin on the next change. Forget it after the fourth window. A disabled, failed or invalid query clears state. Start afresh in each arm. These constants are design choices, not a clock guarantee.

## Trial order and resources

Run on AC on the same host and boot. Use 12 blocks, alternating existing desktop activity and a single CPU worker. Wait five seconds after worker readiness, or an equal wait on the desktop, before starting the block. Keep the same worker alive throughout the six arms of a loaded block. Give each policy a new 15 s native recording, 61 wall groups, 15 scheduled one-second intervals, and fresh policy state. Record cost and closure before moving on. Exclude setup, inter-arm verification and preconditioning from the per-arm cost. The order is a six-treatment Williams design for each workload.

Take the policy names in the table as indices 0 through 5. Start with [0,1,5,2,4,3]. For desktop blocks use cyclic index shifts [0,3,1,4,2,5] modulo six. For the corresponding loaded blocks add three to that shift, reversing the desktop order. Each policy appears in each position once per workload. Every ordered pair of distinct policies occurs once as adjacent arms within blocks per workload. Each policy has six runs and 90 scheduled seconds per workload. There are 72 arms, 1,080 measured seconds, 4,392 planned native groups and 30,744 bracketed reads, plus 60 seconds of preconditioning. Allow about 19 minutes plus setup and cleanup.

Keep the worker as one ordinary process hashing a 64 KiB zero buffer in batches of 512. Retain AC and parent checks, its 135 s deadline, and start, end, CPU, batch count and completion receipts. No affinity, priority, timer resolution, power settings, sleep, reassociation, service, clock, radio, ETW or external time requests. Stop on loss of AC, failed child, bad clock chronology, storage failure or cancellation. Keep incomplete evidence. No replacement of individual arms and no silent restart.

## Accounting

- Read the current collector's [process cycles](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryprocesscycletime) and [process CPU time](https://docs.python.org/3/library/time.html#time.process_time_ns) on both sides of the measurement. The primary cost is the counter increment divided by actual QPC duration, pooled as sums within condition. Include the v1 writer, polling, policy and in-memory timing instrumentation. Exclude the worker, replay and deferred serialization of sidecars. Account for the latter separately. Reject counter reversals. Preserve zero CPU increments. CPU time can be coarse. Do not convert cycles to milliseconds or battery energy.
- Record each requested sleep deadline and its actual return QPC. Count completed software waits per measured second, not hardware wakeups. Report p95 positive overshoot, native slot lateness, retained read width, delay to adjustment return, missed slots, rate changes, query counts, and bytes written. Track actual query gaps separately from desired delays. Do not promise the requested cadence.
- Report the full absolute cost and the difference from the baseline within each workload. The baseline lacks pre-read guards by design. Comparisons between policies are separate recordings. Workload blocks can differ in OS timing activity, and B4 cannot infer a causal change from pooled values alone.

## Replay and error model

Use new private directories, canonical records, schema versions, a plan sealed before the first sample, runner and policy source hashes, per-arm sidecar hashes and native completion digests, per-block receipts and a final digest over the ordered receipts. Confirm exact ordering, policy sequence, lengths, source bytes, common positive QPC frequency, unique identities, non-overlapping lifetimes, native power, warm-up, worker overlap, counters and receipt integrity. Check scheduled waits against the latest available state. Fail closed on altered inputs, impossible timestamps or unrecognized fields in new evidence. Cryptographic digests detect accidental changes. They cannot authenticate a deliberately fabricated set.

Form nonoverlapping scheduled one-second blocks with shared endpoints. Require all five native groups in one continuous epoch and a midpoint span in [0.95, 1.05] seconds. Enforce v1 read and state validity. For active policies require matching guard/post rates around the native groups, valid queries of at most 5 ms bracket width, and combined query gaps no larger than the intended interval plus 15 ms. Use the interval selected after the prior event, allowing a shorter deadline at a window opening. For the baseline use the native sequence and withhold a gap over 265 ms. Count every withheld second and its reason. Never discard an inconvenient high score. Report coverage by arm and cell.

For each accepted second, integrate the preceding positive nominal-to-adjusted ratio starting at the first retained wall midpoint once its initial query returns. Apply subsequent rate changes from query return only. Never consult the target wall value in prediction. Compare the proposed stream with the native sparse-only stream on the **same** retained endpoints in that arm. Measure signed wall movement minus predicted movement in integer femtoseconds, with exact rational integration and one final rounding. Rank absolute midpoint residuals by nearest rank ceil(0.95 n). Also report peaks. Compute conditional read-placement sensitivity using both endpoint brackets. Compare the two errors using the signs of their sum and difference over shared placements. Show definite wins, losses, ties and unresolved directions. No inference of effective transition timing from a later read.

For each sparse gap, compare guards and additional queries. Count a simple change only when one transition connects the two sparse rates. Bound its report-time window by the preceding query's beginning and the first new query's return. Retain ambiguous, hidden and invalid gaps. This is an interval for a reported value, not a physical switch timestamp. A plain baseline has no extra stream.

## Frozen decision rules

1. Require all arms and workload receipts, at least 13 of 15 eligible seconds per arm and at least 86 of 90 in each policy/workload cell. Withhold the overall decision if these evidence thresholds fail. Still report exclusions and valid cells individually. Keep every completed run in the denominator.
2. For an active policy to preserve midpoint benefit within a workload, require a strictly lower pooled p95 than its simultaneous sparse-only calculation, no higher peak, and lower per-arm p95 in at least four of six arms. For an overall positive result it must meet these tests in both workloads. The ms5 arm is the positive-control attempt and can fail. No equivalence is implied by a negative result.
3. For a lower-cost candidate also require at most half of ms5's pooled absolute process cycles per second and half its pooled software wait rate, in both workloads, with no more native missed slots than the baseline. Compare exact products before rounding. Zero reference cycles leave the cost comparison unresolved. Select the qualifying candidate with the lowest worst-case ratio of cycle rate to ms5 across workloads, breaking ties by table order. No automatic default change. Thresholds are engineering choices for this trial.
4. Separately thin the archived B3 query stream using only samples available at or after the simulated deadlines. Keep the original 5 ms observation stream as the dense reference and retain native pre/post guards. Report common-second coverage, midpoint p95 and selected query count. This is an explanatory replay of development data. No use of these results to tune the live decision or to infer native execution costs.

## Independent validation and boundaries

- Use a second implementation to derive the adaptive schedule from the observation history, recompute all accepted estimates, score extrema, ranks, acquisition costs and decision. Independently verify a repeated report is byte-identical. Include synthetic tests for boundary equality, cold starts, invalid data, missed queries, early worker loss, bad timing order, tampering, zero counts and a change that arrives after the prediction cutoff.
- An external UTC comparison requires contemporaneous, independently calibrated observations with QPC alignment, reference identity and uncertainty. The original project has no qualified reference link or authority to start a radio campaign. Reserve explicit unavailable results. Test an offline reference comparison on synthetic data with known common bias and timing uncertainty. Never substitute QPC, the same Windows time, the shared Wi-Fi hop or an unrelated recording for a physical reference.
- Check both hardware hold markers and run the B3 offline oracle, the existing synthetic station rehearsal, all frozen suites, module and repository tests, compilation, Ruff, mypy, navigation, index/diagram checks and Git whitespace checks. Confirm no estimator, acceptance, station reader or v1 writer changes. Inspect hosted checks on PR 19. Update the existing PR without merging. Add findings, reproduction steps and chart to the Obsidian handbook. Publish aggregates only.

## Operation and rollback

Use ordinary user permissions, Python 3.11+ and an existing private parent for new recordings. From `research/utc_quorum` on Windows, the first command intentionally runs bounded local CPU workloads. All subsequent commands use files only.

```powershell
python -B -m verification.cost_trial --execute --output runs/b4-001
python -B -m clock_observer.cost runs/b4-001 --output results/b4-001.json
python -B -m verification.verify_cost runs/b4-001 results/b4-001.json
python -B -m verification.cost_replay "<private B3 folder>" --output results/b4-development.json
```

Exit 0 means a completed diagnostic, including a negative decision. Exit 1 indicates a verifier discrepancy, 2 an input, API or storage error, 3 a hold or inadequate evidence. Stop the foreground collector with Ctrl+C. It owns only its worker. Keep partial directories for investigation. No service, settings or policy rollback is required. To remove the research changes, revert the B4 commits together and refresh the generated indexes.
