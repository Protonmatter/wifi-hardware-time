# B14.27 offline reproduction

[Plan](EXPERIMENT-B14.27.md) · [Design](DESIGN-B14.27.md) · [Finality result](FINDINGS-B14.27A.md) · [Cost and queue result](FINDINGS-B14.27B.md)

Run from `research/utc_quorum` with Python 3.11 or later. Use new output names under an existing local fixed-drive directory. The private archived station readback requires a C++17 toolchain to reconstruct the earlier five sessions. The original B14.25 and B14.26 ledgers and independently retained SHA-256 manifest digests must be available. The generated controls use no station input.

## Generated controls

~~~powershell
python -B -W error -m unittest tests.test_finality27 tests.test_frontier27 -q
python -B -W error -m verification.finality27 --simulate --output "$out/finality27-controls.json"
python -B -W error -m verification.frontier27 --simulate --output "$out/frontier27-controls.json"
~~~

The finality tests cover current and stale assertions, source mismatch, missing dependencies, effective-time boundaries, a later contradictory notice, retention loss and a generated two-world omission. The frontier tests cover P26 column order, exact integer projection, one-tick deadline ties, queue ties, malformed source data and a changed ledger. The native focused test needs a C++17 compiler. The ledger mutation fixture needs a local Windows drive and is skipped on Linux. These commands create only new local result files.

## Archived finality summary

Set `$a26Report` to the original B14.26A archived result and `$a26Digest` to its independently saved SHA-256. The reader checks the report schema and source identities. It reuses the already audited hour-grid counts. It creates no real finality assertion.

~~~powershell
python -B -W error -m verification.finality27 --archive $a26Report --digest $a26Digest --output "$out/finality27-archive.json"
~~~

## Sealed P26 cost and queue readback

Set `$b17`, `$b18` and `$fiveDirectories` to the same two earlier reports and five original station session directories used in B14.26. Set the B14.25 and B14.26 report and ledger variables to their original private files. Keep each report digest and manifest digest separately retained. The B14.26 recovery report is another required independent input.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
$seals = @(
  '--b26-report', $b26Report, '--b26-report-digest', $b26ReportDigest,
  '--b26-ledger', $b26Ledger, '--b26-manifest-digest', $b26ManifestDigest,
  '--b25-report', $b25Report, '--b25-report-digest', $b25ReportDigest,
  '--b25-ledger', $b25Ledger, '--b25-manifest-digest', $b25ManifestDigest,
  '--recovery-report', $recoveryReport, '--recovery-digest', $recoveryDigest
)
python -B -W error -m verification.frontier27 --replay @inputs @seals --output "$out/frontier27-a.json"
python -B -W error -m verification.frontier27 --replay @inputs @seals --output "$out/frontier27-b.json"
~~~

The two frontier results should be byte-identical. The reader verifies the roster, requests, source binding, native image identity, input hashes and every transcript before calculating cost. It rehashes the private files again after the readback. It also re-audits all old and new stall programs against their original reports. No raw QPC mark or private transcript enters Git.

The output lists distributions in 100 ns ticks, the same-history cost grid, two exact first-loss and direct-gain thresholds, and the 14 observed queue margins. The full pass-through case adds all of the declared cost to a saved completion. The one-item saved-queue-wait case first absorbs that cost in the recorded wait before the sink took the event. Separate queue cases shift declared push or pop marks. These calculations do not run another elapsed trial or modify Windows scheduling.

## Failure, exit and rollback

~~~powershell
python -B -W error -m unittest discover -s tests -t . -q
python -m ruff check clock_observer verification utc_quorum probe.py analyze.py compare.py
python -m mypy --explicit-package-bases --exclude verification/oracle/ clock_observer verification utc_quorum probe.py analyze.py compare.py
git diff --check
~~~

Exit 0 means generated controls agreed. Exit 1 means arithmetic or audit disagreement. Exit 2 means invalid input, missing source or changed evidence. Exit 3 means an archived or sealed readback completed without physical qualification. A digest does not establish source authenticity. Keep every incomplete attempt and both original ledgers for audit.

Revert the B14.27 commit and regenerate the knowledge indexes to undo repository integration. The local output files can be retained or archived. No device, clock, adapter, service, power or priority setting requires reversal.
