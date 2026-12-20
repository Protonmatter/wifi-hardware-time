# B12 wired witness • Private intake and scoring

[Results](FINDINGS-B12.md) · [Plan](EXPERIMENT-B12.md) · [Commands](LOCAL-CLOCK.md#experiment-b12)

**Current state.** The parser and interval scorer are usable offline. The only worked example is synthetic. A hardware adapter, independent review of the physical route, proof of clock ownership and a qualified UTC campaign remain open. Keep raw data private.

## Rehearsal

From `research/utc_quorum` choose a fresh folder and unused reports. Normal user permissions and the standard library suffice. No network, GNSS or clock APIs run.

```powershell
$dir = Join-Path $env:TEMP ("b12-demo-" + [guid]::NewGuid().ToString("N"))
python -B -m verification.witness_review --rehearse --example-dir $dir --output "$dir.demo.json"
if ($LASTEXITCODE -ne 0) { throw "Example failed" }
python -B -m verification.witness_review --bundle $dir --output "$dir.review.json"
if ($LASTEXITCODE -ne 3) { throw "Expected incomplete pairs" }
if ((Get-FileHash "$dir.demo.json").Hash -ne (Get-FileHash "$dir.review.json").Hash) {
    throw "Different evidence or score"
}
```

The fixture intentionally has six events, five reference observations, four pairs and eight normalized artifacts. Each of the six outcomes occurs once. The rehearsal succeeds when it reproduces that answer. Reading it as a submitted bundle returns 3 because two events are unpaired. The two reports must match. Existing destinations are refused. Retain partial directories separately. Rollback only requires archiving or removing the newly created example and reports.

## From hardware to a private bundle

1. Before acquisition, isolate the reference. Identify the GNSS-disciplined stratum-1 source, PPS output and UTC second labeling. Document antenna, cable, receiver and transfer delays, lock and holdover limits. Trace the independent Ethernet route, hardware timestamp location, cross-clock mapping and how the application event is observed. Verify no shared Wi-Fi hop or hidden reference use by voters, rate fitting, tuning or controllers. Names alone cannot prove this. Record firmware, counters, GNSS status, leap handling, link changes, epoch boundaries and the complete measurement chain.
2. Calibrate on distinct earlier pulses. Retain native captures and calibration records with hashes and the adapter version outside this normalized bundle. Define the validity interval, residual biases and radii before scoring. Verify the full UTC second by an independent label and an unambiguous PPS edge. Reject steps, ambiguous leap states, lock loss and invalid transfer. Split epochs on restart or discontinuity. Confirm QPC rate assumptions independently. A missing observation must remain visibly missing.
3. Freeze the run, configuration, roles, workload, schedule, comparison point and expected denominator. Record both predictions for the identical QPC event interval, including explicit abstentions. Finalize their digest before opening held-out witness observations. Use separate operators or enforced access controls for a blinded trial. Preserve acquisition and publication logs to replay both releases independently. A timestamp declaration cannot prove that blindness.
4. Join by exact structured identity only. Do not join by nearest wall time. Map each pulse and elapsed interval into UTC at the declared layer. Charge bracket width, interpolation, network asymmetry and calibration uncertainty without double counting. Audit the raw-to-normalized conversion separately. Restrict the input to a private immutable directory. Run `verification.witness_review --bundle` on it and keep all scores, failures and receipts.

## Version 1 interface

Use the exported example and [validator](../clock_observer/witness.py) as the field-level contract. JSON is canonical `clock_observer.capture.encode` output in bytes. Every digest is lowercase SHA-256. Use integer ns for QPC coordinates and UTC stamps, integer Hz for counter frequency, nonempty stable ASCII identifiers, true booleans and explicit nulls. No extra keys. An input file has a 16,000,000 byte limit. Normalized artifacts share a 64,000,000 byte allowance.

| File | Required evidence |
|---|---|
| `plan.json` | `wht/wired-witness-v1`, kind, run, boot, epoch, Hz, layer, path, role lists and 1 to 10,000 ordered, nonoverlapping events. Each has the same domain and its own ID and QPC lo/hi. Brackets are at most 1 ms. |
| `predictions.json` | Plan digest, one row per scheduled event in order, application and comparison states. Record availability by event start, validation at or after event end, generation and expiry. Both released stamps need validation strictly before expiry. The application radius cannot exceed 400,000 ns. Withheld stamps and radii must be null. |
| `calibration.json` | Class, source, different calibration run, GNSS, stratum, PPS, validity limits, earlier pulse labels, normalized artifact digest and five explicit terms. |
| `mapping.json` | Plan and calibration hashes, source, distinct path, Ethernet, same layer and event association, UTC scale and artifact digest. |
| `witness.json` | Mapping and prediction digests, source, run and capture digest. Each observation repeats the exact event. Positive whole-second UTC pulse plus elapsed ns in [0, 10⁹), valid lock, clear leap state and no step. Available strictly after both validations and within 3 s of event end. The full interval must be inside calibration validity. |
| `artifacts/<sha256>.bin` | Canonical typed calibration, mapping, capture index and individual event objects. [Artifact validation](../verification/witness_review.py) rederives the expected bytes. These are normalized declarations. Preserve original instrument data separately. |
| `receipt.json` | Schema and digests of the five JSON inputs, written last. A consistent set of hashes detects changed bytes but cannot authenticate a publisher. |

For each of source, transfer, calibration, association and holdover, charge `abs(residual_bias_ns) + radius_ns`. Use positive bias when the mapped reference reads ahead of truth. The bias is residual after fixed corrections. Opposite signs cannot cancel. Source ≤50 µs and total including source ≤100 µs. The association radius alone must fund at least half the bracket width. The reader also checks whether a trajectory at nominal QPC ±100 ppm could enter every label interval in order. This is a consistency screen.

A stamp `p` against [L,H] has signed error [p−H,p−L]. The smallest possible absolute error is the distance to the interval. The largest is the farther endpoint distance. Per-lane statistics include every released stamp that has an admissible witness, even if its peer abstains. Interval coverage describes whether the submitted band contains the whole reference interval, overlaps part or is disjoint. Equal points tie. Otherwise a winner must be strictly closer at both endpoints. Touching the bisector leaves the ranking unresolved. Fields named `median2` are twice the median.

Exit 0 means successful rehearsal or complete arithmetic scoring inside the allocations. Exit 1 is a rehearsal disagreement, 2 an input or I/O error and 3 an over-budget or incomplete submission. The parser leaves physical authentication, release replay and campaign acceptance false. UTC accuracy and controller verdict stay null, including for a structurally valid external submission.

## Separately approved controller experiment

First collect **simultaneous** Windows and application readings with the same independent witness and unchanged clock owner. Use isolated equipment and separate approval for any subsequent crossover. Verify a single active controller in each arm. Match the upstream source, protocol, adapter, timestamp layer, network path, workload and scoring reference. Randomize and balance order, reset state, predeclare convergence, holdover, discontinuity rules and stopping criteria, and retain failed periods. Score distributions per block and workload with uncertainty and abstention. Switching transport and controller together cannot identify the effect of the controller. Record original settings and verify restoration of clock owner, service, source, lock, offset and normal host operation before returning the lab host. No service-control action is part of this reader.
