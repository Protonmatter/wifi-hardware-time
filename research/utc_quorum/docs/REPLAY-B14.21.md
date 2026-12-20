# B14.21 • Offline reproduction and rollback

[Protocol](EXPERIMENT-B14.21.md) · [Native findings](FINDINGS-B14.21A.md) · [Station findings](FINDINGS-B14.21B.md) · [Delay sweep](DELAYS-B14.21B.md) · [Radius search](TARGET-B14.21B.md)

Use `research/utc_quorum`, Python 3.11 or later, fresh filenames under an existing private output directory and a C++17 compiler. Full reproduction used Windows ARM64, Python 3.14.3 and MSVC 14.44 in a developer shell, no elevation. The temporary programs require no adapter access, packets, active trace session or clock changes. Keep both acquisition holds.

## Generated controls

~~~powershell
python -B -W error -m unittest tests.test_native21 tests.test_lease21 tests.test_labels21 tests.test_translation21 tests.test_delays21 tests.test_target21 -q
python -B -W error -m verification.study21 --simulate --output "$out/lease-control.json"
python -B -W error -m verification.labels21 --simulate --output "$out/label-control.json"
python -B -W error -m verification.translation21 --simulate --output "$out/translation-control.json"
python -B -W error -m verification.delays21 --simulate --output "$out/delay-control.json"
python -B -W error -m verification.target21 --simulate --output "$out/target-control.json"
~~~

The first study builds both native policies and runs expiry and interleaving checks. Label controls cover availability and uncertain capture intervals. Translation constructs indistinguishable clocks. The last two studies check timing choices over integer delay ranges and invert the passing criterion. Native tests require a compiler. Check any skips before claiming coverage.

## Authorized private archives

Use the existing B14.17 historical and B14.18 timing reports and the five original sampler directories. Supply the actual B14.21 recording directory and trusted manifest digest separately. The code rechecks source and input identities, earlier native joins and protocol digests. Do not recompute a trust anchor from an unreviewed file.

~~~powershell
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.study21 @inputs --replay $ledger --digest $digest --output "$out/leases.json"
python -B -W error -m verification.labels21 @inputs --output "$out/labels.json"
python -B -W error -m verification.translation21 @inputs --output "$out/translation.json"
python -B -W error -m verification.delays21 @inputs --output "$out/delays.json"
python -B -W error -m verification.target21 @inputs --output "$out/targets.json"
~~~

For the specific additional ±500 µs sensitivity calculation use `verification.study20.streams` with those same three inputs. Evaluate `clock_observer.labels21.score` on the two hours with `lags=(5000000,)`, `limits=(500,)` and `Design(delay=d, confirm=c)` for d in {0,250000}, c in {False,True}. The selection preserves all original brackets and words. Compare the exact integer counts in `methods` with the full field `ticks` before rounding.

The measurement driver also supports a new independent CPU block with `--measure $newLedger` in place of `--replay $ledger --digest $digest`. This is a bounded active workload with three readers and a producer. It writes one reservation, 48 original text transcripts and a manifest upon completion. The 16 accelerated hours plus 32 generated cases require about six minutes of native runtime before verification. A run may use several CPU cores. No scheduling, priority, power or device setting is changed. Keep every failed or partial reservation separate. Do not run a new block to reproduce existing timings.

## Integrity and interpretation

- The native board measures time since the common origin in ns. Header fields are count, start, end, speed, reader count, period, board, lease in ticks, phase in ns, fault ID, stage and delay in ns. Stages 1 and 2 stall before and after invalidation. Stages 3 and 4 return at those points. Zero disables injection. P, A and F retain the [B14.20 field meanings](REPLAY-B14.20.md). X contains ID, stage, wake, before, after and resume or return. Unreached marks are zero. A `lease` refusal carries no payload.
- A lease is bound to the original Q. `post_lease` counts successes at or after the after-mark cutoff under test. In the unleased generated comparator that field uses a hypothetical 500 ms deadline. `lease_cost_at_same_marks` only counts otherwise credited calls. `source_break` includes a latent revocation, `after_visible_break` requires a later released generation in a different epoch, and `unseen` counts actions at or beyond an uncommunicated revocation. The maximum unseen age is in replay ticks. The outer bound in ns is limited by the software transition, session horizon and configured lease. It can be shortened by the mathematical guard.
- The original recording did not enumerate the inherited `stream20.py` parser. Replay checks its bytes against B14.20 and accepts the old source-list shape only for the pinned manifest and reservation. An explicit flag identifies this retrospective check. Original and replay fingerprints are retained separately. Future measurements include the inherited parser from the start. All stored native bytes and requests must match. See [the findings](FINDINGS-B14.21A.md).
- Exit 0 is generated agreement, 1 an audit disagreement, 2 an invalid invocation, evidence or execution failure and 3 a completed unqualified archive or measurement result. Preserve original data and independent hashes outside Git. Rollback is limited to reverting the research change and restoring affected notes. No machine configuration needs restoration.
