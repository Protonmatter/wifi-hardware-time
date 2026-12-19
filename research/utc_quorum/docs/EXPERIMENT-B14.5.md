# B14.5 • Sampling cadence, rate assumptions and observable precision

18 December 2026 · Baseline `49f0021` · [Procedure](CADENCE-B14.5.md) · [Findings](FINDINGS-B14.5.md) · [Prior measurement](FINDINGS-B14.4B.md)

## Decision and boundaries

Freeze this protocol before coding or evaluating the B14.5 matrix. B14.4B already exposed placement ambiguity, measured delays and sensitivity to grid phase. The five recordings are known data, not a new blind campaign. Determine how often an application can obtain a conditional station half-width **strictly below 100 µs** under different observation spacings, placement allowances, delivery and rate hypotheses. Characterize a sufficient single-anchor design, identify hypotheses that conflict with recorded increments and assess what the current controller could express.

No radio acquisition, station commands, new traffic, software installation, elevation, permission change or clock adjustment. Preserve the current sampler, quarantine markers, guard, firmware, live rate limits, Windows model, network vote and previous evidence. Do not relax the 0.5 s minimum spacing. Run an offline simulation only. Never present a generated tag as a new device measurement. No AP, synchronization, firmware sampling, service deadline or UTC qualification follows from a pass. Risk is analytical, especially lookahead, optimistic support and conflating a sufficient condition with a necessary one.

## Review before implementation

- **P0 · Source and scope.** Matching digests and a complete-session screen are required for the five original sessions. Earlier and later reports can be separate epochs. Missing or rejected requests and gaps above 3 s break pair tests. Never interpolate a physical sample through a gap. The original freshness filter already imposes a 100 ppm relative screen. Passing the screen cannot validate an oscillator prior.
- **P0 · Observability.** Rate and cadence can limit additional error only after a timestamp is paired with a bounded QPC event. A delivery or completion stamp alone does not identify that event. Keep ±25 µs jump and 0.5 µs quantization allowances. No rate test selects a new serving constant.
- **P1 · Time available.** Compare an immediate result based on earlier, available tags with a delayed settlement using a guaranteed earlier and later sample. Charge the delivery time and bracket guards. Count all planned event opportunities including startup, tail, late data, drops and busy slots. Distinguish missed requests from unavailable event time.
- **P1 · Tail risk.** Report exact elapsed-time coverage and longest consecutive unsupported interval. Avoid a single conveniently aligned grid. Do not average hours or treat repeated uses of the same service trace as independent runs. Preserve both all-phase and 99.5% diagnostics.
- **P1 · Engineering feasibility.** Higher virtual frequencies do not imply capability or safety. Review fixed slot selection, timing of completion, unresolved I/O ownership, quarantine, identity validation, stale reports and loss handling against the repository's actual source.

## B14.5.1 · Exact event-phase experiment

Use integer QPC ticks at 10 MHz. Generate fixed slot centers at floor(k × 10⁷ / Hz), including unequal neighboring tick counts at 15 Hz. Frequencies are **1, 2, 4, 5, 10, 15, 20 and 40 Hz**. Hypothetical placement half-widths p are **0, 10, 25, 40, 50, 75 and 125 µs** including QPC pairing uncertainty. Use nominal rate envelopes r of **200, 150, 100, 75, 50, 25, 10 and 2 ppm**. Only 200 ppm is the existing v3 allowance. A 2 ppm centered residual and 2 ppm about nominal are distinct hypotheses.

For an anchor at distance d nanoseconds, evaluate a conservative single-sample radius in ns. Count equality with the limit as a failure.

```text
B = 25,500 + p + r × (p + d) / 1,000,000
d_max_ticks = floor(((100,000 − 25,500 − p) × 1,000,000 − r × p − 1) / (100 × r))
```

Here p is also in ns. Negative distance limit means no support. Use exact integers. Check the radius one tick to either side. Derive the largest feasible placement and the largest integer ppm at fixed age. This screen is sufficient. It deliberately declines to claim the extra narrowing obtainable from intersecting two compatible sample intervals.

1. Generate a perfectly periodic steady-state control with padding before and after an exact one-second evaluation period. Test all 10,000,000 representable QPC instants via interval unions, not a sparse event grid. A hypothetical placement window must have ended before its tag can be delivered. For immediate queries use only anchors received by the event. For delayed queries require two capture windows strictly bracketing the event under the B14.3 convention, allowing equality at the end of the earlier window. Require the later tag delivered within 500 ms. After a bracket exists, a nearer available overlapping anchor may supply the sufficient radius. Also count retrospective support without that delivery deadline. Keep boundary cases and the no-deadline result separate.
2. For each frequency generate a trace with a 30 ms service cost, a 150 ms stall and isolated and burst losses. Include a clean control. Use the same no-overlap rules as the trace-shaped simulations. Retain deterministic failures. Separately generate integer station readings at the slot centers under signed constant-rate trajectories. Check the model on in-range motion and deliberately test a too-tight nominal prior. Never score generated intermediate points as real observations.
3. Count coverage in ticks with exact denominators, unsupported duration, longest outage, and full versus ≥99.5% coverage. Check start, end, just-ready, exact deadline, point placement, lost, late and partial final intervals. Do not label retrospective coverage as immediate.

## B14.5.2 · Rate constraints from actual samples

For each uninterrupted segment, take every ordered earlier/later pair. Each TSF integer stands for a 1 µs bin. QPC capture is within [submission,report+1 tick]. For d_min and d_max in ps and reported elapsed TSF y in ps, each possible rate departure from nominal must be compatible with the following necessary interval when testing a fixed rate. Charge one 25 µs pairwise jump, plus both bins' combined difference allowance of 1 µs.

```text
lower = (y − 26,000,000) / d_max − 1
upper = (y + 26,000,000) / d_min − 1
```

Derive the minimum necessary nominal envelope from the largest lower endpoint and smallest upper endpoint. Also compute the minimum possible half-range about any fixed fitted center from half their positive gap. Keep full-session common-center and per-segment evidence separate. Report an optional stronger sensitivity by intersecting the duration range with the B14.4B simultaneous SoC conversion hypothesis [37,39] ppm, including a full counter bin. Flag an empty duration interval. Do not use one fitted center across unrelated sessions as known truth. Quantize displayed thresholds outward with explicit units. Disjointness can reject a hypothesis. Overlap does not prove physical accuracy, independence or future behavior. Do not tune the active clock from these results.

## B14.5.3 · Serial service replay and additional information

Bind all five inputs with the B13.2 roster and the B14.3/4B replayers' source and sidecar rules. Keep the original 7,906 requests and distinguish four rejected observations. Validate every receipt used, exact QPC order and the original skipped-slot counts. Compute the observed gap distribution and service demands independently. A request's analysis cost is submission through max(controller receipt, final delay receipt, report+1 tick, schedule processing). Compare with pair-only availability. Preserve the overlapping command and delivery branches.

At each hypothetical frequency, assign the recorded requests in their original order to virtual slots. At most one is in flight, the next eligible slot starts no earlier than completion, and no catch-up burst occurs. The **packed** sensitivity preserves service order and rejections. The **retained-hole** stress also re-inserts the observed skipped-slot counts ahead of each request. A busy slot and an already imposed hole are counted once. Neither lane is a prediction of device throughput. Do not reuse a cost as if it were a new sample. Report time coverage between slot zero and the slot immediately after the last submission, with no hidden padding. Stop eligibility at the first missed nominal slot or a rejected return. Never recover a stale result across that reset. Use actual elapsed time for the original recordings, and virtual time only for the simulations.

Use ±25 µs placement and 200 ppm as the main timing design. Report both delivery models and stress cases. Vary p and r analytically across all candidate frequencies. For each hour require ≥99.5% immediate and deadline-settled time separately for a numerical candidate. Identify which combinations meet the ideal controls, survive both serial probes and are expressible under existing controller limits. Keep timing, original rate consistency, availability and physical evidence gates independent. No physical advance is possible without a validated fresh event, bounded pairing and sample identity. State the minimum additional observables, required timestamp placement and maximum gaps explicitly.

## B14.5.4 · Implementation, evidence and rollback

1. Freeze and hash this file. Start with positive and adversarial tests under `tests/test_cadence*.py`. Add pure interval and scheduling logic in `clock_observer/cadence.py`, rate tests in `clock_observer/cadence_rates.py` and pinned file intake and controls in `verification/cadence_study.py`. Do not change earlier observer or acquisition code. Inspect the scheduling and lifecycle implementation as source only.
2. Use `--simulate` for generated controls or `--wht` with five `--station` directories for the original cohort. Require `--output` and exclusive creation. Store version, plan and code digests, explicit assumption labels, generated scenarios, per-run support, rate constraints, controller limits and held physical fields. Exit 0 means a completed control or a numerical candidate, 1 a mathematical disagreement, 2 invalid inputs or I/O and 3 a completed historical hold. Document any amendment before using it.
3. Check validity intervals against a separate tick-by-tick oracle on small timelines, exact rational rate constraints and independent event sweeps on the archived schedules. Include integer boundaries, 15 Hz, malformed types, duplicate or changed captures, deadline equality, delayed receipts, interrupted segments, missed slots, onset and tail, bitwise repeatability and fresh-export replay. Confirm original B14.4B results and both acquisition holds.
4. From the timing module run `python -B -m compileall -q .`, `python -B -W error -m unittest discover -s tests -t . -q` with native ARM64 support, all four frozen suites, the pinned station rehearsal, scoped Ruff and mypy. From root run `python -B -m unittest discover -s tests -v`, index, navigation, diagram, headline and whitespace checks. Record skips separately from failures.
5. Update the module README, local-clock guide, findings, study guide and both generated indexes. Verify the live head and publish only this diff on PR #19. Check the published tree and hosted jobs. Update the existing Windows handbook, chapter 40, index, procedures, log, evidence and research map. Snapshot first and verify links and checksums afterwards. Rollback is a scoped revert including indexes and a guarded restore of touched notes. No endpoint rollback is needed.
