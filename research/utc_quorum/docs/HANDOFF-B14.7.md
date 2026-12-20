# B14.7 • Test the offline station handoff

[Protocol](EXPERIMENT-B14.7.md) · [Quiescent test](QUIET-B14.7.md) · [Findings](FINDINGS-B14.7.md) · [Identity](IDENTITY-B14.6A.md) · [Delivery](DELIVERY-B14.6B.md)

## Reproduction

Use a trusted checkout and Python 3.11 or newer in `research/utc_quorum`. No device handle, active adapter, time service, special privilege or installation is required. Choose unused output paths in an existing private folder. The repository's station replay uses the Windows Python bindings. The pure decision model and native differential tests can also run on Linux with a C++17 compiler and thread support.

```powershell
python -B -W error -m unittest tests.test_station_handoff tests.test_handoff_study tests.test_handoff_native -q
python -B -W error -m verification.handoff_study --simulate --output ./handoff-python.json
```

To exercise native code, use a matching MSVC developer environment on Windows. The Surface measurement used ARM64 target tools. Set `WIFI_TIME_NATIVE_CC` to the matching `cl.exe` if it is not first on PATH. The portable test uses `c++` on Linux. Without a compiler the optional native unit class skips. Explicit native CLI requests fail if no suitable compiler is available.

```powershell
python -B -W error -m verification.handoff_study --native --simulate --output ./handoff-control.json
python -B -W error -m verification.handoff_study --benchmark --paced --output ./handoff-local.json
```

The second command builds once for both measurements. Omit `--paced` for only the back-to-back loop. The optional producer waits add about 65 seconds or more. `--benchmark` implies native verification. It does not read a capture. Keep the machine's normal settings and record workload separately when comparing machines. Elapsed measurements will vary.

Historical replay requires the five original private folders in any order and all local Git objects for the pinned validator. Assign `$S1` through `$S5` to these folders.

```powershell
python -B -W error -m verification.handoff_study --native --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./handoff-history.json
$code = $LASTEXITCODE
if ($code -eq 3) {
    $study = Get-Content -Raw -LiteralPath ./handoff-history.json | ConvertFrom-Json
    $study.historical.outcomes
    $study.historical.sessions
}
```

| Exit | Interpretation |
|---|---|
| 0 | Generated controls or measurement protocol completed. See `native_checked` and `kind`. |
| 1 | Reference, worker, historical totals or arithmetic disagreed. Stop interpretation. |
| 2 | Invalid inputs, missing Git objects, compiler or runtime error, timeout or used destination. Keep partial files separate. |
| 3 | Expected complete historical hold. All observations remain ineligible. |

The tool reads local inputs, optionally builds a private temporary executable, runs it with bounded input and a timeout, removes its working directory on normal exit, and exclusively creates one versioned JSON output. No code is loaded from a recording. Reversal requires only retaining or removing the new output and reverting the scoped source change with regenerated indexes. No system or hardware rollback is needed.

## Protocol

[station_handoff.py](../clock_observer/station_handoff.py) is the pure integer reference. [station_handoff.cpp](../verification/station_handoff.cpp) implements the worker with copied fixed-width values. [native_handoff.py](../verification/native_handoff.py) builds the reviewed source and verifies the executable digest before invocation. [handoff_controls.py](../verification/handoff_controls.py) provides deterministic synthetic traces. [handoff_study.py](../verification/handoff_study.py) binds the two earlier studies and generates `wht/station-handoff-v1`.

One trace represents a fresh isolated test operation with one outstanding permit. Each event has a kind, a nondecreasing 10 MHz QPC time, epoch, sequence and four integer words. Times and identifiers stay in the declared range. The wire bound of ±4 × 10¹⁵ protects signed 64-bit intermediates. The native process receives numeric records on standard input. Its output describes only a decision, unresolved ownership and synthetic placement arithmetic. Use the wrapper for all evidence.

| Event | Values and requirements |
|---|---|
| BEGIN | Positive token, generation, source and exclusive deadline after the trigger. Positive epoch and sequence. No second permit. |
| TERMINAL | Observed terminal state 1 for success, 2 for failure, plus required persisted receipt, ready state and eligibility indicators. A failure can clear pending ownership without granting eligibility. |
| REPORT | TSF integer, entire echoed token, source and valid timer selector. A zero selector is possible with explicit validity evidence. |
| SOC | SoC integer, inclusive calibrated host bracket in QPC ticks, matching selector. |
| DELAY | Low 32 bits of TSF minus SoC, signed lower and upper TSF-minus-SoC skew in ns and nonnegative additional mapping error in ns. |
| MARK | Processing marker after terminal. All payload fields zero. This can precede final observer receipt. |
| GATE | Complete 15-bit evidence mask, same publication generation, exclusive expiry, matching selector. Only after both branches. |
| READ | Current generation, current identity, continuity, health and publication mask, source and zero reserved field. |
| LOSS, CANCEL, RESET | Permanent refusal for this trace. A matching later terminal may discharge ownership. A stale or reversed terminal cannot. |

The group order is REPORT, SOC, DELAY. The controller order is TERMINAL, MARK. Either can lead. The gate requires both, including when all five events share a tick. A late revocation or extra event in the submitted envelope is checked before final return. Scope ends at the envelope boundary. There is no external device or asynchronous post-return callback.

The gate needs every declared property in `PROOFS` including the original screen, schema, station event class, mapping, ownership, continuity, freshness, shared event, calibration, identity, loss, health, required persistence, safe flush and valid source. The read requires all four current checks. These are modeled assertions. The program cannot establish their truth from a bit set. The demonstration supports only solicited requests with a matched echo. Autonomous events and tokenless requests need their own independently defensible contracts.

## Placement and expiry

Use signed interval addition as defined in the protocol. A positive skew means the TSF reading followed the SoC reading. Both complete intervals must follow the trigger and precede their corresponding receipt. Round the midpoint down to a whole ns and use the farther endpoint for the half-width. This symmetric enclosure extends one ns below the original lower edge for an odd integer width. The 25,000 ns placement gate is inclusive.

At READ reject an expired operation or generation change. Recompute the 200 ppm single-anchor guard at the supplied event time. Compare the exact numerator `(25,500 + p) × 5,000 + age + p` with 500,000,000 using strict inequality. The fixed term accounts for a 25 µs jump and 0.5 µs quantization. The denominator is 5,000 for a result in ns. A passing generated test has no UTC interpretation. The B13 board and its publication checks remain independent.

## Queue and fault behavior

The single producer copies one event at a time into a 16-entry bounded ring. The consumer waits on a condition variable protected by the same mutex as the queue predicate. After the entire envelope is checked the producer receives a by-value completion through a second guarded condition variable. There is no polling sleep in the handoff. A deliberately oversized envelope holds the queue lock until insertion 17 fails, discards the batch and reports overflow with unresolved ownership. Inputs longer than 32 events or 16,384 cases per call are refused by the transport. A full queue is never allowed to overwrite an earlier record.

A completed refusal with `pending=true` means a real owner would have to retain the operation, stop issuing permits and arrange verified drain or quarantine. Cancellation alone cannot authorize reuse. In this test each subsequent trace is an independent fixture. Destruction joins the software thread only. There is no simulated recovery claim across traces.

## Evidence boundaries

The historical reader rechecks the original timing groups, receipts, schedule, controller outcomes, loss, link, timing-domain and firmware status, input hashes and previous service counts. Trace keys represent host-side associations only. No firmware echo, independently calibrated event bracket or signed skew is reconstructed from these records. The processing and complete-reader join supplies the time for a negative gate and read probe. Those probes are synthetic. Group-level receipt times are measured. Unassigned groups enter without a permit. The historical origin is selected outside the event payload. Even fully positive generated records submitted to archive mode must stay refused.

The measurement uses steady-clock durations on a native worker. `first` spans dispatch to handling of the first event, `handled` spans dispatch through decision, and `returned` includes the notification back to the producer. The optional `dispatch_late` is from target to actual dispatch, and `target_to_return` includes both lateness and handoff. The scheduled quiet interval is excluded. All rows retain the common start where applicable. Do not add marginal percentiles. The reported p95 and p99 are nearest-rank order statistics. At 300 observations p99.9 equals the maximum.

No benchmark includes live request issue, driver completion, TSF acquisition, ETW delivery, logging, durability, verification of physical evidence, real clock publication or real-time application scheduling. The generated proof flags and simulated event-time coordinate remain fixed while the host elapsed time is measured. A complete integration would need to re-read live state and time at use, enforce durable ownership, prevent stale work across operations, handle device lifecycle, and validate event provenance independently. Performance cannot close these gaps.
