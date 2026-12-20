# B14.16B • A configured Winsock UDP socket and a zero result

19 December 2026 · [Common plan](EXPERIMENT-B14.16.md) · [Separately approved control](CONTROL-B14.16B.md) · [Native implementation](WINSOCK-NATIVE-B14.16B.md) · [Station study](FINDINGS-B14.16A.md)

**The socket accepted the timestamp configuration and one tagged UDP submission.** The second transmit lookup reported success and eight bytes. The application observed zero in its initially zeroed buffer. No usable transmit timestamp was recovered. Readiness timed out, so no receive call took place. The control stopped after this first ID. It was not repeated.

## B1 • Which configuration was present?

The active route selected the reviewed Qualcomm FastConnect 7800 Wi-Fi interface. It was the single matching up physical interface. Driver version 1.0.4374.1300 and its file hash matched [the earlier inventory](CLOCKS-B14.8A.md). The native ARM64 control checked source, route, network, interface identity and peer, with the same route seen again at termination. The separate supervisor verified the driver, source and existing route on either side of the run. Snapshots cannot prove every instant of continuity.

The [file-only audit](../verification/udp_evidence.py) rechecked the ARM64 image, matched two copies of the firmware message catalog and pinned the driver package INF, package catalog and six Windows SDK 10.0.26100.0 headers. Neither `*PtpHardwareTimestamp` nor `*SoftwareTimestamp` appeared in the reviewed INF's directive, string or comment buckets. The lexical parser reports one unrelated unmatched quotation on line 920 and refuses any ambiguity involving the target tokens or a section name. This check does not expand included INF files or determine runtime settings. See [Microsoft's keyword definitions](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/standardized-inf-keywords-for-ndis-packet-timestamping).

The [existing public query helper](../../windows_timestamps/ndis_query_probe.c) ran without trace markers. Each result below was observed once for this control.

| Public query | Return | Interpreted output | Call duration |
|---|---:|---|---:|
| Supported timestamp capabilities | 23 | None | 88.0 µs |
| Active timestamp capabilities | 23 | None | 96.0 µs |
| Hardware cross timestamp | 23 | None | 791.3 µs |

The [October investigation](../../../docs/windows-timestamps/ndis-refined-experiment.md) previously found matching invalid-OID completion evidence without locating the originating component. No NDIS trace was started here. Error 23 alone cannot identify a CRC fault, the rejecting layer, a clock source or absence of hardware support.

## B2 and B3 • What the software tests establish

The [native adapter](../verification/udp_winsock.cpp) and [session](../verification/udp_timestamp.hpp) use the Windows SDK types and lengths. RX uses the Winsock receive extension and walks ancillary data with a bounded parser. TX associates a distinct 32-bit ID with each datagram and polls that ID. Submit and poll times are separate. The nonblocking state machine checks ownership and refuses reuse after an error, deadline or previous result. Unavailable results consume a bounded reservation. An unavailable lookup alone cannot diagnose an overflow.

All 72 injected records matched the Python vectors in the ARM64 build. An AMD64 build under ARM64 emulation also matched the same decisions. The fixture had no direct Winsock imports. These checks include malformed and duplicate controls, TTL and attempt limits, stale outputs, backward time, reordered results, ID exhaustion, source ambiguity and valid controls. The native packet program is a separate binary. Neither CI nor either replay command sends packets.

## B4 • One live control

The user authorized a bounded Wi-Fi exchange and allowed the choice of peer. The selected destination was the public [TCPBin UDP byte-echo service](https://tcpbin.org/). It can see the public sending address. The 12-byte payload carried only a fresh random session value and the ID. No original trace, timing reading or device identifier was sent. The supervisor reserved a fresh private record and imposed a 15-second process timeout. Eight distinct IDs were the maximum, with no retries and no alternate destination. A further ID required a correct echo. The real control returned **exit 1**, indicating an incomplete exchange.

| Event | Time relative to send call entry | Observation |
|---|---:|---|
| SIO_TIMESTAMPING | −87.7 to −84.2 µs | RX and TX configuration accepted, buffer requested for eight TX results |
| WSASendMsg | 0 to 102.1 µs | 12 bytes accepted with ID 1, 24 bytes of ancillary storage |
| First SIO_GET_TX_TIMESTAMP | 107.1 to 112.2 µs | WSAEWOULDBLOCK (10035) |
| Second lookup, same ID | 7.0588 to 7.0759 ms | Success, eight reported bytes, observed UINT64 value 0 |
| Readiness wait | 7.1035 to 758.1513 ms | Timeout, no receive call |
| Final route and cleanup | After timeout | Route still matched, socket and Winsock cleanup succeeded |

The 750 ms slot began four 100 ns ticks before send entry. The wait returned **8.1517 ms after the absolute deadline**. A deadline bounds what may be accepted. It cannot force an OS wait to return on time. No application-level retry, socket fallback or second exchange was attempted. Seven IDs remained unattempted.

[Microsoft describes the lookup](https://learn.microsoft.com/en-us/windows/win32/winsock/winsock-timestamping) as nonblocking and illustrates a nonzero timestamp. [NDIS attachment guidance](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/attaching-timestamps-to-packets) describes zero as a missing hardware value for certain enabled settings. These observations alone cannot locate where the zero arose. The buffer started at zero. We cannot distinguish unchanged storage, an explicitly written unavailable value, or a genuine counter zero. An error on a different lookup could not retrospectively prove a write on this one. In particular 7.0759 ms measures lookup return, never packet transmission.

## B5 • What reaches the estimator?

| Evidence question | Decision |
|---|---|
| Did the stack accept the configuration and tagged submission? | Yes for this socket and ID. |
| Was a nonzero TX timestamp recovered? | No. |
| Did a datagram arrive with a matching echo and RX ancillary record? | No confirmed echo. WSARecvMsg was never called. RX metadata delivery remains untested. |
| Can the result be labeled software QPC, NIC hardware time or a Qualcomm clock? | No. Source, rate, conversion, RF reference point and retry semantics are unknown. |
| Does the timeout prove loss at the radio, path or server? | No. No observation locates the missing response. |

[Generated frame controls](../clock_observer/packet_reference.py) distinguish conditional software QPC lag from an identified hardware mapping that is independent and valid across the relevant interval. Unknown, zero, expired, reversed and unassociated evidence is refused. In synthetic queued-versus-relabeled cases, a 2 ms change in consumer timing moves a relabeled return by 20,000 QPC ticks and the already queued mark by zero. This illustrates a falsification control. A small observed slope would not prove clock identity.

A future discriminating test would require separate authorization, an independently logged echo peer and a known-capable control interface. Preserve the initial output bytes, returned length, final bytes, original ID and host brackets. An untouched sentinel is ambiguous if a returned value can equal it. Never admit the sentinel as time. Where supported, compare separately verified modes. Microsoft distinguishes [general UDP and PTP-only capabilities](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_timestamp_capabilities) and does not support simultaneous hardware and software timestamp modes. Retain application observations as separate marks. No packet result here changes the NTP or TSF estimator.

## Reproduce without packets

Use the [compiled fixture instructions](WINSOCK-NATIVE-B14.16B.md#reproduce-the-generated-results). To verify the already completed live attempt, use the pinned private B4 folder (precheck, build manifest, invocation reservation, event log and terminal record), reviewed driver file, separate catalog copy and original SDK Include version directory. In `research/utc_quorum` run from an ordinary Windows account with a new output filename.

```powershell
python -B -W error -m unittest tests.test_udp_evidence tests.test_udp_offline tests.test_packet_reference -q
python -B -W error -m verification.udp_evidence --driver $driver --catalog-copy $catalog --sdk $sdk --private-control $privateFolder --output "$out/saved-udp.json"
```

The private reader is specific to this single transcript. Exit 3 means that the evidence was verified and remains unqualified. It preserves the underlying control's exit 1. Exit 2 indicates refusal or processing failure. The output uses relative tick offsets and omits the peer, local address, interface identifiers and nonce. No live command is part of reproduction. Preserve the original evidence, remove only newly generated files to roll back, and keep both radio acquisition holds in place. No system settings require restoration.
