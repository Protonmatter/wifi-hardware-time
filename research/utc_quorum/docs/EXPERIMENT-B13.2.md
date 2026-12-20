# B13.2 • QPC stability and holdover implementation plan

18 December 2026. Frozen after an independent Astra 6.3 High design review, before B13.2 implementation. The starting public revision is `ceba6a4` plus the verified local B13.1 reader. See [B13.1](FINDINGS-B13.1.md), [B12](FINDINGS-B12.md), [results](FINDINGS-B13.2.md) and [procedure](LOCAL-CLOCK.md#experiment-b132).

## Decision and evidence boundary

Can the existing measurements justify reducing the 100 ppm nominal QPC-to-UTC rate envelope? Which clock relationships vary with interval length, load, recovery or reported power state? Preserve the production vote, B12 clock, B13.1 reader, 400,000 ns allocation and all collector pins. No measured UTC or QPC oscillator calibration is available. An offline counterexample can refute a proposed guarantee. A quiet recording cannot establish a worst-case future rate. Keep the decision at 100 ppm unless an independent physical campaign and a separately reviewed assumption change justify otherwise.

No device access, W32Time or driver changes, new clock or station requests, load generation or forced transitions. Use only existing completed files, offline code and explicitly synthetic controls. Keep raw evidence private, including network identifiers, absolute times and binaries. A digest checks consistency with supplied bytes. It cannot certify an instrument or clock source. Risk is low for the host and material for scientific interpretation.

## Review and work sequence

1. Recheck the isolated checkout, PR head, B13.1 paths and digests. Replay each B13.1 series with its own source. Publish the verified native milestone separately on the requested PR. Retain both timing decisions.
2. Add pure arithmetic and window logic in `clock_observer/stability.py` and `clock_observer/holdover.py`, a strict offline runner in `verification/stability_study.py` and focused tests under `tests/`. Use Python integers and rational numbers until final presentation. Never use wall time as an independent measure of QPC stability.
3. P0 from review. Do not reuse a fixed four-second search limit when varying the guard. Prove equality, first-invalid, opposite signs, zero rate, over-budget starts, fractional ppb and longer horizons. Test indistinguishable physical histories and retain the production guard.
4. P1 from review. Windows adjustment queries are available only after the read. Never use the endpoint's later query to predict that endpoint. Keep a true frozen forecast distinct from any path updated during the window. Never join unrelated recordings. Split on invalidity, time gaps, power and worker boundaries. Account for every scheduled start. The station freshness screen already uses a 100 ppm relative prior. Never turn its filtered output into an independent test of that prior.
5. Run the Windows, station and network lanes independently and combine only aggregate summaries. Test synthetic signs, interval endpoints, cut chronology, power segmentation, missing support, common intercept feasibility, degenerate rates, discontinuity and reordering. Verify an independent calculation, reversed input order, corrupt evidence, duplicate destination refusal and clean-export replay.
6. Run MSVC-enabled timing and parent suites, frozen tests, compile checks, Ruff, mypy, pinned station rehearsal, generated index and diagram checks. Recheck all B12 and both B13.1 results and hardware holds. Publish code, tests and aggregate findings on PR #19 with a guarded branch update, verify remote jobs and read back the PR. Update both milestones in the existing Obsidian handbook and check navigation, attachments and evidence-map integrity.

## A and B • Windows observations and adjustment model

Use the two sealed B1 desktop and worker-labeled 480 s, 40 Hz, seven-read series for high cadence. Check the B1 sampling parameters, default policy, count, source identities, chronology and native replay before analysis. Treat the workload as a recording label. For simultaneous workload and power data use the B8 20-minute 4 Hz passive observer and the linked six-period B8 trial. Use `prelude_evidence.load_trial` including the passive seal, exact plan, worker coverage, receipts and image hash. No saved binary is executed. Use the actual worker intervals, including warm-up. No-worker time can include other foreground work.

Use the earliest narrowest wall bracket in each observation. QPC coordinates are integer ns or exact half ns. Let qᵢ be a bracket midpoint, wᵢ its Windows time, fᵢ = nominal/adjusted and uᵢ the query return. A valid epoch needs strictly ordered, nonoverlapping groups, valid adjustment and power observations, monotonic wall time, contiguous slots and continuous model epoch. B8 additionally requires a valid matching paired power state, an unchanged power epoch and no worker transition inside the window or prior support. Do not stitch a gap even when the two ends have identical labels.

On starts aligned to integer seconds of the original slot grid, score nominal spans 0.25, 1, 5, 10, 30, 60, 120 and 240 seconds when available. Use actual elapsed time. Require preceding valid support at the start. Retain counts for planned, rejected by reason and scored. Report signed median rates and absolute p95 and peaks. Compare successive adjoining window rates only when all support belongs to the same segment. Use these rate differences as descriptive variation with unequal actual spans. No Allan deviation or independent-sample confidence claim.

For each [qᵢ, qⱼ], measure observed movement O = wⱼ − wᵢ − (qⱼ − qᵢ). The frozen forecast is (fᵢ₋₁ − 1)(qⱼ − qᵢ), using only the last completed query at the start. Integrate f−1 piecewise over this interval for an updated replay. Apply each new f only at its return u. The leading part uses fᵢ₋₁. Retain signed observed, predicted and unexplained rates, absolute forecast errors and sensitivity bands. Calculate in femtoseconds with explicit outward rounding for each segment or exact fractions. Sum only the local segment, with no cross-boundary state. Rates in ppb are ns of movement per elapsed second. Never present an adjustment replay residual as oscillator error.

For bracket sensitivity allow ±100 ns per wall read, its actual QPC half-bracket plus 100 ns and ±100 ns at each modeled query return. Use the maximum admitted rate magnitude on the interval or a conservative upper bound for endpoint placement, plus the sum of absolute adjacent rate changes times the transition allowance. Include integration rounding. Round upper magnitudes outward. This covers the stated perturbations of the replay. Actual adjustment application can precede observation by an unknown amount. Keep step and stale exclusions visible.

Report worker on/off and recorded discharging-state strata separately. Around each B8 worker end, examine eligible one-second windows wholly within the last 30 s of load, the first 30 s after exit and 30–120 s after exit. Clip at the next worker start and keep zero support explicit. The first restart gap is short. The last exit coincides with the end of a different experiment. Report both sides of each observed power-state boundary separately without crossing it. The status flag alone cannot identify the charging mechanism or a physical unplug.

## C • Station TSF against QPC

Use the original five station directories and pinned offline screen at `cd97c0d7` via `station.upstream` and `load_station`. Record request, screening, loss and sequence counts. Require distinct identities and sort by evidence digest. Keep the two historical hour recordings and three short recordings separate. Analyze raw screened brackets, without a settlement fit or fitted rate clamp. The upstream adjacent-sample freshness screen uses 100 ppm. The 200 ppm settlement parameter is a different assumption. Neither is a measured frequency specification.

Use nominal lags of 1, 5, 10, 30, 60, 120 and 300 request positions, reporting actual durations. Require consecutive sequence numbers throughout. For samples i and j with QPC bracket ticks [L,U], bound elapsed QPC ticks by [Lⱼ − Uᵢ − 1, Uⱼ + 1 − Lᵢ]. Bound elapsed TSF by its difference ±1 µs. Reject nonpositive lower durations. Divide opposite interval endpoints for outward bounds on TSF/QPC minus one. Retain midpoint rate, interval width, distance from zero and adjacent rate variation.

For an additional held-out relative forecast, fit a slope from the two preceding bracket centers one lag apart. Forecast the next interval of the same lag. Require the earlier inputs to have arrived before the target bracket begins. Retain receipt exclusions and effective lead. Compare the predicted TSF increment against the measured bracket using outward endpoint and quantization sensitivity. This is a retrospective prediction experiment conditional on full recording screening. No synchrony with Windows recordings, AP timing, independent crystal assumption or UTC accuracy follows.

## D • What can be guaranteed in holdover?

At the B12 synthetic initial radius R = 127,026 ns compute exact first-invalid times under G(d) = R + ceil(ρd) + ceil(|r|d). Test nominal envelopes 100, 50, 34.5948, 20, 10, 5, 2 and 0 ppm, separately for zero fit and ±20 ppm. Use integer parts per trillion. Find the first failure by exponential bracketing and binary search, using null only for unlimited zero growth. Show the five-second allocation, including equality and the next ns. Construct histories identical through the cut but drifting oppositely afterward. Even a perfect fit of the past cannot bound an unobserved future step in rate more tightly.

Use a separate optimistic stress test on the original completed 40-exchange QPC pilot. Verify the B12 input identity and complete replay. Treat all server stamps as exact. Exclude local wall readings and adjustment telemetry from the slope constraints. Let x = last q₄. Consider affine histories T(q) = q + b + r(q − x) / 10⁹ for integer ppb r in [−100000,100000], and direction-specific delays at least m. Test m = 0 and the additional hypothetical 10 ms per leg. Compute every compatible single rate, then find the most widely separated pair on the integer ppb grid sharing **one identical time at x**.

For a spread D ≥ 0 the lower rate is r and the upper r + D. For all i,j require
```text
10⁹(t₃ᵢ − q₄ᵢ + m) + (x − q₄ᵢ)(r + D)
    ≤ 10⁹(t₂ⱼ − q₁ⱼ − m) + (x − q₁ⱼ)r
```
Eliminate b by intersecting these integer inequalities. The signs follow from all endpoints being no later than x. Binary-search the largest admissible D. Verify every directional delay in both histories, the common intercept interval and that D + 1 is infeasible. Report only relative intercept information, signed slope limits and future separation at 1, 5, 10, 30, 60 and 120 s. Half that separation is a conditional lower bound on worst-case incremental prediction error over the pair. A constant-rate model is deliberately stronger than the real holdover assumption. Do not add that lower bound to an unrelated latency or uncertainty budget.

## Interface, disposition and rollback

Run from `research/utc_quorum` with Python 3.11+, a full-history checkout, the private B1 parent, B8 pair, completed pilot and exactly five station folders. Write canonical aggregate JSON to a fresh path. No new dependencies.

```powershell
python -B -W error -m verification.stability_study --b1 $b1 --trial $trial --watch $watch --network $pilot --wht $checkout --station $s1 $s2 $s3 $s4 $s5 --output $report
python -B -W error -m unittest discover -s tests -t . -q
```

Exit 0 is a completed descriptive study. Exit 1 is internal mathematical disagreement, 2 invalid input or I/O failure, 3 insufficient evidence for a required lane. Physical accuracy stays null. Rollback is a normal revert of the relevant incremental change including its generated indexes. Preserve the pinned source for each private recording. The handbook has its own pre-edit snapshot. No service or hardware restoration is needed.
