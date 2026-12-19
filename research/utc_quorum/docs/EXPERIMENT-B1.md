# Experiment B1 • Windows sampling and simultaneous clock changes

**Design frozen 17 December 2026.** Baseline [PR 19, first revision](https://github.com/Protonmatter/wifi-hardware-time/commit/233d9290b9fe7f35939833ca62dc8fea1d5e4875). Status at design time — local observation and offline rehearsal can proceed. Live private acquisition remains held.

## Questions and decisions

1. How much does the cadence of adjustment observations change the one-second error in Windows movement relative to QPC? Use a paired local observation on two workloads.
2. Can the reader identify which relationships changed on a common interval without importing Windows or station data into the UTC vote? Rehearse controlled changes, dropouts, epoch boundaries and delayed receipts through the existing offline reader.
3. Are the acquisition prerequisites established on this host? Check the authoritative workspace separately from the public checkout. Preserve existing quarantine and elevated-session requirements. An offline report cannot authorize a capture.

These are engineering diagnostics. Neither the device clock, the AP clock, UTC accuracy, a causal network fault nor a campaign verdict can be qualified here. The system-clock acceptance profile stays unchanged.

## Architecture and files

| Work item | Implementation | Contract |
|---|---|---|
| Local observation | Existing `clock_observer.capture` and `model` | Preserve version 1 and its exact writer hashes. All seven precise wall reads retain both counter samples. No query to an external service. |
| Paired replay | New `clock_observer/cadence.py` | File-only comparison `wht/adjustment-cadence-v1`. Reject a different native schedule or policy. Store per-block errors, skipped blocks, matched statistics and input hashes. |
| Readiness | New `clock_observer/preflight.py` | Report the presence or state of the campaign marker from an explicitly supplied acquisition workspace, token elevation, power, read API and counter checks, and the pinned offline source check. No change of privilege, device command or network request. A missing marker in a clone cannot clear quarantine. |
| Changes on a common grid | Extend `clock_observer/joint.py` and add tests | Retain the v1 row contract and existing counts. Include the network reacquisition indicator and an additive versioned change report. Never feed changes back into the quorum, profile, station settlement or interval construction. |
| Rehearsal and regression | `tests`, existing root test entry, offline station pin | Use synthetic clocks with the real local writer, NTP admission, quorum, and pinned offline settlement. Keep tests that stub settlement for error injection. Label synthetic results explicitly. |
| Operations | Module README, results note, navigation and generated reference indexes | Publish aggregate quantities and explicit limits. Retain full resolution timestamps, markers, hardware and network identities privately. |

## Phase 1 • Controlled local acquisition

Run the source from the first PR revision on one Windows host with the existing clock, power and radio settings. Record the design hash, writer hashes, arm order, duration and cadence before starting. Require AC at the start of each arm. Use a fresh private parent and one distinct folder per arm.

| Order | Condition | Seconds | Period | Planned points |
|---|---|---:|---:|---:|
| 1 | Ordinary desktop, no intentional worker | 480 | 25 ms | 19,201 |
| 2 | Desktop plus one bounded in-memory SHA-256 worker | 480 | 25 ms | 19,201 |

Use one worker process with readiness evidence, elapsed and CPU time. Stop it on lost AC, completion, failure or a hard 490-second deadline. Never change process affinity, timer resolution, W32Time, wireless settings or power policy. Keep the observer's original slot discipline and missed-slot accounting. Stop on a collection or replay error. Withhold workload interpretation for a partial worker or changed power. Do not automatically replace a disappointing arm.

Run from `research/utc_quorum` on Windows, Python 3.11 or later, with normal user permissions. The following command observes the current workload. A label alone creates no load.

```powershell
python -B -m clock_observer.capture capture runs/b1-desktop --label idle --seconds 480 --period-ms 25 --reads 7
python -B -m clock_observer.capture replay runs/b1-desktop
python -B -m clock_observer.cadence runs/b1-desktop --output results/b1-desktop.json
```

Create private `runs` and `results` parents first. For the second arm, independently supervise the bounded worker, confirm readiness before collection and use `--label loaded` and fresh paths. The raw recording stays private. Keep the exact capture source beside it.

## Phase 2 • Paired replay and arithmetic

Use only a verified v1 recording at 40 Hz under the default policy with seven reads. Divide scheduled time into non-overlapping one-second blocks. Block k includes native slots 40k through 40(k+1), sharing the endpoint with its neighbor. Compare 4, 10, 20 and 40 Hz by retaining every tenth, fourth, second and first native point respectively. All rates use identical endpoint readings. This measures the effect of retaining different observations under a 40 Hz collector. It cannot measure each rate's standalone scheduling cost.

* Require all 41 native records, valid and within a single epoch, with no intermediate missed slots, discontinuity, stale predictions or unavailable readings. Require the previous rate to be available before the next retained observation. Reject any block invalid at any rate for all rates. Retain a reason for every exclusion.
* Reset the local integration origin at each shared block start, never the native continuity checks. Use the previous sampled nominal/adjusted ratio over the actual midpoint interval. In integer femtoseconds the signed residual is measured wall movement minus the sum of ratio times elapsed QPC. Carry the same outward rounding and shared-interior bracket coefficients as v1. Preserve signed estimates and both bracket endpoints. Unknown effective change times remain outside this sensitivity calculation.
* Primary statistic is nearest-rank p95 absolute one-second residual by arm and cadence, using rank ceil(0.95 n). Also report nearest-rank median, peak, peak bracket sensitivity, paired smaller/equal/larger counts against 4 Hz and common block coverage. Separate blocks containing a sampled rate transition from those without. Do not compare one-second errors to earlier six-minute cumulative maxima as if their horizons were equivalent.
* Require at least 95% common block coverage in **each** arm before drawing a cadence conclusion. A faster cadence is a candidate only if its p95 is strictly lower than 4 Hz in both arms with no higher peak in either. Prefer the slowest candidate satisfying both conditions for follow-up. Keep the production default unchanged. Report ties, reversals and inconclusive outcomes. Sequential arms cannot identify a causal load effect.

## Phase 3 • Shared observation and changes

Run preflight with the acquisition checkout that owns the marker. Check the current token without requesting elevation. Report unknown and blocked states separately. Verify local Git object `cd97c0d700888ce8cf925648c11ed54ba338537a` and the 16-source digest with lazy fetching disabled. A trusted checkout must supply the original objects. The preflight has no execute mode.

For each successive pair of network midpoints retain a status and reasons. Require consecutive grid indexes, exactly one window of elapsed QPC, jointly covered endpoints, the same local epoch, complete network bounds, valid station settlement and neither acquisition nor reacquisition at either end. Never skip over a missing row. Preserve first-window and declined rows, even if no pair survives.

1. Difference observed interpolated Windows movement and prior-rate prediction independently. Record the change in local residual and the endpoint slot references. No sub-sample interpolation guarantee is implied.
2. For a station or network offset interval [L,H] at the two endpoints, report the conditional difference [L₂ − H₁, H₂ − L₁] in whole nanoseconds. Difference the network point estimates separately. A midpoint outside a conditional interval is possible. Do not intersect the two instruments' error budgets.
3. Retain original upstream availability times, conditions, and untouched vote and bound values. These are retrospective changes. An apparent common change can be shared path bias, QPC behavior or an omitted disturbance. No automatic fault attribution.
4. Rehearse at least eight complete 60 s synthetic windows including five acquisition windows and two eligible successive differences. Vary the local adjustment alone and require byte-equivalent network and station outputs. Inject a station gap, late receipt, invalidation, missing marker and power discontinuity. Screen real archived station evidence separately. Never time-shift old recordings to manufacture simultaneity.

## Phase 4 • Conditions for a later live run

The [lifecycle requirements](../../../docs/acquisition/lifecycle-qualification-preparation.md) control private hardware work. The [Gate 1 dossier](../../../docs/clock-models/gate1-reopening/README.md) remains separate. Preserve the original marker and failed observations. Never start a sampler from a clean clone to evade the hold.

A future operator needs a separately reviewed quarantine disposition, exact current device and driver match, authorized elevation for the persistent ETW session, proven collector ownership and cleanup, and an approved independent roster and service-compliant pacing (D6 and D7). No public endpoint is approved by this plan. The 70 s pilot cadence cannot sustain three replies per host in a 60 s interval. A prospective diagnostic needs at least eight complete windows with sufficient density, plus setup, trailing receipts and shutdown margins. Reserve at least 600 s for a 60 s grid rehearsal and extend the schedule if setup consumes the margins. A qualifying campaign has its own profile and longer protocol.

Start the local observer first with separate existing watch parents. Start only authorized producers on the same host and boot. Record one new immutable marker for each. Preserve the native clocks and delivery timestamps. Stop and verify producer cleanup inside the observer lifetime. On identity change, duplicate or late receipts, sleep, unexpected loss, unknown ownership or failed shutdown, stop according to the owning producer's lifecycle rules, keep failed evidence and do not rearm. Follow the [local runbook](LOCAL-CLOCK.md) for replay and join. Record coverage, failures and changes separately. Any physical power transition requires its own approved procedure.

## Verification and rollback

Run `python -m compileall -q research tests` and `python -B -m unittest discover -s tests -q` from the repository root. Run the nested suite with warnings as errors and the four frozen external suites from the module. Run Ruff and mypy on runtime code, verify exact synthetic oracles and independently recompute paired statistics. Require the private quarantine marker digest to remain unchanged, compare original vote and bound outputs, check the generated index, diagram and headline tools and run `git diff --check`. Inspect GitHub Actions on the final head.

A diagnostic exit 0 means usable output for that command. Exit 2 means invalid inputs, unsupported APIs or storage failure. Exit 3 means insufficient evidence or a held preflight. No command can grant capture permission. Preserve raw evidence on interruption. Stop only the owned worker. Roll back B1 by reverting its PR changes and regenerating the indexes. No resident service, startup entry or OS setting requires restoration.
