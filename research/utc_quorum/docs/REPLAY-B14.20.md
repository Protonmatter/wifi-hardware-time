# B14.20 • Reproduction and evidence boundaries

[Plan](EXPERIMENT-B14.20.md) · [A results](FINDINGS-B14.20A.md) · [B results](FINDINGS-B14.20B.md)

Run from `research/utc_quorum` in a standard-user developer shell. Use Python 3.11 or later and C++17. The reference measurement used Python 3.14.3 and MSVC 14.44 targeting Windows ARM64. The executable is a short-lived user process. Nothing requires elevation, an adapter query, a socket, an installed service or a live clock capture. Use new private output names in an existing directory. Never point the replay output into an original ledger.

## Portable checks

~~~powershell
python -B -W error -m unittest tests.test_stream20 tests.test_native20 tests.test_ordering20 tests.test_corrections20 tests.test_design20 tests.test_delayed20 -q
python -B -W error -m verification.study20 --simulate --output "$out/controls.json"
python -B -W error -m verification.corrections20 --simulate --output "$out/correction-controls.json"
python -B -W error -m verification.design20 --simulate --output "$out/rate-controls.json"
python -B -W error -m verification.delayed20 --output "$out/delayed.json"
~~~

Generated controls have no authority to publish. The board simulation builds the two C++ storage variants together, runs interleaving controls and records the generated input digests. The unit suite includes short native smoke tests. A compiler is required for the native results. Verify skip counts.

## Private reproduction on Windows

Use only the five frozen directories, B14.17 historical report, B14.18 timing report and exact original ledger. The B14.20 study rechecks the baseline identities, reconstructs the five sessions using prior native validation and compares all 14 reserved requests. Supply the SHA-256 of the original manifest from a separate trusted record. Rebuilding the same source with a different compiler may refuse the image digest. Keep a refusal. Do not edit the stored ledger or patch a digest to fit.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
$archive = $inputs + @('--replay', $ledger, '--digest', $manifestDigest)
python -B -W error -m verification.study20 @archive --output "$out/board-replay.json"
python -B -W error -m verification.ordering20 @archive --output "$out/ordered.json"
python -B -W error -m verification.design20 @inputs --output "$out/rate-replay.json"
~~~

The [saved trace and static replay](CORRECTIONS-B14.20B.md#reproduce-without-acquisition) needs the matching private fixtures, two prior reports, three roots and earlier audit, in the documented order. The [physical calculation](PHYSICAL-B14.20B.md) and [ordering check](ORDERING-B14.20A.md) detail the additional assumptions.

To create an independent block of **local CPU timing** with the same saved input material, supply a new ledger name in an existing local directory.

~~~powershell
python -B -W error -m verification.study20 @inputs --measure $newLedger --output "$out/new-local-block.json"
~~~

The worker uses active waits, three readers, one producer, at most 45 seconds per native run and a 60 second subprocess timeout. It writes a reservation before measuring, one original text transcript per scheduled case and a manifest after the block. The caller's output is a separate aggregate report. Preserve failed and partial attempts. Timing values are host- and schedule-dependent. Byte reproducibility applies to replaying the original block.

## Interpreting the records

- P records contain ID, due, wake, bracket around invalidation, visibility stamp, release, epoch and frame status. A records contain reader, slot, due, event, return, validation, action, after-mark, final mark, status, generation, epoch, suffix, cutoff and scaled endpoints. Refusals carry zero result fields. F records close each reader with its count and stop mark. Except for cutoff and projected endpoints, marks are elapsed ns. Scaled endpoints use the original exact kernel units. Never compare station and host values as though they shared an epoch.
- For the exploratory scheduling diagnostic, group by reader and intersect each unpublished event-to-lookup-return interval with each producer before-invalidation to release interval expanded by 100 ns on both sides. Track events before first nominal Q separately. For period H=2,000,000 ns and offsets r=0,1000,…,1999000 ns, union the integer slot ranges [ceil((due−r)/H),ceil((visible−r)/H)) across the hour. Count distinct in-run slots. Use the lower middle count for the median. This is fixed-log sensitivity only.
- Exit 0 is generated success. Exit 1 means an audit disagreement in a checked mode. Exit 2 covers invalid inputs or execution errors. Exit 3 is a completed unqualified archival or local measurement report. Preserve evidence outside Git, including raw timing, absolute timestamps and vendor materials. For rollback revert only this milestone, retain the original data and remove only disposable generated outputs. No machine configuration needs restoration.
