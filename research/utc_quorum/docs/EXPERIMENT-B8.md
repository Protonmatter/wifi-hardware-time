# B8.1 • Does a preliminary call improve the next Windows clock read?

**17 December 2026. Frozen before implementation and new acquisition.** Start at [B7 commit 13068fe](https://github.com/Protonmatter/wifi-hardware-time/commit/13068feeb28283c7478a135e564d51ab80561e56). Hash this file and bind the assignments and acquisition sources before recording. Preserve B7's bytes, thresholds and result. Label any later analyses separately.

## Decisions and scope

B7 found a wider first QPC bracket in all 288 back-to-back scoring groups. The first starting value was never selected and never tightened the intersection on the 570 eligible predictions. Omitting a number after acquisition does not undo the execution of that call. B8 tests the call directly.

1. **Preliminary execution.** Randomize the instructions before a fixed seven-read target. Measure first-read width, the narrowest of seven, total group cost and held-out prediction error separately. Compare Python and a native Windows batch using the same APIs. Do not attribute differences solely to one CPU mechanism.
2. **Power observation.** Extend passive monitoring beyond B7's 751 s. Pair separate Windows power indications with local clock movement, adjustment availability, bracket widths, prior CPU and scheduling. Retain naturally occurring changes even when they disqualify the controlled experiment.
3. **Two uncertainty budgets.** Separate the system's sub-millisecond goal from the tens of nanoseconds needed to distinguish local estimator predictions. Show missing inputs explicitly and never combine unrelated station and network periods into a physical result.

Operational risk is low for the read-only observer and bounded for the foreground load and local native build. Use ordinary Windows permissions. No radio request, trace start, public time probe, power transition, charging control, clock or timer policy, affinity, driver, service, installation or privilege change. Preserve both historical holds. Neither a timing result nor an available build authorizes a hardware session.

## Implementation order and interfaces

All source paths below are relative to `research/utc_quorum`. Keep previous producer, analysis, station and voting files immutable. Use Python 3.11+ standard library and an installed MSVC developer environment matching the collection process for the native path.

| Step | Artifact | Deliverable |
| --- | --- | --- |
| 1 | `docs/EXPERIMENT-B8.md` | Baseline regression, protocol, decision gates, risks and rollback. Freeze before implementation. |
| 2 | `verification/passive_clock.py` | Independent bounded Windows clock and power record, matched QPC coordinates, challenge from a new trial, monotonic availability and completion digests. |
| 3 | `verification/burst.c` and `verification/burst.py` | Fixed native batch with compiled-in limits and equivalent Python operations. Build only from trusted source into a fresh private directory. Bind source, architecture, compiler version and binary digest. Offline replay never builds or loads code from evidence. |
| 4 | `verification/prelude_trial.py` | Explicit opt-in balanced strict series, deterministic scheduling, B7-compatible wall and timing evidence, additional raw preliminary calls and enclosing brackets. |
| 5 | `clock_observer/prelude_evidence.py` and `clock_observer/prelude.py` | Verify identity, power and lifecycle, reconstruct the actual timeline, separate first target from the predictor, summarize matched contrasts. |
| 6 | `clock_observer/power_events.py` and `clock_observer/timing_budget.py` | Natural status transitions and segment summaries. Distinct worst-case budgets, unknowns and calibration sensitivity. |
| 7 | `clock_observer/prelude_report.py` and `verification/verify_prelude.py` | Deterministic private report and independent raw-record reconstruction with no production scoring imports. |
| 8 | `tests/test_prelude*.py` and `tests/test_passive_clock.py` | Positive and negative controls, native ABI and timing order, synthetic transitions, missing evidence, exact cutoffs and tampered transcripts. |
| 9 | Runbook, findings, README, generated research indexes | Publish aggregate findings and code on PR 19. Update Obsidian with reproducible analysis, figures and evidence limitations. Do not merge. |

First reproduce B7 timing, passive and audit outputs and recheck the PR head and holds. Exercise the passive observer separately on a short private capture. It may begin before the strict runner has been built. The passive observer records its own immutable source inventory independently. Finish all collector changes, compile and smoke-test both paths and verify child cleanup before the strict trial. Freeze producer code during its acquisition. Develop replay separately. Defer full suites, heavy replay and publishing until field work ends.

## A. Independent passive experiment

Run a fixed 1,200 s observation at 4 Hz, 4,801 planned slots. Use an ordinary process and the existing versioned seven-read v1 QPC/precise-time observer. For each native group, after the native post adjustment call, query the B7 passive reader. Record both API brackets, raw AC line, flags, percent, system status, charger state, presence, charging/discharging, remaining and maximum capacity, raw rate bits and errors. Preserve the distinct return times and signed rate convention. Keep the original native power and CPU readings. No artificial load from the passive collector.

A standalone run can omit the trial witness. For joint collection start the monitor first, with a path to a future, initially absent trial directory. Its fresh monitor ID, source and specification hashes, sampling parameters and counter frequency are committed to a plan. The strict trial binds that plan digest and a new trial ID. The running monitor witnesses the trial plan bytes, records the QPC bracket and digest, and writes an acknowledgement before any scored trial. The strict collector waits a bounded time for it. Require reciprocal digests, same counter frequency, ordered lifetimes and passive coverage on both sides of each accepted prediction. This identifies concurrent producers on the trusted host. Hashes alone do not authenticate a fabricated bundle.

Preserve charging changes and non-AC samples in the passive evidence. B7 epochs split at missing, stale, invalid, disagreeing or changed status. Require both APIs within their original duration limits, unambiguous readings, adjacent sample slots and gaps at most 500 ms. A strict prediction needs a prior completed status before the starting guard and a new status starting after the target return within the same valid AC epoch, each within 500 ms. No interpolation across a boundary.

Detect a natural change only between contiguous valid samples of distinct tracked state. Retain its bracket and distinguish an AC line change from other status changes. Compare the four samples before and four beginning with the new state when both spans are valid, complete and uniform. Include first and narrowest bracket widths, post adjustment availability delay, host CPU, scheduling lateness, adjacent frequency changes and one-step local residual. A one-step measurement uses only two adjacent valid groups in the same clock and status epoch. Never score the edge that crosses a power transition. Count overlapping, missing or conflicting neighborhoods separately. With no eligible changes, report no empirical transition contrast. Test both change and no-change cases synthetically. Status is OS evidence and cannot establish connector state or Smart Charging mode.

## B. Controlled experiment

### Native design

Six 120 s periods, each after five seconds of preconditioning. Use desktop, worker, worker, desktop, desktop, worker as in B7. Each loaded period has one ordinary-priority child hashing a local 64 KiB buffer in batches of 512, supervised with readiness, nonzero work, complete overlap, clean exit and the existing 135 s independent cap. Require reported AC. Retain incomplete attempts on a hold. Does not force or retry a transition. A retry must start a complete new design and a fresh matching passive series.

Preserve the B4 adaptive rate queries, chronological waits, 4 Hz native schedule and pre/post guard checks. Capture 481 groups per run. For k from 0 to 95, the anchor is group 5k and the target is group 5k+4. Use three intermediate groups. No target becomes the next anchor. Slot 480 is unscored. The ordinary starting estimator is the narrowest of the first seven Python reads. A parallel seven-read intersection supplies only the local fine-resolution budget. Prediction uses the same time history within each case. The primary scoring target is always the first measured timestamp, deliberately exposing the first-call effect.

Only the target group receives treatment. Keep the eight-read archive contract. At the target the first seven readings are the measured burst. A single additional ordinary Python read follows after the measured batch and its output conversion, for continuity and the existing archive contract only. Exclude that last read from all batch widths and costs. For analysis epochs, reconstruct ordinary groups on reads 1–7 and target groups on 2–8 to remove the scoring observation. The predictor consumes no target wall value. Raw v1 replay verifies all recorded groups before projection.

### Assignment

Each block of 16 successive predictions contains all eight variants in both implementations. Sort the 16 tuples by the SHA-256 digest of UTF-8 `B8.1|run|block|path|variant` using one-based run, zero-based block, path `python` or `native` and the literal variant below. Break ties by path and variant. Store the complete assignments before observation. Six blocks per run yield 576 planned bursts, 36 blocks and 18 observations per workload, path and variant. No selection using results.

| Variant | Immediate preliminary work | Requested delay after preliminary work |
| --- | --- | ---: |
| `none` | None | 0 |
| `one` | One bracketed precise wall read | 0 |
| `two` | Two bracketed precise wall reads | 0 |
| `qpc` | Three consecutive counter reads, no wall | 0 |
| `one1` | Same as one | 1 ms |
| `qpc1` | Same as qpc | 1 ms |
| `one5` | Same as one | 5 ms |
| `qpc5` | Same as qpc | 5 ms |

Every wall triple brackets exactly one [precise Windows time call](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimepreciseasfiletime) with two [QPC reads](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps). Retain the preliminary values for audit while excluding them from estimation and scoring. Both paths use the same [Windows Sleep request](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-sleep) after preliminary work in delayed cases. Retain actual gaps. Do not assume the request duration occurred exactly. No deliberate sleep in the ordinary, one, two or counter-only burst variants.

Use native Windows ticks and FILETIME with checked return codes. Convert ticks by integer floor of ticks × 1,000,000,000 / frequency and FILETIME to Unix ns by integer epoch subtraction and multiplication by 100. Keep the native helper limited to a fixed bounded output and supported selectors. Never accept an arbitrary DLL or load one during replay. Use an enclosing QPC bracket around the full dispatch through materialization of all seven triples. Report it separately from the first bracket, the minimum bracket and the span from first bracket start through last bracket return. This prevents attributing moved work to a performance saving. Do not equate Python-versus-native differences to a pure interpreter cost. They include FFI, memory, conversion and scheduling effects.

### Admission and metrics

Verify source and plan hashes, binary digest, B6 native schema and point replay, B7 worker and schedule checks, exact slot membership, raw preliminary roles and order, target bracket containment, receipt seals, unique recording identities and the power join. Reject altered, missing or contradictory evidence. Count every recorded target for latency, irrespective of forecast eligibility. Record the actual gap from the last preliminary return to the first scored read, group start lateness, preceding CPU, rate history and actual control path.

Score one-second predictions only for five consecutive analysis groups in a valid epoch with usable adjustment calls at most 5 ms wide, agreeing guards, no gap beyond the adaptive deadline plus 15 ms, an assigned target midpoint 0.95–1.05 s from the starting midpoint, a first bracket no wider than 250 µs, a feasible starting intersection with ±100 ns per read, and full valid power coverage. Retain one explicit exclusion reason. A deliberate delay can shift the physical target. Predict at its actual coordinate. Never back-date a rate. Use exact fractions for the empirical nominal / adjusted ratio and apply changes only at their returns through the final guard. Report signed observed minus predicted errors with one nearest-even rounding to fs, and interval endpoints rounded outward. Keep p95 of absolute residuals distinct from acquisition duration.

Use nearest rank ceil(p n), retaining integer ns and fs until display. Stratify by workload and implementation and pair treatments by run and block. No independent-sample inference. A cell p95 with 18 observations is its maximum. Include medians and replicate signs.

1. Evidence requires all six receipts, all 576 target batches, at least 90/96 eligible predictions per run and at least 14/18 in each of 32 workload, path and variant cells. Otherwise preserve all descriptive results with an insufficient-evidence decision.
2. Test first-read conditioning by one wall read against none. In each workload and path require at least a 25% reduction in median first width and a strict reduction in at least 13 of 18 block pairs.
3. Separately test wall specificity against the three-QPC control. Require at least 10% lower median first width and a strict reduction in at least 12 of 18 pairs per workload and path. A failure does not establish equivalence.
4. Quantify whether a second preliminary read adds further reduction, and whether any first-read difference persists after the 1 ms and 5 ms requests. Report paired medians, actual gaps and eligibility. Compare baseline native and Python implementations on first width, best-of-seven width and full dispatch time. No cross-path pooling to rescue a failed cell.
5. A preliminary call is a candidate for further evaluation only if condition 2 passes, median narrowest width is no larger, median full dispatch grows by no more than 10%, and first-target absolute p95 improves in all four workload/path cells. No automatic implementation, frequency or threshold change.

## C. Two distinct budgets

**System delivery and verification.** Use a 1,000,000 ns objective. For a hypothetical path consuming a station-derived event at a Windows application, reserve 50,000 ns for distinct Windows handoff error, 300,000 ns for station TSF-to-QPC including event association and holdover, 400,000 ns for independent network UTC-to-QPC including asymmetry, 100,000 ns for the external verification reference and QPC transfer, and 150,000 ns for margin. These are design allocations, not measured component bounds. Add absolute worst-case magnitudes only on a defined serial route. Do not add a duplicate Windows term when an event is natively on QPC. No cancellation, root-sum-square reduction or combination of unrelated dates. Require separately identified components bound to one event, boot and epoch, documented calibration, path and input digests and a retained signed bias. Reject invalid identities. Missing evidence stays null. A numerical fit cannot grant campaign qualification. Show the local first-read bracket as a scale comparison only.

**Estimator discrimination.** For two Windows predictions separated by D, a hypothetical reference centered on one of them requires total symmetric radius strictly below D/2 to establish a strict winner. Evaluate 0, 1, 5, 10, 25, 50, 100 and 250 ns. Keep a distinct 10 ns design scenario of 2 ns calibration, 6 ns transfer and 2 ns reserve. Report the number of separable cases at this radius. Do not promote the 10 MHz QPC tick, a residual percentile or a synthetic example to a calibrated bound. This is a different engineering objective from system UTC verification.

## D. Validation, delivery and rollback

Use a matching checkout under `research/utc_quorum`, installed Python 3.11+ and a configured MSVC developer shell targeting the running interpreter architecture. The following first two commands run in separate foreground processes. The monitor requires an absent future trial folder and runs to its fixed end. Both destinations and the report must be new under an existing private parent.

```powershell
python -B -m verification.passive_clock --execute --seconds 1200 --output runs/b8-watch --witness runs/b8-001
python -B -m verification.prelude_trial --execute --output runs/b8-001 --watch runs/b8-watch
python -B -m clock_observer.prelude_report runs/b8-001 --watch runs/b8-watch --output results/b8-001.json
python -B -m verification.verify_prelude runs/b8-001 --watch runs/b8-watch --report results/b8-001.json
```

Validate the controls, exact schedule, invalid buffers, off-AC behavior, clock reversals, power boundaries, worker and monitor lifetimes, malformed receipts, mismatched links, one-femtosecond tampering, equality cutoffs, missing budgets and synthetic event association. Require byte-identical repeated reports, an independent arithmetic audit, existing frozen regressions, pinned station rehearsal, compilation, native and Python tests, Ruff, mypy, root checks, regenerated indexes, diagrams, diff checks, hosted workflows and handbook readback. Retain raw evidence privately.

Exit 0 means the diagnostic completed, 1 an independent mismatch, 2 an operational or input failure and 3 a hold, interruption or insufficient evidence. Stop each foreground process with Ctrl+C if needed. Preserve partial folders and never splice runs. Reverting the B8 commit and its indexes restores the prior research tree. No system rollback is needed.
