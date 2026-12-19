# B7.1 • Read order, spacing, power state and reference resolution

**Frozen before implementation or sampling, 17 December 2026.** Start at [129b4b4](https://github.com/Protonmatter/wifi-hardware-time/commit/129b4b4e8f519d19886d01828137fc0a88752feb). Bind these exact bytes, the schedule and acquisition source digests before the first observation. Label additional analyses separately. Preserve the B6 inputs, outputs, decisions and acquisition holds.

## 1. Purpose and decisions

B6 found that the seven-read starting estimate lowered p95 against an eighth Windows timestamp by 1.20% on the desktop and 17.58% with a worker. Zero pairwise orderings were robust to all allowed witness placements. Changing the scoring read retrospectively moved the desktop reduction from −6.56% to +15.46% at different positions. Do not select a favorable position from that result.

B7.1 tests a preassigned, balanced scoring position. It examines the first-read bracket, whether the later reads depend on intentional spacing, and whether the two starting methods differ on disjoint scoring groups. B7.2 records natural power behavior in a separate passive stream. B7.3 quantifies the combination of external clock and transfer uncertainty needed to separate the two predictions, and tests a reference bridge.

These are local research diagnostics. No result changes the observer, time settings, station implementation, rate or NTP vote, independent bounds, eligibility policy or network pacing. No live radio, public time polling, device control, trace, forced power change, timer resolution, priority or affinity change. No installation, administrator rights or external dependency. A small paired improvement is not a UTC measurement.

## 2. Implementation sequence and responsibilities

Use standard-library Python 3.11+ in `research/utc_quorum`. Add isolated files. Preserve producer and analysis bytes from prior experiments.

| Step | Files or existing interface | Contract |
| --- | --- | --- |
| 1 | `docs/EXPERIMENT-B7.md` | Record the full design, gates, limits, timing and rollback first. Recheck the baseline, B6 hashes, independent input inventory, holds and PR. |
| 2 | `clock_observer/power.py`, `verification/power_watch.py` | Two fixed Windows read APIs, raw values and return brackets, bounded standalone or concurrent collection, independently sealed evidence, replay and status boundaries. |
| 3 | `verification/order_trial.py` | Fixed balanced schedule, eight-read groups, timing evidence, guarded Windows acquisition, one supervised hashing worker in each loaded run. Bind a concurrent passive session. |
| 4 | `clock_observer/order_evidence.py` | Strict native reconstruction, checksums and chronology. Use B6 native checks and B5 schedule replay. Separate estimation, scoring and status inputs before use. |
| 5 | `clock_observer/read_order.py`, `clock_observer/order_report.py` | Exact point and interval scoring, workload and order effects, CPU and scheduling summaries, resolution limits, threshold and decision. |
| 6 | `verification/order_reference.py` | Optional independent calibrated UTC samples at the exact assigned coordinate, provenance and distinct mapping uncertainty. |
| 7 | `verification/verify_order.py` | Independent standard-library audit of order, intervals, power coverage, estimator, effects, ranks, resolution and decision. |
| 8 | `tests/test_order*.py`, `tests/test_power*.py` | Deterministic end-to-end bundles, known biases, exact cutoffs, changes, malformed records, timing limits and replay failure controls. |
| 9 | README, local runbook, findings and generated knowledge indexes | Publish code and aggregate findings to PR 19 without merging. Update the same numbered Obsidian handbook, evidence map, chart, data and reproduction steps. |

First test short examples for both spacing modes, worker cleanup, passive status recording and refusal to reuse an output. Keep the acquisition modules immutable during field collection. Development of offline readers may proceed during acquisition. Defer full regression suites, heavy analysis and publication until the foreground study finishes. Verify a second replay from the published bytes.

## 3. Experimental design

### Six native periods

One Windows host on continuously reported AC during strict collection. Use desktop, worker, worker, desktop, desktop, worker as in B6. Use three 120 s recordings per workload and 5 s of preconditioning per recording. The standard worker hashes a local 64 KiB buffer in batches of 512, checks AC and parent liveness, and has an independent 135 s cap. Require positive CPU and work, complete overlap, readiness, stop receipt and zero exit. No worker in desktop periods. Desktop activity is uncontrolled. Allow about 12.5 minutes plus setup and verification. No settings changes.

Read 481 groups per recording on the 250 ms grid. Preserve all eight QPC-before, precise wall, QPC-after triples per group, the adjustment call bracket and raw frequencies, unbiased interrupt time, observed power and CPU utilization. Keep the B4 adaptive adjustment schedule, including a pre-read guard, a post-group return, phase polling and the 0.5 ms wall-priority margin. Record requested and actual waits, extra calls and process accounting. Use a 14,000 limit each for auxiliary queries and waits per recording. Never issue catch-up bursts.

### Non-overlapping, balanced scoring

For prediction k = 0 through 95, use groups 5k through 5k+4. Predict for one second from the starting group. The next prediction starts one group after the prior target. No group serves as both a scoring target and a starting estimate. Slot 480 is an unscored closing observation. No prior target read enters a subsequent anchor. Consecutive observations can still be statistically dependent.

Only the eight reads of group 5k+4 receive a treatment. Hold all other groups in ordinary back-to-back mode. At each target designate exactly one of the eight positions as the score before sampling. Use each combination of two spacing modes and eight positions exactly once per successive block of 16 predictions. For reproducibility, sort the 16 combinations by the SHA-256 bytes of the UTF-8 strings

```text
B7.1|run|block|gap|position
```

Replace the four variable fields by decimal 1-based run, zero-based block, requested gap in ms (0 or 1) and 1-based read position. Use the numeric combination for a tie break. This deterministic pseudorandom permutation fixes the order irrespective of later outcomes. Persist the expanded sequence. Independently reconstruct it on replay. No adaptive choice of position or spacing.

- Burst mode makes consecutive reads without a requested wait.
- Spaced mode asks for 1 ms of sleep **outside** each QPC bracket, between successive reads. Never sleep before position one. Measure every realized inter-read gap from the previous bracket end to the following bracket start. A sleep request makes no guarantee about the duration. Preserve very long waits and insufficient separation in diagnostics. Reject a spaced sample sequence inconsistent with the requested lower bound.
- The chosen position is always read normally. Selection is offline. For epoch reconstruction remove it from the target group before choosing the narrowest of the remaining seven. For non-target groups always use the first seven. Preserve and verify the original eight-read v1 points separately. Starting estimates and integration use zero target wall values. Use the remaining target observations only for continuity checks.

The plan yields 2,886 groups, 23,088 wall reads, 576 predictions, 144 per workload and spacing, and 18 per workload, spacing and position. Each target contributes once. Do not count the seven other positions as seven independent trials.

## 4. B7.2 passive status observation

Use a separate local process at 4 Hz. Stagger its launch from the wall observer. It can also run separately without a worker for 1–900 s. Link the concurrent session to a fresh trial identity by hashing the prewritten trial, verify QPC frequency, and retain start, final and completion evidence. The parent waits for readiness. Request a final status after the last group. On a strict hold stop the owned worker and close the passive process while preserving its independent evidence if possible. The passive process checks its parent and a finite deadline. Never leave a resident observer.

Bracket each call independently in QPC ns. Use the raw [Windows power status](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-system_power_status) for AC line, battery flags, charge percent and system status. Read only [SystemBatteryState](https://learn.microsoft.com/en-us/windows/win32/api/powerbase/nf-powerbase-callntpowerinformation) with a null input. Retain the external-power indication, battery presence, charging, discharging, capacity, remaining capacity and raw rate. Interpret the [reported rate](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-system_battery_state) as a signed 32-bit number in mW and preserve the original bits. Withhold sentinel or absent rate values. Record failure status and null values on unavailable reads. Never call a setter. Do not infer charging mode or physical cable state.

Assign each observation to a status epoch. Split on a change in external-power indications, presence, charging, discharging, battery or saver flags, unknown or failed status, disagreement between power indications, overlapping or stale sampling. Changes in capacity, percent or rate alone are descriptive. Require each call no wider than 25 ms, at most 500 ms between successive combined returns, no missing sample index and monotonically ordered calls. Keep transition brackets from the preceding query start through the new return. Count observed transitions separately from unavailable or stale boundaries. An apparent transition is bounded by the samples only under an observability assumption. Sub-sample changes may be missed.

For an admitted one-second prediction require a completed passive sample at or before the starting guard, a new sample starting at or after the final adjustment return, and uninterrupted valid reported AC in one epoch throughout. Both endpoints must be within 500 ms of their respective bounds. Never interpolate a gap. The original strict AC worker and native sample checks still stop the entire series on unknown or non-AC status. Keep incomplete attempts separate. Never stitch or replace a bad run. If a fresh retry is needed, start the entire unchanged schedule in a new folder after stable reported AC. Retain any interrupted power series with its own status.

## 5. Prediction, latency, admission and decision

Use QPC ns, doubled midpoints and exact fractions. Let f be nominal divided by adjusted frequency. At the narrowest starting read's midpoint m, a read with value w and bracket [a,b] contributes the feasible interval

```text
[w − e + f(m − b), w + e + f(m − a)]     e = 100 ns
```

The single prediction starts at the narrowest read value. The intersection prediction starts at the center common to all seven. Apply subsequent returned rates only when available through the target guard. Never use the target adjustment post to predict itself. This assumes constant rate during each guarded group. For the assigned target use its own QPC midpoint and observed wall value. Record signed observed minus predicted errors, once-rounded to integer femtoseconds with ties to even. The possible target radius is f times the bracket half-width plus e. Round interval endpoints outward. Both predictions face one common target. Require strict ordering over that interval for a resolved win or loss. Equal predictions are identical. A bisector tie is unresolved.

Per prediction require five consecutive groups in one valid analysis epoch, valid start intersection, 0.95–1.05 s from starting midpoint to the designated midpoint, enabled positive adjustment ratios, query widths at most 5 ms, matched guard and post rates, returns no more than 15 ms past their adaptive deadlines, witness width at most 250 µs, and power coverage as above. Count one explicit reason per declined prediction. Report raw target latency separately, including declined cases. Never remove a late or large error to improve a statistic.

Use nearest rank ceil(p n) throughout. For each workload and spacing, report per-position p50 and p95 bracket width, actual inter-read gaps, group duration, first-read start lateness relative to the native grid, preceding CPU utilization, and rate changes. The CPU value from the previous native group is a lagged host utilization sample. Analyze lower and upper CPU quartiles of available target observations within each cell, breaking ties by run then k. Report the CPU ranges, first-read and later-read widths. Associations cannot distinguish power management, execution path, caches or scheduler effects. Quantify timing of the first read without attributing cold-start causation.

1. **Evidence.** Require all six sealed runs, at least 90/96 eligible in each, at least 14/18 in each of 32 workload × spacing × position cells, and all 576 raw target groups for latency conclusions. Preserve descriptive statistics if any minimum fails.
2. **First-read penalty.** On all recorded burst targets in each workload compare first width with the median width of positions 2–8 in that group. Require positive median paired excess and a strict excess in at least 75% of groups in both workloads. Include ties in denominators.
3. **Spacing.** Compare the median of the seven-later-read medians for spaced versus burst. Test for a rise of at least 50% in each workload and a strict increase in all three matched recording pairs per workload. Treat this as a sensitivity test of the entire measurement procedure.
4. **Placement.** Require a positive single p95 with at least 5% lower intersection p95, no higher median and lower p95 in at least two of three recording-level comparisons in each of four workload × spacing cells. Also report peaks and per-position summaries. Use unrounded integer comparisons. Evidence and all four cells are required for any recommendation to investigate a placement benefit. Never promote a new default or claim physical improvement from the midpoint scores.
5. **Interpretation.** Keep first-read, spacing and placement findings distinct. No pooled rescue, reclassification or threshold tuning. One session is not a population study.

## 6. B7.3 independent calibration preparation

For two point predictions s and i the order of absolute errors changes at (s+i)/2. For a hypothetical symmetric external interval centered exactly on one prediction, the total reference-plus-transfer half-width must be strictly less than |s−i|/2 to identify that prediction as closer throughout. Evaluate exact separations and counts at 0, 1, 5, 10, 25, 50, 100 and 250 ns. Report the median and p95 separation and the largest strictly usable integer transfer allowance after a hypothetical 5 ns calibration contribution. Distinguish no eligible value from zero. This is a design scenario, not a universal accuracy requirement. A biased external result farther from the bisector could separate both predictions even with larger uncertainty.

Use a separate optional offline bridge for real or synthetic calibrated intervals. Require exact trial completion, recording, prediction index, assigned target QPC coordinate, frequency, same-boot and independent path declarations, distinct nonempty calibration and mapping artifacts with provenance digests, and a separate transfer allowance added exactly once. Use the B6 evidence semantics with a new version. Compute outward prediction-minus-reference intervals and the largest integer mapping allowance retaining strict ordering for the supplied reference. Decline duplicated, mismatched, ambiguous or uncalibrated inputs. No software declaration establishes physical independence. Without an approved simultaneous reference, run synthetic positive and negative controls and report no measured UTC accuracy.

## 7. Delivery, tests and recovery

Start in `research/utc_quorum` on Windows with matching file bytes and a fresh private output under an existing parent. Only explicit collection starts local observation or a bounded process.

```powershell
python -B -m verification.order_trial --execute --output runs/b7-001
python -B -m clock_observer.order_report runs/b7-001 --output results/b7-001.json
python -B -m verification.verify_order runs/b7-001 results/b7-001.json
```

The optional stand-alone power command is `python -B -m verification.power_watch --execute --seconds 120 --output runs/power-001`. Replaying that stream uses no Windows calls. Stop a foreground experiment with Ctrl+C. Preserve all partial output. Exit 0 means completed, 1 an independent discrepancy, 2 invalid input or an operational error and 3 a hold, interruption or insufficient coverage. A negative scientific finding can be a successful diagnostic.

Check exact permutations, disjoint membership, late and invalid calls, strict time cutoffs, clock steps, stale state, signed battery rates and power changes, worker cleanup, charge-state disagreement, one-nanosecond resolution limits, bisector ties, hidden bias, malformed evidence and altered digests. Independently reconstruct and compare the series from raw records. Repeat the published replay byte for byte. Run compilation, focused and full module tests, frozen suites, station rehearsal, Ruff, mypy, parent tests, index and diagram checks, diff review and hosted workflows. Verify Obsidian links and the unchanged private holds. No raw records, precise host identifiers or private paths in the PR or handbook. Roll back the B7 code and refreshed indexes together. No persistent system changes are required.
