# B14.17B • Can an independent peer validate a Winsock timestamp?

19 December 2026 · [Plan](EXPERIMENT-B14.17.md) · [Native control](ECHO-NATIVE-B14.17B.md) · [Earlier measurement](FINDINGS-B14.16B.md) · [Station results](FINDINGS-B14.17A.md)

**An echo can verify a datagram association. It does not identify the clock or the physical event.** The new two-process Windows path is implemented. The evidence here is generated. No new socket exchange, adapter test, packet capture, clock adjustment or network change occurred. The previous one-send experiment remains closed. Its zero-initialized result cannot distinguish an untouched buffer from an overwritten zero.

## B1–B3 • Testable boundaries

The [native client](../verification/echo17_client.cpp) and [Python peer](../verification/echo17_peer.py) are separate processes. Their only supported address is IPv4 loopback. Each connects to the other's fixed ephemeral port. The peer will return only the expected 32-byte request, in sequence, once. A fresh nonce passes through private pipes. Every payload contains the marker, nonce, ID and complement. Neither timestamps nor user content are sent. A digest correlates the two records. The peer retains separate receive and echo call brackets. Shared QPC permits conservative ordering on this host. Peer receipt can precede client send return.

[The auditor](../clock_observer/echo_evidence.py) requires the ordered client and peer records, exact payload digests, unique roster, raw operation results, 750 ms operation deadlines, at least 200 ms after the last send return, one unused ID control, at most three TX polls per sent ID, bounded receive attempts and terminal counts. A poll is not a re-send. Control lengths, flags, missing records, stale replies, failed cleanup, mixed injected evidence and duplicate fields are checked independently of byte values.

| Injected case | Observation | Defensible interpretation |
|---|---|---|
| Never-issued ID | 10035, unchanged prefill | No result available in this path |
| First issued ID | Success, eight zero bytes over nonzero prefill | All eight positions differ |
| Second issued ID | Nonzero word | Opaque until source and mapping are established |
| Deliberate four-byte change with reported length eight | Upper half still matches prefill | Reported length cannot establish a full write |
| Two exact generated echo receipts | Matching peer and client hashes, both carry synthetic RX control | Datagram association demonstrated in the fixture |
| Delayed lookup, generated mapped and late values | First stays before lookup, second trails peer receipt | Conditional ordering test only |

The integrated generated peer executed its receive/echo logic over an injected channel. Its two payload hashes and operation sequence matched the Python twin and the native fixture. ARM64 and emulated AMD64 builds agreed on the entire generated client ledger, SHA-256 `ec4ddb3ba7afadd1bcebb1a7c8edd66d2ba5cf6df71cd3a403e7b3aa2f244bfd`. The fixture has no direct Winsock imports. Both builds passed 33 native cases and argument checks. The separately compiled real client was inspected without executing it.

A timeout test revealed that the supervisor could retain only the header when 17 other peer records were queued. It now drains within the same supervisor deadline, records partial client output and terminal status, and still refuses incomplete evidence. Other tests reject a self-consistent digest over invalid build metadata, noninteger statuses, path collisions before launch, malformed control lengths and substitution of fixture digests. Replay compares the recorded executable and compiler to the reviewed build pairs. The outer digest must come from a trusted original. A matching digest alone cannot authenticate the acquisition.

## B4–B5 • A comparison interface and a defensible timing measurement

The [Microsoft Winsock description](https://learn.microsoft.com/en-us/windows/win32/winsock/winsock-timestamping) covers socket configuration, TX lookup and RX ancillary delivery. The [interface capability structure](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_timestamp_capabilities) separates packet classes and cross-timestamp capabilities. A successful configuration alone cannot identify the actual source of a given message.

A useful comparison needs a second, independently known-capable NIC, active support for the same direction and UDP class, matched path and frame, a stable clock epoch, source and scale, a current bounded cross-timestamp, retry association, a calibrated reference plane and an independent reference. The generated checklist has a positive control and rejects individual missing inputs. No suitable measured comparison was available. Loopback bypasses the Qualcomm Wi-Fi path and shares a host clock. Even a perfect exchange there would leave the comparison open.

To exclude a timestamp generated at lookup, the independently mapped timestamp interval must lie entirely after the send start and before both the logged peer-receipt upper mark and lookup start. Overlap is unresolved. A peer application mark is later than or equal to actual receipt. This test cannot locate the packet at the antenna. No returned word enters the station estimator, UTC vote or Windows clock.

## Runbook

Use ordinary rights, the existing dependencies, a Win64 MSVC developer environment for native tests, and fresh filenames. Run from `research/utc_quorum`. These commands are entirely injected.

~~~powershell
python -B -W error -m unittest tests.test_echo_evidence tests.test_echo17_peer tests.test_echo17_native -q
python -B -W error -m verification.echo17_peer --simulate --output "$env:TEMP\peer-generated.json"
python -B -W error -m verification.echo17_native --simulate --output "$env:TEMP\client-generated.json"
~~~

- Offline `--replay` expects a private `ledger.json` and separately retained `--digest`, plus a fresh `--output`. It never creates the client or peer. Keep raw ledgers private. Expect exit 3 only for complete evidence matching the reviewed sources. Reported association never grants timing authority.
- A **separate** one-session decision is required for `--approved-loopback`. The switch takes a new private folder. A different `--output` file is required. It builds the pinned client, checks its image, records a reservation before child activation and permits eight 32-byte requests with at most eight echoes. Setup, bind or comparison failure stops the session. The supervisor has a 15 s collection budget after process startup, followed by bounded child cleanup. Preserve any incomplete ledger and reservation. Never retry an attempted session. No LAN option exists.
- Exit 0 means generated agreement, 1 an internal disagreement, 2 refusal or incomplete evidence, 3 complete but unqualified loopback evidence. Clean up only the new derived outputs. The launch path closes sockets and processes. No persistent listener, installed driver or firewall change is required. Reverting source cannot undo transmitted packets.
- Generated peer SHA-256 `dce774fbe7c71b890d99cc3004a4533e85ddbd3603c796827a10969d086f22e7`. ARM64 native report SHA-256 `00ea55816af6a80fca0cb215f3ec34aaf58053e0365ff5d76634680a6317d6ce`.
