# B13.3 • Independent reference and simultaneous clock characterization

Frozen on 18 December 2026 after Astra 6.3 High review at `331e637` and before implementation. [Findings](FINDINGS-B13.3.md) · [Procedure](REFERENCE-B13.3.md) · [B13.2](FINDINGS-B13.2.md) · [Independent reference requirement](SPEC.md#p12-an-independent-reference-l3)

## Decisions and scope

1. Can the current host expose a calibrated wired, pulse-labeled reference independent of the Wi-Fi path and the tested clocks?
2. Can Windows wall time, QPC, recorded adjustment availability, a causal application clock and optional station observations be associated with a single event, with explicit uncertainty and missing observations?
3. Can held-out reference intervals resolve the current 100 ppm nominal assumption or a residual-rate assumption around a frozen fit? Keep the production reader, 400,000 ns application allocation, frequency envelope and clock owner unchanged.

Initial inspection found one active Wi-Fi interface, no physical Ethernet interface, no identifiable timing receiver and only a synthetic B12 witness in the checked evidence. D2, D3 and D8 from the specification remain open. Inventory does not prove the absence of external lab equipment. Use read-only discovery, a limited local timing run and deterministic rehearsal. Run an external replay only for genuine independently supplied observations. Do not label a simulator or local wall as UTC truth. No procurement, network timing requests, radio access, driver commands, elevation, clock writes, service actions or induced power transitions. Keep both acquisition holds intact. Raw timestamps, identities, machine bindings, instrument logs and binaries remain private.

## Review and work order

- P0. B12 `witness.review` checks consistency with ±100 ppm. That screen would bias this experiment. Preserve B12 unchanged. Derive B13.3 reference intervals directly from independently timed hardware events. Retain out-of-model movement as an outcome. Test a known excursion above 100 ppm.
- P0. Windows queries, interpolated wall values and witness data cannot seed application estimates. Replay `application.Clock` and `Board` from the independent voter exchanges. Match exact run, boot, counter frequency, epoch, layer, slot and event enclosure. Verify visibility after installation, validation before expiry, generation and abstention. Retain each planned slot. Do not join historical captures to these events.
- P1. Use both endpoint uncertainties for accumulated change. Distinguish a definite violation, full containment and insufficient resolution. A missing interior sample, physical reference gap, reset, invalid read or lost epoch cannot connect two segments. No inferences about unobserved time between samples.
- P1. Count lock loss, stale state, missing readings, ambiguity and source/path budget failures. Score only eligible events. Keep the source, association, transfer, calibration, holdover and application allocations separate. Never offset a positive bias with a negative one.
- Freeze this protocol and baseline replays. Write isolated tests and implementation for `verification/reference_inventory.py` and `verification/reference_trial.py` first. Run a short rehearsal before the three-period local trial. Pin the collector before execution. Add independent mapping and comparison logic in `clock_observer/reference.py` and `clock_observer/qualification.py`, with file intake, a reproducible example and negative controls under `verification/` and `tests/`. Preserve the B12 and B13 writers. Validate, regenerate the research knowledge indexes, update PR #19 and verify the published tree and workflows. Update the existing private handbook with checksums and a pre-edit snapshot.

## 1 • Physical feasibility

Run standard-user, local Windows inventory. Count hardware Ethernet and active Wi-Fi separately from virtual or disconnected entries. Identify possible timing receivers by class or product name, report the serial-port count and read service status, power and QPC frequency. Omit hostnames, addresses, GUIDs and device IDs. No automatic adapter queries or clock-control actions. A candidate is a lead. Use the repository's existing [documented adapter probe](../../windows_timestamps/probe_timestamp_caps.py) only on an identified, separately selected Ethernet interface. Require supported and active timing capabilities, a verified counter association and a GNSS-disciplined stratum-1 source with PPS and unambiguous UTC labels. No usable route today means physical characterization stays pending.

The implemented offline transfer model requires consecutive UTC-labeled PPS edges and two NIC hardware cross timestamps per scored event on the same calibrated hardware counter. The pulse latch and the NIC counter must share a verified clock domain. Alternative instruments need their own verified adapters. No assumption that an ordinary Ethernet dongle, serial message, or timestamp-capability flag meets the timing allocation.

## 2 • Simultaneous observations and independent input

Use a sealed, fixed-domain input per continuous run. Predeclare each event slot, the application roster and evidence class. Serialize canonical UTF-8 JSON with integer coordinates, digest links and strict field validation. Record a publication stream, independent of reference labels, and the actual application reply, Windows observation and query timing for each event. The application state is reconstructed from individual exchanges using the B12 clock and its existing voter rules, with no future observations entering the fit. The producer runs serially in this protocol. Reject overlapping or reversed publication and caller intervals. Keep signed rational slopes exact. Receipt visibility, late generation, domain and first-invalid age must be checked at actual return. A candidate value is provisional until validation. The full epoch, including a withheld timestamp, remains in the denominator.

Local test on the present 10 MHz QPC Windows host. Use three separate 65 s periods of 260 slots at 4 Hz, planned at 100 ms into the first cycle, spaced by 250 ms. Run ordinary desktop, one existing bounded hashing worker, then post-worker desktop. Retain actual start, end, worker lifetime, CPU, reported power and awake evidence. No inference about a thermal time constant. Use `Windows.sample` to bracket a precise read and retain adjustment begin and return. Use the lower QPC coordinate for the application event. Run the unchanged Python board with 32 prior generated cohorts and fresh four-operator synthetic updates every 5 s. Deliberately omit the 30 s update in each period without extending the old deadline. Check stale behavior and reacquisition. Track seven-read or single-read placement explicitly and reject late slots. Use the B12 known-answer fixture and recompute predictions offline. Do not compare the artificial UTC epoch to live Windows time. If AC, process health or a timing requirement fails, keep partial files separate. The live test remains local-only and is never eligible for external truth.

Holdout rehearsal and external intake use a separate evidence class. Freeze predictions before opening reference data. Bind the plan and exact predictions to the reference stream. Keep calibration pulses strictly earlier and disjoint from scoring pulses. Exclude the witness and aliases from input, rate, tuning and control roles. Require exact identities and independent paths. Record missing reference observations explicitly, including lock loss and uncertainty failures. An optional station observation must have a matching event, original timing bracket and receipt. Only use its relative increments inside the reference enclosure. Never subtract free-running TSF as an absolute UTC epoch. No station measurement is claimed when it is absent.

## 3 • Reference mapping

Derive an exact rational ns-per-hardware-tick scale from a separate earlier interval of at least three consecutive labeled pulses. Check every calibration interval, device and source identity, lock, step, leap state and a declared validity span. Independent justification of the hardware rate allowance, delay corrections and residuals is an external requirement. Do not fit the rate using the scoring pulses.

For a target observation require the first hardware cross timestamp to precede its QPC bracket and the second to follow it, using both system timestamps of each pair. Require monotone hardware ticks and valid held-out pulse coverage. This brackets the observation in reference time without a bound on QPC oscillator slope. Translate the hardware offsets from the pulse with the frozen calibration. Round uncertainty outward including tick placement, the two-cross aperture, hardware-rate growth, source, transfer, calibration and absolute residual biases. Charge the source once. Require source ≤50 µs and total reference ≤100 µs including source. Fund the application separately. Refuse missing terms, label ambiguity, invalid association, duplicate identities and reused calibration. Do not fabricate physical provenance from hashes.

A reference interval [L,H] and a stamp p imply signed error [p−H,p−L]. Report both limits and conservative absolute tails. Treat Windows and application time as observations inside the same externally enclosed bracket. Rank a pair only when the entire absolute-error band of one is strictly smaller than the other's, otherwise retain uncertainty. Use the B13.2 return-time model for the Windows adjustment analysis and keep its residual separate from the independent lane.

## 4 • Held-out oscillator and fit-relative holdover

At 1, 5, 10, 30 and 60 s scheduled horizons, score the actual elapsed QPC duration d. Keep every possible slot pair and explain exclusions. For two independently mapped UTC intervals the accumulated nominal error lies in

```text
[L_end − H_start − d, H_end − L_start − d]
```

Subtract the frozen start model's exact displacement between the two coordinates for the fitted-residual interval. Never refresh that fit with evidence inside the scored interval. Use the difference of the two rounded projections, retaining rounding in the comparison. Offline projection after expiry is diagnostic only. Require a released start to evaluate a fitted hypothesis. Do not require an end release to evaluate holdover. Keep reference-only nominal testing independent of application state.

Classify a tolerance as covered when the whole interval fits, violated when the intervals are disjoint, and unresolved otherwise. Test nominal 100 ppm and hypothetical residual rates including 2, 5, 10, 20, 50 and 54.5948 ppm. Count provisional budget feasibility independently from observed compatibility. A candidate with an untested rate remains unqualified even with perfect synthetic coverage. No trajectory screening on the tested nominal rate. Include controls for a rate excursion, a shared erroneous point, missing interior observations, wrong epoch, mixed source roles, excessive latency, equality and one-unit over, exact deadlines, signed drift and held-out label corruption.

At R = 127,026 ns and d = 5 s, a direct residual-rate allowance would have to be ≤54.5948 ppm under the 400 µs cap. With an additional 20 ppm motion charge, nominal growth must remain ≤34.5948 ppm. Two ±100 µs reference endpoints alone permit ±40 ppm ambiguity over 5 s and ±200 ppm over 1 s. Report minimum horizon to resolve each candidate under a zero midpoint residual. Keep the existing 100 ppm nominal envelope and fitted-motion charge live.

## Validation, use and rollback

Run the new unit tests first, then compilation, MSVC-enabled module and repository tests, frozen suites, Ruff, mypy, pinned station rehearsal, documentation, index and diagram checks. Reproduce B12 witness, B13.1 native and B13.2 stability digests. Use a separately computed oracle and a clean published export. Test changed bytes, resealed changes, wrong evidence class, missing support, stale state, invalid outputs and no overwrite. Read back GitHub and the existing Obsidian notes. No new dependency. Example commands from `research/utc_quorum`, with fresh private destinations under existing parents, are

```powershell
python -B -m verification.reference_inventory --output results/b133-host.json
python -B -m verification.reference_trial --execute --output runs/b133-local
python -B -m verification.reference_study --local runs/b133-local --output results/b133-local.json
python -B -m verification.reference_study --rehearse --example-dir runs/b133-example --output results/b133-demo.json
python -B -m verification.reference_study --bundle $bundle --output results/b133-review.json
```

Exit 0 denotes a completed diagnostic. Exit 1 denotes an arithmetic disagreement, 2 a refused input or operational error, 3 a hold, interruption or incomplete evidence where required. No exit grants physical qualification. Stop local execution with Ctrl+C. Revert the incremental code and generated indexes together for rollback. Preserve private recordings with their exact sources. No service or clock configuration should require restoration.
