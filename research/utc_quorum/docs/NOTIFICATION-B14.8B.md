# B14.8B • Reproduce the notification and wake-up study

[Plan](EXPERIMENT-B14.8B.md) · [Findings](FINDINGS-B14.8B.md) · [B14.7 handoff contract](HANDOFF-B14.7.md)

## Purpose and limits

Once eight generated messages are available, how long does a consumer need to start processing them, decide and return a result? The timed path retains the original station owner. It does not acquire, decode or publish a real timestamp. It uses a synthetic source with an intentional wait outside the handoff. It cannot measure actual firmware notification, TSF placement, clock accuracy, wake from system sleep or UTC synchronization.

No admin access, trace session, firmware call, network, external package, system timer adjustment, power setting or priority change is needed. Use Python 3.11+ in `research/utc_quorum`. Native tests use an installed C++17 compiler. On Windows run in a matching MSVC developer shell. Point `WIFI_TIME_NATIVE_CC` at the correct `cl.exe` when necessary. The Surface study uses ARM64. Portable tests use `c++` and threads on Linux. Use new output names in an existing writable folder.

## Run controls first

```powershell
python -B -W error -m unittest tests.test_notification tests.test_notification_native tests.test_notification_study -q
python -B -W error -m verification.notification_study --simulate --native --output ./notification-controls.json
python -B -W error -m verification.notification_study --smoke --output ./notification-smoke.json
```

A missing compiler can skip the native unit class. An explicit native CLI request must compile successfully. Without `--native` the simulation and historical modes run only the Python reference and report an empty arm list. The Windows smoke test exercises scheduling and report structure with short waits. Its timing statistics are not research results. The two portable suites are `tests.test_notification` and `tests.test_notification_native`. The latter checks stream and condition on Linux. The Windows event paths are never simulated by a different primitive.

## Timing and repeatable analysis

```powershell
python -B -W error -m verification.notification_study --measure --output ./notification-local.json
python -B -W error -m verification.notification_study --verify ./notification-local.json --output ./notification-recheck.json
Get-FileHash -Algorithm SHA256 ./notification-local.json,./notification-recheck.json
```

The measurement includes native parity checks followed by a single local timing process. Allow roughly five minutes. Do not start a build or another benchmark on purpose during timing. The wrapper imposes a 390 s process timeout. If interrupted, retain any partial report privately and run again with a different destination. The verifier reconstructs every reported summary and checks the complete schedule, timestamps, current sources, build metadata structure and digest. A matching digest alone cannot certify the measurement's origin. Rechecking the same bytes must reproduce the canonical output. A fresh timing run will vary.

## Original archive

Set `$S1` through `$S5` to the five original private station recording directories. Historical mode also needs the trusted full repository and local Git history for its pinned validator.

```powershell
python -B -W error -m verification.notification_study --native --wht ../.. --station "$S1" "$S2" "$S3" "$S4" "$S5" --output ./notification-history.json
$code = $LASTEXITCODE
if ($code -eq 3) {
    $report = Get-Content -LiteralPath ./notification-history.json -Raw | ConvertFrom-Json
    $report.arms
    $report.historical.outcomes
}
```

| Exit | Meaning |
|---|---|
| 0 | Generated controls, measurement or verification completed. Check `kind` and the enabled arms. |
| 1 | An implementation or arithmetic check disagreed. Stop interpretation. |
| 2 | Invalid input, occupied destination, unsupported system, compiler, runtime, storage or local Git failure. |
| 3 | Historical refusal completed. No group qualifies. |

CLI modes are exclusive. `--native` applies only to `--simulate` and `--wht`. The native build is temporary and the report is created exclusively. The tool never loads an executable from a recording. Remove only a new local output if it is no longer needed. For source rollback revert this change with regenerated shared indexes and preserve concurrent work. There is no persistent service or device change to reverse.

## Code and synchronization contract

- [station_notification.cpp](../verification/station_notification.cpp) compiles the [B14.7 source](../verification/station_handoff.cpp) into a private test translation unit with its old entry symbol renamed. The owner, streamed channel and parser remain byte-pinned after line-ending normalization. Each operation has an isolated owner. The reference checks terminal state, full echoed token, source and counter, group integrity, required evidence, signed placement, generation and expiry. No simulated cancellation settles a real device operation.
- [native_notification.py](../verification/native_notification.py) builds from local source with warnings as errors, checks the input and executable digests, and delegates exact field checks to the original Python harness. The C++ verifier runs the same trace through all supported channels, compares every decision with stream and returns the reference row to Python.
- [notification_study.py](../verification/notification_study.py) binds the roster, metadata, protocol and original calculations. The archive flag is selected outside the payload. The historical gate and read remain refusal probes at the pinned B14.7 join. Their times are not observed callbacks.
- [notification.py](../clock_observer/notification.py) validates complete ordered data, reconstructs deadlines, calculates elapsed intervals and applies the prespecified decision. It accepts only integer timestamps and preserves the declared missing values.

The single sender cannot reuse a batch until the matching completion ticket is acknowledged. It copies up to 16 messages while holding the mutex. Oversize inputs are refused before any acceptance. The private transport ticket is independent of the station sequence and cannot prove hardware identity. The worker announces readiness, waits and rechecks the pending state and next ticket. The producer checks that same ticket before receiving a reply. Stop requests wake and join the worker before the event object is destroyed. No pending hardware is owned by this program.

The condition arm waits on a predicate under a mutex. The event arm uses an unnamed Windows auto-reset event with a single waiter and one pending operation. Enrollment is visible before the worker drops the mutex to enter the Windows wait. The signal might arrive first. A successful wait still needs the matching pending state. The preposted arm deliberately signals first, consumes locally with a zero-time wait, then verifies the event is empty. Windows documents the [event state rules](https://learn.microsoft.com/en-us/windows/win32/sync/event-objects), [SetEvent behavior](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-setevent) and [wait return values](https://learn.microsoft.com/en-us/windows/win32/api/synchapi/nf-synchapi-waitforsingleobject). No counting behavior is assumed.

## Reading a row

The local MSVC `steady_clock` uses the host performance counter. Its nanosecond representation does not imply nanosecond resolution. Record frequency separately and see Microsoft's [high-resolution timing guidance](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps). Use relative times only. The caller holds the mailbox lock across the signal call. Consequently the observed first handling includes any time needed to reacquire that lock. An arm can be protocol-ready without being physically parked.

| Field | Unit and meaning |
|---|---|
| `quiet, round, position, arm, trial, reversed` | Integer profile and zero-based schedule keys. Arm order is stream, condition, event, preposted. The last field selects the alternate generated branch order. |
| `eligible, dispatch` | ns from the block origin to eligibility and actual dispatch. In quiet mode choose the next strictly future 200 ms deadline from the same origin and record any skipped slots. |
| `before_signal, after_signal` | ns from dispatch to immediately before and after the signal call. Both are −1 in the original stream path. |
| `first, handled, returned` | ns from dispatch to first handling, complete decision and sender return. For the local preposted arm the last stage is inline return. |

The possible elapsed time from a signal inside its call to first handling lies between `first − after_signal` and `first − before_signal`. Report both endpoints. Neither is a pure scheduler measurement. For the stream arm additional events can still be posted after first handling. The work interval consequently covers different work across the stream and batch designs.

The producer's intentional sleep ends at the target. Lateness is actual dispatch minus target. The target-to-return interval pairs this lateness with the same row's returned duration. A missed slot count uses the instant when the producer was eligible for a new operation. An operation that wakes late is retained and any subsequent missed slot is charged on the following trial. The last return remains measured even when no further slot is scheduled. The count concerns the finite experiment only.

For each arm the measurement retains 12 blocks of 410 active and 27 quiet rows. The first ten active and first two quiet observations per block are warmups. The other 400 and 25 form the measured population. First crossings of 100 µs belong to first handling, work through decision or the remaining return. The round-level differences are event minus condition. A negative value favors event. Pooled p95 and the twelve paired block differences have separate roles in the [frozen preference rule](EXPERIMENT-B14.8B.md). No automatic runtime selection occurs.
