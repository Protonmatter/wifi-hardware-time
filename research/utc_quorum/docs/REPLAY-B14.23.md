# B14.23 • Offline audit and reproduction

[Technical plan](EXPERIMENT-B14.23.md) · [Transaction](FINDINGS-B14.23A.md) · [Paced output](FINDINGS-B14.23B.md) · [Cutoff calculation](CUTOFF-B14.23B.md)

Run with a standard user from research/utc_quorum, Python 3.11+ and a C++17 compiler. The original build used MSVC 14.44 ARM64, warnings as errors and a 10 MHz performance counter. Use an existing private output directory in $out. Choose unused output names. No adapter access, trace provider, network peer, scheduling policy, elevation or service change is involved.

## Generated checks

~~~powershell
python -B -W error -m unittest tests.test_commit23 tests.test_commit_native23 tests.test_cutoff23 tests.test_placement23 tests.test_pace23 tests.test_pace_native23 tests.test_interior23 -q
python -B -W error -m verification.commit23 --simulate --output "$out/commit-controls.json"
python -B -W error -m verification.pace23 --simulate --output "$out/pace-controls.json"
python -B -W error -m verification.cutoff23 --simulate --output "$out/cutoff-controls.json"
~~~

- The commit checker requires a reversible effect under the same lock as withdrawal. It also exercises an intentionally unsafe split check.
- The paced worker replays virtual waits, eligibility boundaries, delayed validation, FIFO saturation, recovery and tie cases. The focused native tests include a short generated real-time check.
- The cutoff checker combines the exact eligibility sweep and the earlier native kernel. It verifies the distinction between a change at the evidence cutoff and a later change at the delivery deadline.

## Private reproduction

Use the original unmodified [B14.22 inputs](REPLAY-B14.22.md), the B14.23 ledgers and independently retained manifest digests. Rebuilding with a different compiler can change binary identity. Acquisition, absolute counters, raw timings and input directories stay private.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.commit23 --replay $commitLedger --digest $commitDigest --output "$out/commit-replay.json"
python -B -W error -m verification.cutoff23 @inputs --output "$out/cutoffs.json"
python -B -W error -m verification.pace23 @inputs --replay $paceLedger --digest $paceDigest --output "$out/pace-replay.json"
python -B -W error -m verification.interior23 @inputs --replay $interiorLedger --digest $interiorDigest --output "$out/interior-replay.json"
~~~

The [interior extension](INTERIOR-B14.23B.md) separately replays eight additional trials at the fixed quartiles. Use a distinct evidence directory and its own manifest digest. It shares the tested worker and controls with pace23.

A new local CPU block uses --measure with a fresh directory in place of --replay and --digest. Run the two blocks separately and only for a new recorded experiment. The transaction block runs eight bounded trials. Paced output uses 15 unscaled excerpts, including two deliberate output stalls. Preserve incomplete reservations. A repeated benchmark cannot reproduce a prior timing transcript. Neither command requests new radio data.

Exit 0 indicates generated agreement. Exit 1 identifies an arithmetic or transcript discrepancy, 2 a refused input or execution error and 3 a completed, unqualified study. A report with missing inputs, IDs or prerequisites cannot qualify. Inspect the original reservation, input identities, compiler, source and bytes before diagnosing a discrepancy. The output ledgers are the only lasting local measurement effects. Reverting the research revision and restoring the affected handbook pages from their snapshot reverses publication. Keep all original measurements.
