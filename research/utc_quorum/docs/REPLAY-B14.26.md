# B14.26 offline reproduction

[Plan](EXPERIMENT-B14.26.md) · [Design](DESIGN-B14.26.md) · [Evidence model](../clock_observer/dependency26.py) · [Native worker](../verification/scan26.cpp)

Run from `research/utc_quorum` with Python 3.11 or later and a C++17 compiler. The Windows elapsed study used a standard-user MSVC ARM64 developer environment. Use an existing local fixed-drive directory for `$out` and new names for every output. Preserve any incomplete ledger as an attempted run.

## Generated controls

~~~powershell
python -B -W error -m unittest tests.test_dependency26 tests.test_scan26 -q
python -B -W error -m verification.dependency26 --simulate --output "$out/dependency-controls.json"
python -B -W error -m verification.scan26 --simulate --output "$out/scan-controls.json"
~~~

The evidence controls vary breaks, direct retractions, unknown scope, history retention and grant use. The scan controls include cutoff ties, reset, delayed contradiction, a generated wait after H, queue pressure and sink ties. They use no station input or paced elapsed run.

## Archived geometry and elapsed comparison

Set `$b17` to the exact earlier baseline report and `$b18` to the exact earlier application report. Set `$fiveDirectories` to the five original station session directories in their recorded order. The readers check hashes and reconstruct sessions from their original bytes. The two full-hour geometry results contain derived counts only.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.dependency26 --archive @inputs --output "$out/dependency-hours.json"
python -B -W error -m verification.scan26 @inputs --measure "$out/scan-ledger" --output "$out/scan-elapsed.json"
~~~

The elapsed program runs 36 sequential trials at one timescale. Four last about 60 seconds each and the other 32 about six seconds each, before setup and audit time. The request roster and source identity are reserved before the first native timed program. The worker performs no adapter operation or network request. Do not replace a poor program within the reservation.

For a deterministic second pass, keep the ledger and independently retained SHA-256 of `manifest.json`. Use unused result names. `--replay` reads each original transcript and refuses a changed roster, source, request, native image or trace.

~~~powershell
python -B -W error -m verification.scan26 @inputs --replay "$out/scan-ledger" --digest $scanDigest --output "$out/scan-replay.json"
~~~

The first and second result files should be byte-identical. The manifest and reservation are write-once. Keep their hashes outside the result folder as a separate check.

## Stall readback

The prior B14.25 hybrid report and ledger are separate inputs. Supply their original manifest SHA-256 and the B14.26 digest. The reader re-audits every old and new event and emits only relative queue timing in its private result.

~~~powershell
python -B -W error -m verification.recovery26 @inputs --old-report $oldReport --old-ledger $oldLedger --old-digest $oldDigest --new-report "$out/scan-elapsed.json" --new-ledger "$out/scan-ledger" --new-digest $scanDigest --output "$out/recovery.json"
~~~

Inspect the eight new and six old stall cases separately. A signed `push_minus_pop42` above zero means position 42 was taken before the position-53 push. At an exact timestamp tie, the operation sequence decides. `first_acceptance_after_overflow` and `first_timely_valid_delivery` answer different questions. The virtual 550, 600 and 650 ms service variations hold the producer schedule fixed.

## Checks, exit codes and rollback

~~~powershell
python -B -W error -m unittest discover -s tests -t . -q
python -m ruff check clock_observer verification utc_quorum probe.py analyze.py compare.py
python -m mypy --explicit-package-bases --exclude verification/oracle/ clock_observer verification utc_quorum probe.py analyze.py compare.py
git diff --check
~~~

Exit 0 means generated controls agreed. Exit 1 means the arithmetic or audit found a disagreement. Exit 2 means invalid input, a missing build tool or an evidence mismatch. Exit 3 means an archived or elapsed study completed without physical qualification. A replayable result does not establish accuracy against UTC or prove that every relevant withdrawal was delivered.

To roll back repository integration, revert the B14.26 commit and regenerate the knowledge indexes. Keep private ledgers for audit. There is no adapter, clock, service, power or scheduling setting to reverse.
