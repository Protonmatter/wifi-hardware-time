# B14.3 • Qualcomm SoC-assisted clock mapping

18 December 2026 · Baseline `058eb6b` · [Procedure](SOC-B14.3.md) · [Findings](FINDINGS-B14.3.md) · [Previous study](FINDINGS-B14.2.md)

## Question and scope

Can a reported SoC timer constrain the instant of a station TSF reading on the Surface closely enough to deliver a conditional interval below ±100 µs? Separate rate, phase, time available to the caller and true event location. This is an offline study of five already inspected October captures. The earlier exploratory fits informed this design. Freeze this plan before implementation and label the results retrospective validation on known data. Do not describe this cohort as a new blind campaign.

Use the recorded clocks only. Keep the live sampler, driver, Windows service, power state, acquisition holds, station screen, Windows adjustment series, network quorum, application policy and all earlier reports unchanged. No hardware operation, external timing request, new runtime dependency or published raw data. Operational risk is low. The main risk is a false precision claim.

## Design review before implementation

- **P0 · Event identity.** The approved screen binds an action-4 request, a report and its counters structurally. The original transaction completion, command log and user receipt cannot establish the silicon read instant. Verify the same raw group, delay arithmetic and schedule as the pinned validator. Treat simultaneous TSF and SoC capture as a hypothesis. Also allow a 10 µs sampling separation. A constant global field provides no second clock.
- **P0 · Future information.** An hour-long constraint intersection can shrink an early interval using data unavailable at the time. Label this an optimistic full-session diagnostic. Make the main decision from prior calibration with strict continuity resets. No following TSF enters any earlier prediction. Settlement still requires a later observation. Keep separate training and evaluation denominators.
- **P0 · Identifiability.** Demonstrate two feasible variable-rate histories with the same reports. If their station times at a common QPC event differ by more than 200 µs, no single answer can guarantee ±100 µs on both. A small midpoint error, a clean holdout or a narrow fitted interval cannot resolve this ambiguity.
- **P1 · Numerical integrity.** Work in QPC ticks and integer microseconds, use rational arithmetic for the feasible region and round reported bounds outwards. Preserve the one-tick and one-unit bins, the 200 ppm rate allowance and the 25 µs jump allowance. Verify corner, empty and degenerate regions independently. Reject malformed chronology, duplicate or changed recordings, late evidence and silent model resets.
- **P1 · Population.** Keep short captures, missed reports, cutoff exclusions and unsupported events visible. Test the original one-second grid and its +500 ms phase. The original grid is close to many sampling instants. Never average the two hours or treat adjacent windows as independent trials.

## Inputs and interfaces

1. Use `station.upstream` at the existing pinned Git object and digest, `station.load_station` and the five distinct B13.2 manifest digests. Check the raw bytes used for SoC extraction against the corresponding digest and verify all selected TSF, sequence and bracket fields. Require 10 MHz QPC and chronological, nonoverlapping delivery before the following request for this cohort. Record counts for all exclusions and no observations of independently known time.
2. Add isolated pure modules under `clock_observer/` for the exact counter region, event replay and estimator comparisons. Add `verification/soc_study.py` for pinned intake, deterministic controls, a versioned JSON aggregate and exclusive output. Use `--simulate` for public controls, or `--wht` plus exactly five `--station` directories. Require `--output`. Exit 0 for a completed control or a historical candidate meeting all numerical rules, 1 for failed arithmetic checks, 2 for refused input or storage failure and 3 for an incomplete or held historical decision. No exit grants physical qualification.
3. Test the contracts first in `tests/test_soc*.py`. Add the study procedure, findings and links from the module README, findings and local clock guide. Regenerate the two research indexes. Keep acquisition and live-release code outside the change set.

## B14.3.1 · Dual-counter model

For a recorded SoC value S, host window [L,U] and positive slope a in ticks per raw unit, retain every possible phase b satisfying

```text
L − a(S+1) ≤ b ≤ U+1 − aS
```

Calculate the fixed nominal 10-tick incompatibility and the simultaneous slope and phase polygon, separately per session. Use shifted coordinates if useful. Initialize from the first two disjoint samples. Intersect both half-planes of each new observation without fitting a midpoint. Project the lowest and highest permitted tick over the whole polygon, intersect with the target's own window, and retain the outward hull. Empty intersections are failures. Never let a later point retrospectively repair an already issued prior estimate. Keep the direct TSF affine test separate from the SoC test. Report common slope compatibility across the two hours.

## B14.3.2 · Point estimators

At each position with 30 prior contiguous increments, predict the next or later reported TSF using the target SoC field, with its TSF withheld. Use lags 1, 5, 60 and 120 positions. The target tag is an input to a translation and prevents calling this autonomous holdover. Compare frozen first-30 rate, trailing-30 rate, piecewise short/long selection, recursive least squares with exponential forgetting and a two-state phase/frequency Kalman model. Use the latest observed phase as the common anchor for motion. Fit the corresponding five SoC-to-QPC point rates separately against capture centers, scoring the next tag against its bracket. Retain both nearest and farthest possible errors. No midpoint is treated as truth.

Use a 5-position slope when the last two consecutive 5-position slopes agree within 1 ppm and both differ in the same direction from the 30-position rate by over 1 ppm. Otherwise use 30. Weight recursive regression by 63/64 per observation. For the Kalman comparison use phase in µs, rate in µs/s, an initial rate variance of 100², independent 0.05² rate process variance per elapsed second, and observation variance of 1 µs² for TSF or squared host half-width for QPC. Fix parameters before scoring. Round fitted point rates to parts per trillion. Keep approximate estimation separate from the exact interval path. Report median, p95, p99, maximum and strict sub-100 counts.

## B14.3.3 · Calibration and acquisition sensitivity

- Reproduce the original v3 settlement first. For each event intersect the two enclosing reading envelopes and any nearby reports available by settlement within the original 10 s neighborhood. Verify the baseline against the previously published medians, p99 and maxima.
- Compare an uninterrupted whole-session fit, a frozen first-half calibration evaluated only with second-half evidence, a prefix fit using only earlier returns and a strict prefix fit with reset after a missing sequence or a gap above 3 s. Also refit complete uninterrupted segments separately to measure reliance on bridging. Retain original windows for the first two observations while warming each prefix. Keep eligibility and unsupported counts separate. Do not treat a scheduling delay as a point timestamp.
- Compare aligned and shifted grids. Evaluate ±10 µs SoC/TSF skew and ±5 µs departures from the single affine SoC model, charging the latter in calibration and projection. Record acquisition widths and distinguish the hypothetical command lower boundary from the actual host bracket.
- Test variable-rate ambiguity with both counters sampled together. Select the centers of their quantization bins. Allow QPC elapsed per SoC unit to vary from +37 to +39 ppm relative to 10 ticks, a sensitivity range informed by the exploration. Keep the TSF trajectory within 200 ppm without jumps. Stay 5 µs inside both ends of the host bracket. Repeat with the command timestamp as a hypothetical lower edge. Propagate exact feasible intervals forward and backward and verify both extremal paths against every constraint. Interpolate each on the same QPC grid. Report half-separation, a lower bound on worst-case error across the two histories. This is a constructed possibility, not measured error.

## B14.3.4 · Decision and verification

Require both hours, both phases, the strict prefix lane, median ≤75 µs, p95 ≤100 µs, p99 ≤150 µs, ≥99.5% of scheduled events settled, and no contradictory intervals. Check convergence within 300 s using the first complete 60-event block meeting the three width thresholds, with no missing event. Give the fraction strictly below 100 µs separately. A failed ambiguity check blocks a guaranteed claim even if all width targets pass. Physical qualification always stays false. Validate co-capture, frequency wander, fresh event identity, end-to-end delivery and an independent reference before any change in service.

- Verify quantization and rounding, exact feasibility against brute-force rational vertices, boundary ±1 tick, constant and drifting synthetic clocks, target mutation, missing observations, late arrivals, wrong counters and corrupt receipts. Check a feasible narrow control and a contradictory control. Match an independently implemented path calculation and replay thresholds. Repeat from a clean export with reversed input order.
- Run `python -B -m compileall -q .`, `python -B -W error -m unittest discover -s tests -t . -q` on ARM64, the four frozen timing suites, `python -B -W error -m verification.rehearse --wht ../..`, scoped Ruff and mypy, root `python -B -m unittest discover -s tests -v`, index, diagram, navigation and whitespace checks. Record private fixture skips separately. Verify GitHub's hosted jobs at the published commit.
- Update PR #19 only after checking its previous head. Publish aggregates and source without private observations. Snapshot the existing handbook and verify all changed links, evidence and hashes. Rollback is a scoped revert including the generated indexes and a guarded restore of the touched handbook files. No endpoint restoration is required.
