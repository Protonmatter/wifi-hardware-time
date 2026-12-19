# B13.3 • Independent reference runbook

[Protocol](EXPERIMENT-B13.3.md) · [Results](FINDINGS-B13.3.md) · [B12 contract](WITNESS-B12.md) · [R12 source requirement](SPEC.md#p12-an-independent-reference-l3)

## What exists

- `verification.reference_inventory` checks the local Windows host for candidate paths. It emits counts without names, IP addresses or device IDs. It cannot confirm a PPS input or an independent route.
- `verification.reference_trial` runs three bounded periods with real host reads and a **generated application clock**. It never records an external reference or station timestamps.
- `verification.reference_replay` reconstructs the clock from voter exchanges and the publication log. It reproduces every returned value and disposition before scoring.
- `clock_observer.reference` derives reference intervals from a PPS latch and two hardware cross timestamps enclosing the target event. `verification.reference_adapter` checks normalized cross timestamps against the original Windows records. These modules read files only.
- `clock_observer.qualification` scores the Windows reading, previous adjustment forecast, application estimate, reference-relative QPC movement and optional station differences. Tests of proposed rate allowances have no path back to the serving code.
- `verification.reference_study` freezes inputs, seals a separate reference stream, scores a completed bundle and exports a worked example. The GNSS receiver, pulse latch and hardware capture remain external to this software. Instrument-specific decoding, calibration and custody need independent review.

## Standard user procedure

Use Python 3.11+ in `research/utc_quorum` with new private destinations below existing parents. No administrator rights, network time access or adapter selection are needed for these commands. A nonzero exit for a held inventory is expected on a Wi-Fi-only host.

```powershell
python -B -m verification.reference_inventory --output results/b133-host.json
python -B -W error -m unittest tests.test_reference_math tests.test_reference_study tests.test_reference_adapter tests.test_reference_trial -v
python -B -m verification.reference_study --rehearse --example-dir runs/b133-demo --output results/b133-demo.json
python -B -m verification.reference_study --bundle runs/b133-demo --output results/b133-check.json
if ((Get-FileHash results/b133-demo.json).Hash -ne (Get-FileHash results/b133-check.json).Hash) {
    throw "Example result changed"
}
```

The inventory uses local Windows PowerShell, a 30 s subprocess timeout and standard Windows adapter, PnP, serial-name and service enumeration. The port count and product-name matches are hints. A remote GNSS server need not appear as a local device. Capability and PPS lock stay unknown.

### Optional local trial

Only the first command below starts a measurement. Require reported AC, 10 MHz QPC, about four minutes, a writable private parent and no concurrent timing workload. The middle period runs a bounded CPU hashing child. The observer reads power, awake time, CPU counters, adjustment state and one bracketed precise wall timestamp at each event. It uses the Python reference reader. No native image is loaded from the recording. Stop with Ctrl+C. Preserve partial data separately and never concatenate attempts.

```powershell
python -B -W error -m verification.reference_trial --execute --output runs/b133-local
if ($LASTEXITCODE -ne 0) { throw "Retain this attempt and check power and worker coverage" }
python -B -W error -m verification.reference_study --local runs/b133-local --output results/b133-local.json
```

Require the three completion lines, `trial.json`, `period-1.json` through `period-3.json` and `complete.json`. The replay checks the source and plan hashes, serial publication order, worker lifetime, event brackets and a separate fixture oracle. A missing slot stays in the denominator. Late validation at or after the end of a slot prevents sufficient status. The 30 s missing update must be stale and the 35 s recovery event must be valid. The local check requires at least 95% of scheduled reads and usable adjustments in each period. Sufficient means enough observations to exercise this local procedure. The simulated epoch has no measured relationship to the host wall.

## Establish the physical route separately

1. Identify the GNSS-disciplined stratum-1 source and independently substantiate ≤50 µs including residual bias. Verify UTC association of the second label and the physical PPS edge, leap status, continuous lock, counter continuity, antenna, cable, receiver, environmental and delay allowances. Preserve the native logs. Do not permit this clock or its aliases in the application roster, fitted rate, controller or tuning.
2. Establish an Ethernet route physically separate from the Wi-Fi test path. Require evidence of actual traffic routing, timestamp location and asymmetry. Record the selected adapter and firmware privately. Consult [supported capabilities](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getinterfacesupportedtimestampcapabilities) and [active capabilities](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getinterfaceactivetimestampcapabilities) separately. The [capability structure](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_timestamp_capabilities) describes nominal frequency and cross timestamp support. It cannot establish calibration. The existing [Windows probe](../../windows_timestamps/probe_timestamp_caps.py) is for a separately authorized, explicitly selected adapter. It can issue a cross-timestamp query. Do not point it at the held station path.
3. The PPS edges must be latched on the **same verified counter** as the wired hardware stamps, or translated by a separately validated instrument before use. A GNSS server plus a USB Ethernet link alone does not establish this. Microsoft defines the [hardware cross timestamp](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_crosstimestamp) with a QPC observation on either side of the hardware reading. See also [CaptureInterfaceHardwareCrossTimestamp](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-captureinterfacehardwarecrosstimestamp). Two such records must surround the target. One cross stamp or a serial message arrival cannot satisfy this contract.
4. Use an earlier, separately identified train of at least three consecutive valid calibration edges. The first held-out edge must be the **next** UTC second on the same counter. Check the hardware progression over this handoff. If an edge label is missing, start a fresh calibrated epoch. Preserve explicit invalid lock or leap flags where labels are present. Never repair a step by shifting all labels. Freeze the calibration, rate allowance and biases before scoring. Keep scoring labels inaccessible to the predictor, including while collecting hardware logs. Use separate custody or an externally witnessed digest. The software cannot prove prior blindness.

## Private normalized intake

Use the exported synthetic example as a schema illustration only. For physical intake build a fresh external recording from native data. Work with an immutable copy. No unsupervised import of instrument executables. The format is `clock_observer.capture.encode` canonical UTF-8 JSON with a trailing LF. Use whole numeric ns for elapsed QPC coordinates and UTC, integer Hz and ppb, strict booleans and explicit nulls. The Windows cross records retain their SDK tick representation. Maximum file size is 16,000,000 bytes per member. Files are fixed children of the selected folder. Archive the original raw streams separately.

| File | Requirements |
|---|---|
| `calibration.json` | `wht/pps-cross-v1`, kind `external`, distinct run, matching boot, epoch, frequency and layer, source, aliases, counter and independent Ethernet path. Include validity limits, stratum 1, GNSS and PPS flags, training pulses, independently justified hardware elapsed-time rate allowance and source, transfer and calibration terms. |
| `predictions.json` | `plan` with `wht/reference-events-v1`, kind, run, boot, epoch, 10 MHz frequency, `qpc-wall-bracket` layer, path, label, QPC start, 4–3,600 slots at 4 Hz, exact roster and roles, and calibration digest. Include `updates`, `events` and end. Use the actual logged voter exchanges. Generated cohorts and virtual identities cannot be promoted to physical evidence. |
| `updates` | Sequential index from zero, cut, complete `application.Exchange` rows, publication stamp and post-install visibility. Pre-run training may have null publication times. Published updates must be serial and may not overlap a caller. Publication, caller and clock timestamps use a 100 ns grid. The external application may abstain. Do not renew time on missing support. |
| `events` | One entry per scheduled slot or null. The event number is `event-N` starting at zero. The event begins 100–250 ms into each slot, with an exclusive upper endpoint. Preserve the exact QPC bracket, full one-read `Observation`, Python caller result and optional station row. The caller is timed after the adjustment return. Validation must precede the deadline. Never consume a provisional result. |
| Optional `station` | Repeat the event identity. Record station clock ID, station epoch, sequence, TSF microseconds, QPC bracket and availability. Require both brackets inside the same two crosses. Only consecutive, uninterrupted observations from one station epoch contribute. The score uses changes, not the absolute TSF origin. Keep null when unavailable. Separate acquisition authorization and physical validation remain necessary. |
| `calibration.bin`, `windows.bin`, `voters.bin`, optional `station.bin` | Original private captures. Each must be distinct and nonempty. These non-NDIS logs are digest-bound, with native-to-normalized fidelity subject to independent review. |
| `freeze.json` | Pre-reference digests of calibration, prediction population and corresponding native captures. Preserve independently before reference disclosure. |
| `reference.json` | Repeat kind, run, counter, path, source and digests. Supply consecutive scoring pulses and a row for each event or explicit null. Each pulse records the integer UTC second in ns, hardware tick, QPC receipt ns, lock, step and leap status. Each row repeats the exact event, references a zero-based preceding pulse, carries both cross triples and gives reference availability after caller validation and following pulse receipt, at most 3 s after the event bracket. Both crosses must fit one pulse interval. |
| `pps.bin`, `cross.bin` | Original held-out PPS log and ordered, paired `ndis-query/v1` cross records for each non-null reference. The latter uses JSON Lines as emitted by the [existing helper](../../windows_timestamps/ndis_query_probe.c). The reader validates fields, activity uniqueness, API results, call enclosures and both normalized triples. `counter` is `nic-` followed by the SHA-256 of the canonical array of lower-case GUID, integer LUID and interface index. See `reference_adapter.clock_id`. |
| `receipt.json` | Digest of the freeze, the held-out observations and their native captures. A reseal is a different evidence set. |

The supplied reader supports the specified cross-log shape only. A different instrument, calibration discontinuity, relabeled fixture, rate-training leak or unknown timestamp layer requires a new reviewed adapter or recording. Cross records must come from a separately approved setup. This workflow issues no hardware call.

### Freeze, import and verify

Prepare calibration, predictions and their native evidence in `$bundle`. Keep the separately recorded PPS and cross streams outside it until after the first step. The following operations read files and write a fresh artifact each time.

```powershell
python -B -m verification.reference_study --freeze $bundle --output (Join-Path $bundle 'freeze.json')
if ($LASTEXITCODE -ne 0) { throw "Prediction intake failed" }
# After independently preserving the freeze, import reference.json, pps.bin and cross.bin.
python -B -m verification.reference_study --seal $bundle --output (Join-Path $bundle 'receipt.json')
if ($LASTEXITCODE -notin 0,3) { throw "Reference intake failed" }
python -B -m verification.reference_study --bundle $bundle --output results/b133-external.json
```

## Interpretation and rollback

Inspect `score.disposition`, each horizon's scheduled count, unsupported starts, nominal and fit-relative classifications, and the separate `within_cap` counts. The `phase_` outcomes are offline projections at eligible budgets. They never become new application readings. `median2` is twice the median. P95 and p99 are nearest ranks. `adjustment` is the one-step prediction from the prior wall and adjustment at the new lower counter coordinate. `scales` compares longer frozen predictions with return-time replay, both relative to Windows. `station_change_upper_ns` measures the magnitude of disagreement between elapsed station time and the reference interval including ±1 µs TSF quantization.

Exit 0 means a completed diagnostic or staged operation. Exit 1 denotes a numerical disagreement. Exit 2 denotes invalid input, failed setup or reused output. Exit 3 denotes a missing Ethernet candidate, interruption or insufficient data. A complete study needs references at every planned event, at least one eligible starting prediction for each planned horizon (1, 5, 10, 30 and 60 s), usable adjustment coverage and no late validation. With at least 481 scheduled events the report adds a supplemental 120 s diagnostic. Check its available start count separately. A complete run can still contain rate violations or unresolved tests. `physically_verified` and `campaign_pass` always remain false. Absolute UTC accuracy, controller verdict and physical rate qualification remain unavailable.

Use only new destinations. Preserve incomplete attempts and matching source revisions. Revert the B13.3 commit with both generated indexes for code rollback. Restore the pre-edit handbook snapshot for notes. No clock, service, driver, network or power setting requires rollback.
