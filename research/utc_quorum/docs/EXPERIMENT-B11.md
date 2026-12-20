# B11 technical implementation plan • Serving a timestamp before the next refresh

18 December 2026. Frozen before implementation or acquisition, after the two Astra 6.3 reviews at B10 revision `0b05123`. See [B10 evidence](FINDINGS-B10.md), [B11 results](FINDINGS-B11.md), [the runbook](LOCAL-CLOCK.md#experiment-b11) and [clock ownership](CLOCK-OWNERSHIP.md).

## Questions and operating limits

1. Can an application obtain the same local wall prediction as the prior-only Windows model without synchronously sampling adjustment, status and utilization on its critical path?
2. How many of the 11 B10 sensitivity misses remain incompatible if a reported change takes effect between adjustment queries?
3. What fraction of station events can be served immediately or after a bounded wait, with a separate age deadline and explicit abstention?
4. What changes when the independent network vote is evaluated directly at the event, with an explicit evidence cutoff and different rate limits?
5. Which failures are attributable to the Windows clock controller? Compare documented clock ownership and supported environments separately from these measurements.

Moderate risk to numerical interpretation and local CPU load, low operational impact. Normal user, standard toolchain, no service control, clock writes, driver changes, additional dependencies, public time queries, live radio access, forced transitions, configuration changes or elevation. Keep both original station holds, default observer, trusted upstream station pin, B9/B10 writers and network vote unchanged. Retain raw records, local identifiers and binaries privately. Use fixed fresh destinations and bounded owned processes. Only aggregate findings and authored source belong on PR #19. No merge.

## Pre-implementation review and ordering

The high-effort review identified P0 issues in fixed-width arithmetic and publication lifetime (`provider.State.predict`), full-record station admission (`station.load_station`), and future network evidence (`windows.evaluate`). The medium-effort review distinguished time source, transport, clock control and application delivery. It found no evidence attributing a specific Windows rate change to a particular writer. Test those boundaries explicitly.

Implement tests and the opt-in provider first. Compile and smoke-test before the controlled trial. Add the replay, independent arithmetic, transition, decision and virtual network studies and their negative tests. Obtain a second review, reproduce any substantive finding, preserve the original decision rules, then publish results, verification and rollback. Save the exact plan digest with the recorder. Never edit pinned acquisition code during a series.

## B11.1 • Decoupled provider

**Files.** `verification/lookup.c`, `verification/native_lookup.py`, `clock_observer/lookup.py` and `verification/lookup_trial.py` for the hot path and recorder. `clock_observer/lookup_report.py` and `verification/verify_lookup.py` for admission and an independent arithmetic pass. Reuse the B9 native seven-read helper and B10 provider unchanged. Only the explicitly invoked live runner may build and load the fixed local source. Tests may compile and smoke-test the ABI when a matching compiler is explicitly available. Verify source, compiler, architecture and opaque image digests. The replay must never load a supplied binary.

**State semantics.** One slower producer updates the existing compact model at 4 Hz in a separate thread. Preserve all seven raw reads, first-minimum selection, AC check, adjustment availability, awake time, CPU and model state. Time the status and model calls separately. Publish a complete immutable record with generation, period identity, slot, epoch, availability, publication, selection, ratio and expiry. A reader retains its own immutable reference. No mutable scratch pointer crosses threads. Use nonblocking reads of a short protected publication slot, no retry loops. Reject contention, stale generations, failed reads, expired or overly wide adjustments, missing slots, invalid/anchor points and known discontinuities. Publish an unusable state on a boundary, and revoke on producer failure. Preserve actual returns even when later evidence invalidates them. Require the exact scheduled slot, publication no later than the event and use strictly before expiry. The native and Python paths both recheck current identity at use. Document the linearization check and its gap to any later application action.

**Arithmetic.** Compute the same prior wall at one frozen QPC event e for both consumers. For selected endpoints a,b and wall w use w × 10⁶ + round-even[(nominal/adjusted) × ((e−a)+(e−b)) × 500000] in femtoseconds. At 10 MHz integer ns endpoints are multiples of 100. Use checked differences and quotient/remainder arithmetic, with a bounded 64-bit elapsed correction and the epoch combined in arbitrary precision. Reject invalid divisors, tick grids, range and overflow. Never fit or steer UTC. Verify against exact Fractions including midpoint ties, expiry equality, high counters and generation replacement.

**Protocol.** Four periods with fresh state in desktop, loaded, loaded, desktop order. Per period collect eight 250 ms warm-up slots then 640 scored slots (32 blocks of 20), 162 seconds in total. Use SHA-256 with the B11.1 label, period and block to select 16 blocks for native-first and 16 for Python-first in each period. Save the schedule and hash. At a planned offset of 125 ms after each refresh deadline, freeze e once and call both lookups in the assigned order against that event and generation. Compare the native projection with the existing prior-only Python forecast contract. Time outer start to consumer use including state access and final eligibility check. Report slower full publication, state age and deferred audit separately. An additional native seven-read direct wall witness after the pair measures acquisition and supplies a local movement check, outside lookup timing. The witness is not independent UTC.

Preserve every planned slot with observed and missing counts. Fixed arrays or bounded lists only. Refuse overwrites, oversized lines, duplicate slots, impossible order, missing required receipts, mismatched generation or result, and unreconciled evidence loss. A separate B7-style 4 Hz power child encloses the study with a 900 s maximum. Use one supervised B10 hashing process during each loaded period, maximum 225 s each. Check child health between events, the producer deadline and AC status, and require end-to-end lifetime evidence. Stop owned workers on interruption. Preserve incomplete folders without retries.

**Decision.** Score two valid same-generation returns with a replayed tracking point, usable adjustment ≤5 ms, current slot, physical return before expiry, and continuous witnessed AC across the measurement. No latency trimming. Count each missing, held and invalidated result. For each workload and order require at least 95% of its 640 scheduled pairs, zero arithmetic mismatches, native median at least 10% lower than Python, native nearest-rank p95 no worse than Python and ≤50 µs, and ≥60% strict paired wins. Keep all four cells separate. Show per-block effects. The 50 µs service objective is an experiment, separate from any transfer error allocation. Passing only advances the research candidate. A failure leaves the previous observer as default. Report desktop background activity and GIL scheduling as limitations.

## B11.2 • Adjustment transitions and W32Time

Implement `verification/transition_bounds.py`. Reload the original B10 recordings through the unchanged B10 reader, reconstruct exactly its 3,174 matched pairs, 6,348 observations and 11 padded misses before applying a new model. Retain all denominators by workload, path and changed/unchanged reported ratio. Also compute the hypothetical unit-rate residual on these same observations. This removes the observed rate correction from the predictor only. It cannot simulate a disabled or replaced Windows service.

For consecutive selected brackets with true sample instants u,v and old and new ratios f₀,f₁, consider one instantaneous switch τ. Use the full span from the preceding adjustment call's start to the current call's return. For the sensitivity calculation widen each switch endpoint by one 100 ns counter tick. A later change may fall after the observed wall reading. Use

```text
F(u,v,τ) = f₀ (v−u) + (f₁−f₀) max(0, v−max(u,τ)).
```

Expand each wall-sampling QPC endpoint outward by 100 ns and the observed difference by ±200 ns as in B10. For positive rates the shortest span minimizes movement for fixed τ and the longest maximizes it. Evaluate both switch endpoints at those spans, then subtract from the observed difference, flooring the residual lower endpoint and ceiling the upper endpoint once in femtoseconds. Check against independent knot enumeration and small exhaustive grids. Report unchanged, rescued, remaining and newly introduced misses, rounding-only changes and added width. No hindsight correction of an already delivered estimate. Unseen excursions, clock steps and other writers remain possible even with equal reported rates.

**Service assessment.** Document current read-only Windows status, registered input types, observed adjustment and event availability without publishing identifiers. Use Microsoft, NIST, TimeKeeper and Timebeat primary documentation. Distinguish an input provider under W32Time, an external exclusive system clock controller and a read-only application clock. Separate source and propagation error from controller error. Document 64 s versus 256 s policy if still applicable and the scope of supported platforms. No product installation, service disable, UDP probe, policy edit or controller change. Specify a same-source, same-event experiment with a calibrated independent witness and one active writer per condition.

## B11.3 • Deadline-aware station events

Add `clock_observer/deadline.py` and `verification/deadline_study.py`. Reuse the same five distinct pinned archives and pairwise inverse solver. For all 7,902 held-outs expose only station TSF, sequence and observed receipt. Require distinct recording identity and core timing. Repeat B10's synthetic 100, 250, 500, 750 and 900 ms phase scenarios on 528 anchors each, separately. Treat full-record admission and the time of screen closure as offline prerequisites. This is causal decision logic conditional on that admission.

Do not supply session end to the decision before an explicit stop. Send only supports as their receipts become available. Process equal-tick arrivals together before timers. At receipt, return a valid predecessor-only interval if outward half-span ≤300 µs and conservative age ≤D. Otherwise wait only for the missing adjacent support(s) until the absolute receipt-based wait cap W, including a later-arriving predecessor. Recheck age at actual decision, including wait. A predecessor-only result first learned late must use its actual delivery time. When both are present use strict adjacent support settlement, the 26 µs ambiguity rule, one pairwise jump and the existing three-second limits. If nothing qualifies, abstain at timeout or witnessed stop. Immediate successes are terminal. No later support can revise them or create a retrospective earlier success.

Test D = 50, 250, 500, 1,000 and 3,000 ms with W = 0, min(250 ms,D) and D. Report immediate, delayed, abstained, wait cost, worst age, radii and held-out bracket overlap on each original denominator. Verify suffix invariance, receipt exactly at timeout and one tick later, contradictory late evidence, end-of-stream and reordered receipts. No AP, UTC or event-association claim.

## B11.4 • Direct network bounds

Add `verification/event_network.py`. Reuse the B10 virtual time harness and completed QPC pilot. All simulations are offline with synthetic names, injected clock, sleep, ordering and in-memory responses. Validate the production pilot and reproduce B10's baseline grids. Use nominal event x at each complete window close and additionally an event 0.25 s after a scheduled round in the synthetic study. Distinguish target x from evidence cutoff c. Use trailing [x−W,x) sends and only completed replies by c. Evaluate c=x and x+250 ms, with a synthetic late-reply control. q₄ is optimistic arrival only. Prefix source exclusions cannot use future address conflicts. Whole-run verification of the pilot, completion and link evidence remain retrospective prerequisites.

Use three usable exchanges per host, the standard earliest minimum-delay selection and a distinct exploratory smallest-event-interval selection. At x expand each raw causal side from its own timestamp by ceil(|x−q| × p / 10⁶) ns. Require raw sides and compare both endpoints to production at 100 ppm. Recompute eligible representatives by operator at each rate and target. Report the full strict-majority region including splits. Use the median unmoved selected offsets of the agreeing representatives as an explicitly separate diagnostic point, and the farthest outer endpoint radius. Require at least three independent agreeing operators, distinguish raw formation and two-of-three overlap, keep failed windows and the first five acquisition windows separate. Do not substitute this point for the production fitted point.

Compare 100, 50, 25, 10, 5 and 1 ppm as sensitivity only, including B10's synthetic 10 s fixed-delay, center-minimum, 36 ms stress and denser 5 s cases. Report feasible counts ≤400 µs under declared assumptions. Test odd-ns growth, missing endpoints, future reply/identity mutations, aliasing, tied selection, representative changes, split regions and point outside. Preserve the independent ≤50 µs R12 reference source and ≤100 µs route with absolute bias, transfer, calibration, event association and holdover. Test arithmetic equality, one ns over and absent or inconsistent identity. No approval by arithmetic or opaque hashes.

## Verification and handoff

From `research/utc_quorum`, use Python 3.11+ on Windows and installed matching MSVC for explicit live collection. Use private paths under existing parents. Keep raw receipts for historical replay.

```powershell
python -B -W error -m unittest discover -s tests -t . -q
python -B -m verification.lookup_trial --execute --output runs/b11-001
python -B -m clock_observer.lookup_report runs/b11-001 --output results/b11.json
python -B -m verification.verify_lookup runs/b11-001 --report results/b11.json
python -B -m verification.transition_bounds $b10 --output results/b11-transitions.json
python -B -m verification.deadline_study --wht $checkout --station $s1 $s2 $s3 $s4 $s5 --output results/b11-station.json
python -B -m verification.event_network --network $pilot --output results/b11-network.json
```

Exit 0 denotes completed diagnostics including negative decisions, 1 audit mismatch, 2 input or operational error, 3 interruption, live hold or insufficient coverage. Ctrl+C stops the foreground recorder. Test failures and positive controls, byte-identical repeated and clean-export reports, original B10 digests, external regressions, pinned station rehearsal, MSVC, syntax, Ruff, mypy, parent tests, generated indexes, diagrams and hosted workflows. Verify PR identity and changed paths, update PR #19 and existing handbook, and verify private input digests and links. Roll back with the single B11 change including generated indexes and the prior vault snapshot. No OS rollback should be required.
