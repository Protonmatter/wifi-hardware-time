# B14.24 • Verification and rollback

[Plan](EXPERIMENT-B14.24.md) · [Cancellation](FINDINGS-B14.24A.md) · [Delivery](FINDINGS-B14.24B.md) · [Delay calculation](READINESS-B14.24B.md)

## Preconditions and generated controls

From research/utc_quorum use Python 3.11+ and a C++17 compiler. Original timed runs used a standard Windows ARM64 developer shell, MSVC 14.44 and 10 MHz QPC. Use an existing private output directory in $out and fresh filenames. No live input, adapter access, network peer or clock, timer, power, service or priority changes are necessary.

~~~powershell
python -B -W error -m unittest tests.test_intent24 tests.test_intent_native24 tests.test_pace24 tests.test_pace_native24 tests.test_readiness24 tests.test_orders24 -q
python -B -W error -m verification.orders24
python -B -W error -m verification.intent24 --simulate --output "$out/intent-controls.json"
python -B -W error -m verification.pace24 --simulate --output "$out/pace-controls.json"
python -B -W error -m verification.readiness24 --simulate --output "$out/availability-controls.json"
~~~

The order enumeration emits JSON on standard output. It is a separate abstract model added after the forced trials. The intent controls compare publication order, lock order and expiry. The paced controls exercise masks, deadlines, conflict detection and FIFO behavior. The availability controls exercise the common-delay arithmetic. Native tests include short local generated workloads. Record skips explicitly if the environment lacks a required compiler.

## Original evidence

Use the exact prior inputs in the [B14.23 guide](REPLAY-B14.23.md). The two old paced directories must match the pinned original ledger digests. The new transaction and paced folders are distinct. Supply the manifest SHA-256 values from the separately retained record. Use output paths outside all evidence folders. Source, request and executable identities must match. A different compiler can produce a different image.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.intent24 --replay $intentLedger --digest $intentDigest --output "$out/intent-replay.json"
python -B -W error -m verification.pace24 @inputs --replay $paceLedger --digest $paceDigest --output "$out/pace-replay.json"
python -B -W error -m verification.readiness24 @inputs --startup $oldPaceLedger --interior $oldInteriorLedger --output "$out/availability.json"
~~~

For a new offline timing block, replace --replay and --digest together by --measure and a fresh directory for the corresponding intent24 or pace24 command. The programs reserve an immutable schedule, retain the transcripts and finalize the ledger with its manifest. Never reuse a failed reservation. Run the programs separately. The first schedules 24 local transaction trials. The second runs 32 real-time paced trials on the original schedules, approximately six and a half minutes plus build, checking and machine overhead. Readiness24 is deterministic replay and has no measurement mode.

The paced audit now attributes the first nominal delay to the first actual WAIT selection of that observation. A reset before selection can otherwise create a fictitious recovery statistic. The original block has a fixed reservation and manifest. Its two original Python fingerprints are matched for that block only. The current report identifies the new verification sources separately. All native bytes, compilation, original inputs, requests, controls, order and raw transcripts remain checked. No other reservation inherits this treatment.

Exit 0 denotes generated agreement, 1 a discrepancy and 2 an invalid request or execution error. Exit 3 denotes a completed unqualified measurement or archival report. Preserve failures for inspection. No exit permits publication to a live consumer or authorizes collection. For rollback, remove only disposable local outputs. Keep original evidence, revert the research revision and restore affected handbook files from their pre-write snapshot if necessary.
