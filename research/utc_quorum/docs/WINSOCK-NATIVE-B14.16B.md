# B14.16B • Native UDP timestamp verification

[Common plan](EXPERIMENT-B14.16.md) · [Separate packet control](CONTROL-B14.16B.md) · [Earlier Windows investigations](../../../docs/windows-timestamps/README.md)

## Reproduce the generated results

Use a Windows ARM64 or x64 MSVC developer shell with a current Windows SDK, Python 3.11+ and the repository's existing Python requirements. The local ARM64 check used MSVC 14.44.35207 and SDK 10.0.26100.0. From `research/utc_quorum`, point the output at a new file in an existing local directory.

~~~powershell
python -m unittest discover -s tests -p test_udp_offline.py -v
python -m verification.udp_offline --simulate --output "$env:TEMP\udp-generated.json"
~~~

The [offline runner](../verification/udp_offline.py) checks the frozen plan and three native source digests. It copies verified source bytes into a temporary directory, compiles with C++17 and warnings as errors, links a [real adapter](../verification/udp_winsock.cpp) against Winsock and checks imports in both images. It runs only the [injected executable](../verification/udp_fixture.cpp). The adapter DLL is never loaded. The fixture has no direct imports from WS2_32, WSOCK32, MSWSOCK or that DLL. The runner does not compile or launch the separate packet control. It accepts no endpoint, socket, nonce or activation option. The Python reference and refusal tests work without Windows. The native test is skipped if MSVC is absent and the simulator refuses an unavailable toolchain.

- Exit 0 requires all 72 records in order, with the complete status, ownership, byte counts, flags, error, raw word, call brackets and attempt number matching the Python vectors. Exit 1 indicates a fixture assertion or disagreement. Exit 2 indicates a refused invocation, build, input or processing error. Existing output is never replaced.
- The JSON includes source, compiler and both image digests. Rebuilds with other toolchains can differ. Disable RTTI for this generated build because MSVC otherwise encodes a build-directory-dependent name for an anonymous fixture type. The two generated application lags are 1 and 3 artificial ticks. In that one constructed software-QPC example, send entry is 104, TX 105, RX 106 and receive return 109. The TX lookup itself returns at 107. No actual execution latencies follow from those numbers.
- The remaining fixture values are deliberately opaque. A raw counter larger than the application return value, even UINT64_MAX, tests preservation without clock conversion. Display full-width integers with an integer-safe reader. Do not round them through binary64.

Two local ARM64 builds reproduced the complete JSON byte for byte. A separately compiled AMD64 fixture under Windows ARM64 emulation returned the same 72 records. The executable initially remained mapped briefly after emulated execution. The runner now retries deletion of only that temporary executable for at most six waits totaling 1.575 s, with a final failure reported as an error. It never reruns the fixture on a cleanup failure.

## What runs in each build

The [shared state machine](../verification/udp_timestamp.hpp) owns its roster and controls, never a socket. The real adapter requires one dedicated, fresh, exclusively owned, connected IPv4 UDP socket and a nonzero generation. It verifies the protocol, local binding and peer, reasserts nonblocking mode and resolves WSARecvMsg via SIO_GET_EXTENSION_FUNCTION_POINTER. The owner checks the route independently and must close the socket on every outcome. No reuse of the socket or session state, concurrent caller, reconnection or outstanding prior I/O is supported. The C++ entry with_session permits a synchronous callback after configuration. The standalone control uses the same Winsock and Session classes directly.

| Operation | Interpretation |
|---|---|
| Setup | SIO_TIMESTAMPING requests both directions using TIMESTAMPING_CONFIG and an explicit buffer limit. A successful request alone does not identify source or availability. |
| Submission | WSASendMsg carries a SOL_SOCKET / SO_TIMESTAMP_ID UINT32 control. The SDK's padded space and declared length differ. The exact echo body is a little-endian UINT64 generation followed by that UINT32 ID. A generation is correlation data, never proof of the responding party's identity. |
| TX retrieval | SIO_GET_TX_TIMESTAMP takes that ID. Only an exact successful 8-byte return supplies a UINT64. WSAEWOULDBLOCK is transient until the third lookup or deadline. The deadline applies at completion. A complete late value is retained separately from a timely raw result. Errors never supply a tick or trusted byte count. |
| RX | A connected session verifies getpeername before I/O. WSAMSG.name and namelen are unused on connected sockets. The parser checks flags, payload length, ownership, replay, all headers, aligned strides, level and exact data length. A second SO_TIMESTAMP or malformed tail invalidates the entire chain. A well-formed unrelated control may coexist. A missing SO_TIMESTAMP is distinct from an empty receive. |
| Limits | At most eight allocations and three TX lookups per ID, with at most 24 receive calls per session. IDs never wrap or return to the pool. A missing, failed or partial result conservatively reserves capacity because future arrival cannot be excluded. Pressure is a local refusal. It cannot prove kernel overflow or packet loss. |

The generated fixture substitutes calls and QPC readings at the Calls interface. It exercises SDK data layout, the shared parser and state machine, including complete and partial returns, stale generations, ID exhaustion, reordered retrieval, poisoned failure outputs, pressure, replay, reversal and one-tick boundaries. It does not exercise a network provider, extension lookup, real API return behavior, driver, clock calibration or route. The standalone self-test adds pure checks of argument, route, echo and cadence predicates. No source in the injected tests is eligible for live use as a time reference.

[Microsoft's Winsock description](https://learn.microsoft.com/en-us/windows/win32/winsock/winsock-timestamping) distinguishes the software QPC counter from the hardware counter. [WSAMSG](https://learn.microsoft.com/en-us/windows/win32/api/ws2def/ns-ws2def-wsamsg) describes connected addressing and flags. [WSARecvMsg](https://learn.microsoft.com/en-us/windows/win32/api/mswsock/nc-mswsock-lpfn_wsarecvmsg) documents the extension and error paths. Per-session supported and active capability evidence, applicability to general UDP, independently established mapping and source validity are separate requirements. Neither association nor a queueing estimate identifies an RF retry, TSF edge, AP clock or UTC.

## Separate standalone control

This section describes the [authorized control](CONTROL-B14.16B.md). It does not grant permission for another session. Build only in a fresh private scratch directory. From the same developer shell and repository subdirectory, with an existing empty directory supplied in the environment variable B14_PRIVATE_BUILD, the following commands compile and exercise **only the offline self-test**.

~~~powershell
$source = (Resolve-Path -LiteralPath .\verification\udp_control.cpp).Path
Push-Location -LiteralPath $env:B14_PRIVATE_BUILD
try {
    cl.exe /nologo /std:c++17 /W4 /WX /EHsc /O2 /MD $source ws2_32.lib iphlpapi.lib bcrypt.lib /link /INCREMENTAL:NO /Brepro /OUT:udp_control.exe
    if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
    .\udp_control.exe --self-test
    if ($LASTEXITCODE -ne 0) { throw 'Control self-test failed' }
} finally {
    Pop-Location
}
~~~

An authorized external supervisor must separately pin source and binary hashes, verify the exact driver and native Wi-Fi interface, collect the supported, active and cross query results independently, confirm the purpose-provided byte echo address and port, and impose a 15-second process timeout. It must reserve a new private output and keep all operational details and raw marks private. The [standalone program](../verification/udp_control.cpp) has exactly one activation syntax, `--run-approved-echo IFINDEX LUID LOCAL_IPV4 PEER_IPV4 PORT`. The numeric inputs must be externally verified. Argument validation cannot establish endpoint ownership, user authorization, an approved service or a matched driver.

1. Check the unrestricted best interface first. Require the exact up hardware Wi-Fi interface, index, LUID and preferred local source. Compare the route, next hop, prefix, interface and network identities against the initial observation before each slot and at the end. Bind only this socket to the existing source and outbound interface and verify the connected endpoint. A mismatch stops the session. Point checks cannot exclude an intervening route change.
2. Use one random nonzero generation, eight TX slots, at most eight distinct 12-byte sends, at least 200 ms after the preceding send returned, with a strict 750 ms per-slot deadline. A backward clock between the cadence check and actual submission refuses dispatch. TX checks have at most two waits, nominally 1 and 4 ms. Readiness waiting uses WSAPoll with the remaining budget rounded down to milliseconds. Both the operation result and the deadline must pass. Clean up the socket and Winsock even on ordinary failure returns.
3. **No repeat** means no retransmission of any ID, no second session and no fallback. Advance to a different ID only after receiving the exact current echo. An echo without ancillary metadata or with a zero return still proves byte association within this protocol. No timestamp is admitted for either case. Abort on no echo, wrong ownership, an ambiguous send, malformed evidence, route failure, clock failure or a fatal API error. Do not retry a partial run or a timeout. No sender retry can recover a missing TX timestamp for an earlier ID.
4. Standard output is private newline-delimited JSON. Begin reports QPC frequency. Operation rows give op, ID, application before/after QPC, status, error, bytes, control, flags, raw word, attempt and absolute deadline (zero outside a slot). Wait flags are poll events. A TX raw word belongs to the original submission. Its retrieval bracket is separate. Zero placeholders and failed outputs carry no usable timestamp. A missing end row, failed cleanup, deadline violation, abort or unverified route precludes a complete result. End reports the three dispatch counts, final route check and exit. No nonce, peer address or interface identifier is printed.
5. Exit 0 is reserved for offline self-test success. Exit 1 indicates self-test failure or an aborted run, exit 2 indicates refusal or setup failure, and exit 3 indicates completion **without timing qualification**. A process timeout remains incomplete. Check every row before drawing conclusions. Rollback only removes the isolated local build if no longer needed. No persistent configuration, service or adapter change is part of this control.

The automated entry point never invokes that separate executable. All application marks, raw ticks and control results remain outside the station replay, publication policy and existing acquisition holds.
