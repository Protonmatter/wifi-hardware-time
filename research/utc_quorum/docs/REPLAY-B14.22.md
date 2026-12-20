# B14.22 • Reproduction and audit procedure

[Plan](EXPERIMENT-B14.22.md) · [Reader protocol](AUTHORITY-B14.22A.md) · [Native FIFO](NATIVE-B14.22B.md) · [Proof and workloads](PARITY-B14.22B.md) · [Future experiment](PROTOCOL-B14.22B.md)

Use Python 3.11 or later and a C++17 compiler from `research/utc_quorum`. Full reproduction used a standard-user MSVC 14.44 ARM64 developer shell, Python 3.14.3 and the original private inputs. Keep the output directory local, existing and private. Every new filename must be unused. No network peer, live trace, adapter API, hardware operation, privilege, service or settings change is needed.

## Generated verification

~~~powershell
python -B -W error -m unittest tests.test_authority22 tests.test_authority_native22 tests.test_labels22 tests.test_label_native22 tests.test_holdout22 tests.test_sensitivity22 -q
python -B -W error -m verification.study22 --simulate --output "$out/authority-control.json"
python -B -W error -m verification.labels22 --simulate --output "$out/buffer-control.json"
python -B -W error -m verification.holdout22 --simulate --output "$out/omission-control.json"
python -B -W error -m verification.sensitivity22 --simulate --output "$out/power-control.json"
~~~

The first program checks the clock and authority tests including the simulated effect race. The second checks native interval and queue controls with an independent Python audit. The last two check omission behavior and the simultaneous shift of all clock words. Keep the plan and profile bytes intact. Compiler-dependent tests must run on the native validation host. Report skips separately.

## Private replay

Use the five existing session directories, the B14.17 historical report, B14.18 timing report and two distinct original timing folders. Supply trusted manifest digests independently from the stored ledgers.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.study22 @inputs --replay $authorityLedger --digest $authorityDigest --output "$out/authority-replay.json"
python -B -W error -m verification.labels22 @inputs --replay $queueLedger --digest $queueDigest --output "$out/queue-replay.json"
python -B -W error -m verification.holdout22 @inputs --output "$out/omissions.json"
python -B -W error -m verification.sensitivity22 @inputs --output "$out/power.json"
~~~

For the all-tick and queue audit alone, omit `--replay` and `--digest` from the labels command. A new local timing block requires a fresh output file and `--measure $newFolder` instead of both replay arguments. The A program runs 192 bounded active CPU trials. The B program runs 18 queue batches. Keep them separate. Each reserves its own evidence directory, binds inputs and sources, then writes the manifest after recording. Never overwrite a failed attempt. The original study uses the 10 MHz physical counter for A and exact image identities for both timed replays.

The first A transcript validator allowed certain impossible refusal names on synthetic validated tickets. The revision compares authority, expiry and replacement precedence before accepting such a record. The exact first manifest and reservation remain pinned. For that block only, the original Python fingerprints are checked against the original recording separately from the replay's source list. No relaxation applies to native images, timing bytes, inputs or order. Compare all counts and decisions. The extra indicator `retrospective_refusal_check` identifies this check. No other original source set is accepted.

Exit 0 indicates generated agreement. Exit 1 signals a discrepancy. Exit 2 covers invalid requests, evidence or execution. Exit 3 means completed unqualified research. A successful replay cannot establish that a source support condition was true physically. Keep raw evidence, machine information, absolute clock readings and proprietary inputs private. Only aggregate evidence belongs in the review. Rollback consists of reverting this research revision and restoring only the affected handbook files from their snapshot. No machine configuration needs restoring.
