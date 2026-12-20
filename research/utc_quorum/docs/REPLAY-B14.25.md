# B14.25 • Offline reproduction

[Study plan](EXPERIMENT-B14.25.md) · [Design and assumptions](DESIGN-B14.25.md)

Use a fresh short local extraction path. Run from research/utc_quorum with Python 3.11 or later and a C++17 toolchain. Windows measurements used the standard-user MSVC ARM64 developer environment. Use a private fixed-drive directory for $out with unused output paths. Nothing needs to access the adapter, send packets, elevate or change any clock or scheduling policy.

## Generated controls

~~~powershell
python -B -W error -m unittest tests.test_receiver25 tests.test_hybrid25 -q
python -B -W error -m verification.orders25
python -B -W error -m verification.receiver25 --simulate --output "$out/receiver-simulation.json"
python -B -W error -m verification.hybrid25 --simulate --output "$out/hybrid-simulation.json"
~~~

The first suite checks both consumers, admission, expiry, duplicate behavior, atomic ordering, native timing payloads, malformed data and pressure. The order checker prints the exhaustive counts and example witnesses. Its results represent possible interleavings. The three-policy simulation includes a case in which an apparently usable result conflicts with a delayed constraint. Retrospective credit remains zero.

## Replay with the original private inputs

Use the two earlier baseline and previous-application reports, plus the five unchanged folders used in [B14.24](REPLAY-B14.24.md). Supply the original ledgers and independently stored manifest SHA-256 values from B14.25. The complete original recordings and native images are deliberately excluded from the review package. The replays check source identities, image, input roster, canonical metadata, scripts and timing traces. A different compiler or checkout line endings can change the image or source hashes.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.receiver25 --replay $receiverLedger --digest $receiverDigest --output "$out/receiver.json"
python -B -W error -m verification.hybrid25 @inputs --sweep --output "$out/virtual.json"
python -B -W error -m verification.hybrid25 @inputs --replay $hybridLedger --digest $hybridDigest --output "$out/paired.json"
~~~

The virtual study is deterministic and contains no real waiting. The live flag inside the native fixture means it uses the host clock to pace a saved schedule. Neither mode is a new acquisition. The recorded workloads use distinct ledgers. To deliberately start a new local timing block use --measure followed by an unused directory in place of --replay and --digest. Run the two measurement blocks separately. The hybrid schedule contains six one-minute and 24 six-second selections with a final delivery horizon on each. A fresh block must have its own reservation. Do not use repeated trials to replace failures.

Exit 0 identifies generated agreement. Exit 1 identifies arithmetic or audit disagreement. Exit 2 indicates a bad request, missing toolchain, evidence mismatch or execution failure. Exit 3 is a completed, unqualified study. A replay that reproduces the data does not prove source accuracy. Review configuration and input alignment before diagnosing a difference. Retain all attempted ledger bytes privately.

## Recording and replay identity

The measured C++ sources, predeclared plan and ledgers remain unchanged.
The published Python verifiers include post-study corrections. For exactly
two pinned manifest and reservation pairs, [the ledger](../verification/ledger25.py)
reconstructs the earlier verifier hashes, checks four additional receiver
dependencies against the review copy and rechecks every transcript after
the final input check. All other replays require the current binding. Compare
`timing.recording` with the original reservation and the top-level `binding`
with the verifier checkout. The original receiver reservation did not cover
those four dependencies. The supplementary check cannot retroactively
establish what ran outside the recorded identity.

P25 echoes policy and frequency but omits the real-time flag. On Windows
both modes report 10 MHz. A timed audit needs the original request, including
its mode, bound to the trace by the trusted manifest. A standalone trace or
a caller-supplied string cannot prove pacing. Use immutable private inputs.
The final digest pass detects changes through that check only.

## Rollback and integration

Return to the previous revision in a separate extraction to reproduce the earlier studies. If removing this revision, revert its commit and regenerate the knowledge indexes. Preserve the original private ledgers. No system or service changes require reversal. Keep LF endings for C++ and Python source.
