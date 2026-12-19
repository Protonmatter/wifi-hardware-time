# B14.18 • Build, replay and evidence handling

19 December 2026 · [Frozen protocol](EXPERIMENT-B14.18.md) · [Station results](FINDINGS-B14.18A.md) · [Independent events and UDP](FINDINGS-B14.18B.md)

## Reproduce the generated cases

Use an existing Python 3.11+ environment with the repository dependencies. Run from `research/utc_quorum` as an ordinary user. Use a Windows ARM64 developer environment for native reproduction with the installed C++17 MSVC, Windows SDK and dumpbin. A C++17 compiler can also run the portable station kernel tests on Linux. The two injected Windows clients use MSVC only. The real client is never started by these commands. Choose a private existing output directory with fresh names.

~~~powershell
python -B -W error -m unittest tests.test_validation18 tests.test_native18 tests.test_lag18 tests.test_event_evidence18 tests.test_loopback18 tests.test_receive18 tests.test_receive_study18 -q
python -B -W error -m verification.study18 --simulate --output "$out/generated.json"
python -B -W error -m verification.loopback18 --simulate --output "$out/echo.json"
python -B -W error -m verification.receive_study18 --simulate --output "$out/prefill.json"
~~~

[application18.py](../verification/application18.py) compiles a temporary [clock kernel](../verification/anchor18.cpp) with warnings as errors. Input is LF or CRLF canonical decimal ASCII, one space between fields. The header holds count, start, exclusive end, mode and jump. Mode 0/1/2/3 means host, simultaneous, either endpoint and ±10 µs skew. Jump is 25 except that simultaneous also accepts 0. Each row has Q L H TSF SoC delay. A quartet of zeros after Q revokes. Delay −1 on every row requests measurement, otherwise supply nonnegative queue-inclusive ticks. Output R carries one-based ID, elapsed ns (0 for supplied delay), readiness and piece count. Each P gives start, exclusive stop, scaled endpoints at start, active count, ordered active IDs and six strict crossing counts (100, 250, 500 µs, each midpoint then guarded). A rejected stream produces no partial result.

## Private historical reproduction

[study18.py](../verification/study18.py) accepts the original B14.17A historical report as `$baseline`, SHA-256 `cf6bfd6ffc16f5caddbc36cd066546dd289796682706e71b2a59531639fa010c`. Supply exactly five original station directories in `$station`. It checks the prior digest, individual file rosters, metadata, native receipt check and original group join. To reproduce the published measurements use the private ledger and its separately recorded digest.

~~~powershell
python -B -W error -m verification.study18 --baseline $baseline --station @station --replay-costs $costs --digest $costDigest --output "$out/history.json"
~~~

Historical validation requires the **same release image** and exact inputs. The verified build used HostARM64/ARM64 MSVC 14.44.35207. A different compiler or SDK can produce a different image. Do not reuse a measurement on a changed build. To make an explicitly new offline benchmark, replace `--replay-costs $costs --digest $costDigest` with `--record-costs $newPrivateFile`. It performs three independent passes after fixed-schedule parity. The private timing file retains input and image hashes plus all elapsed values. A separate fresh output holds summaries. Hash the new ledger independently. Expect timings to vary.

The per-ID maximum is computed before rounding and queue accounting. For the retrospective added-delay check, take each returned P's last count, sum within each R and verify contiguous prefixes. Subtract d ticks from each prefix with a floor at zero and compare 200 times the sum against 199 times the full duration. Confirm that d and d+1 precede all stops, then add each constant to the same ready marks and rerun the deterministic native and Python checks. The recording's withheld intervals remain in the denominator.

## Read the original UDP sessions without triggering traffic

Use the matching module, original private ledger and separately saved SHA-256. Never use a digest calculated from an untrusted replacement as proof of its origin.

~~~powershell
python -B -W error -m verification.loopback18 --replay $original --digest $digest --output "$out/initial.json"
python -B -W error -m verification.receive_study18 --replay $supplement --digest $supplementDigest --output "$out/controlled.json"
~~~

[loopback18.py](../verification/loopback18.py) restricts launch paths to fresh local locations, verifies the reviewed ARM64 image and compares exact peer header bytes against the supervisor's independent 10 MHz QPC frequency before starting the client. [receive18.py](../verification/receive18.py) makes deterministic insertion-point changes only in temporary build copies of pinned B14.17 sources. It adds [RX storage diagnostics](../verification/receive18.hpp) and an alternating pause. The fixture's imports exclude Winsock. [receive_study18.py](../verification/receive_study18.py) verifies the assignment, individual call records, separate peer records and actual header values. An observation is complete only after audit and process exit.

## Activation boundary and rollback

The four authorized sessions are finished. Neither replay nor CI needs packet transmission. A new decision to collect evidence is a separate action. The optional `--approved-loopback` mode takes a new absolute private local folder, a separate `--output` file and, for the supplement, `--delay even` or `--delay odd`. It can bind only a connected IPv4 loopback pair, uses eight 32-byte requests and at most eight exact echoes and has no LAN destination option. A reservation is exclusive per folder. Keep its parent access-controlled. The peer, client and supervisor have separate deadlines. The 15 s supervisor collection budget excludes launch and cleanup. A failed launch or timeout may yield incomplete output. Preserve partial records and never infer success from socket setup. No retries are automated.

Exit 0 denotes generated agreement, 1 disagreement, 2 refusal or incomplete evidence, 3 completed research without qualification. Remove only newly generated reports if no longer needed. To reverse implementation changes, revert the additive revision and preserve the original evidence. The processes close their sockets without services, persistent settings or firewall modifications. Packet operations cannot be undone.
