# B14.19B • Windows timestamp support and the 2 Hz physical event

19 December 2026 · [Plan](EXPERIMENT-B14.19.md) · [Loopback design](OPTIONS-B14.19B.md) · [Physical proof](PHYSICAL-B14.19B.md) · [Commands](REPLAY-B14.19.md)

**The RX option controlled whether a timestamp record appeared. Every delivered timestamp word was zero.** A successful Winsock call, a returned record and a usable hardware time are different observations. The two public capability calls on the only active physical adapter again returned error 23 without values. Neither that error nor the loopback experiment establishes whether the Qualcomm radio can generate hardware timestamps.

## B1 • Support matrix

The standard-user [identity reader](../verification/identity19.ps1) matched the active adapter to its class key, service and installed driver before and after the two public calls. Three physical entries, one up and zero active Ethernet interfaces were reported. The active FastConnect 7800 driver version was 1.0.4374.1300 and its on-disk SHA-256 was `ca884ce1a22113194f3c467f36abc39afb0c137e5a7a8e2697420438b21e4115`. This is installation evidence, without a claim of loaded-image attestation or uninterrupted identity.

| Layer | Observed here | What remains open |
|---|---|---|
| Driver declarations | The [earlier pinned INF](FINDINGS-B14.16B.md) contained neither standardized keyword in the inspected buckets. | Included files, driver defaults, private capability paths. |
| Explicit settings | Neither `*PtpHardwareTimestamp` nor `*SoftwareTimestamp` was present on the matching class key. The advanced-property cmdlet returned Windows error 234. | Neither missing value establishes runtime disablement. |
| Supported interface capabilities | `GetInterfaceSupportedTimestampCapabilities` returned 23 in 85.0 µs, no values. | All fourteen hardware/software direction flags, hardware frequency and cross support remain unknown. |
| Active configuration | `GetInterfaceActiveTimestampCapabilities` returned 23 in 109.9 µs, no values. | No confirmed enabled mode. |
| Hardware cross timestamp | Unqueried in this experiment. The B14.16B attempt returned 23. | Clock relationship, uncertainty and lifetime. |
| Earlier Wi-Fi socket | One submitted ID, an eight-byte successful TX lookup into initially zero storage, no echo or receive call. | No conclusion about RX delivery or reproduction of the loopback behavior on air. |
| B14.18 host-only UDP | 32/32 echoes, 32 changed TX words ending at zero, 32 zero RX fields including 16 confirmed changes. | Actual source, epoch and point of capture. |
| B14.19 host-only UDP | 64/64 echoes, RX records exactly where enabled. | Neither corroboration nor successful delivery proves a physical timing source. |

The [adapter audit](../verification/capability19.py) reads only supported and active states using the existing public [query helper](../../windows_timestamps/ndis_query_probe.c). No trace markers or cross timestamp. It checks the returned GUID, index and LUID against the preflight before continuing. A small interval between index selection and public API conversion remains. It preserves the distinction between a failed request, unsupported operation and a successful all-false result. It checks that active bits are a subset of supported bits, rejects mixed active sources and tracks the eight PTP-specific flags separately from ordinary traffic. Observe a successful capability response before attempting to interpret any flags. See Microsoft's [supported](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getinterfacesupportedtimestampcapabilities) and [active](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getinterfaceactivetimestampcapabilities) APIs.

## B2 • Option selection versus usable data

Each block used four fresh connected IPv4 loopback sockets in separate supervised sessions, with a known peer process and QPC frequency of 10 MHz. Eight tagged or ordinary 32-byte records per session, byte-exact responses, no packet retries. The second block reversed the order. The active configuration is fixed in each temporary native build. For off, no SIO_TIMESTAMPING call was made. Only TX modes used SO_TIMESTAMP_ID or requested a TX timestamp.

| Session | Mode | Echoes | RX control | RX data | TX lookup |
|---:|---|---:|---|---|---|
| 1 | Off | 8 | Absent | No field | Unrequested |
| 2 | RX | 8 | 24 bytes | 8 zeros | Unrequested |
| 3 | Both | 8 | 24 bytes | 8 zeros | 8 zeros |
| 4 | TX | 8 | Absent | No field | 8 zeros |
| 5 | TX | 8 | Absent | No field | 8 zeros |
| 6 | Both | 8 | 24 bytes | 8 zeros | 8 zeros |
| 7 | RX | 8 | 24 bytes | 8 zeros | Unrequested |
| 8 | Off | 8 | Absent | No field | Unrequested |

- RX off, 32/32 returned zero ancillary length and all 96 prefilled storage bytes remained unchanged. There was no valid RX timestamp field.
- RX on, 32/32 returned one SOL_SOCKET / SO_TIMESTAMP record. All eight prefilled data bytes changed to zero and the unused tail remained intact.
- TX on, 32/32 issued IDs returned success at the first lookup. Each returned length was eight and all eight nonzero bytes changed to zero. The four unused IDs returned 10035 and retained their sentinel. TX off had no lookup.
- All 64 requests and echoes had distinct request identities. Client and peer data matched, all processes closed and the shortest measured spacing from the previous send return was 201.3872 ms. The [combined reader](../verification/matrix19.py) also checks disjoint payloads across the four prior sessions. The new sessions used no external destination.

[Microsoft's Winsock documentation](https://learn.microsoft.com/en-us/windows/win32/winsock/winsock-timestamping) describes per-direction receipt, TX retrieval by ID and the need for system support. [The configuration structure](https://learn.microsoft.com/en-us/windows/win32/api/mstcpip/ns-mstcpip-timestamping_config) defines the two direction flags. [NDIS attachment guidance](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/attaching-timestamps-to-packets) specifically directs a miniport to attach zero when a corresponding enabled hardware stamp was not generated. That documented case makes a zero placeholder plausible in a miniport path. It cannot identify the cause on host loopback, and it does not establish that all Winsock paths use the same sentinel. The experiment distinguishes delivery of a zero-valued word from no field, unchanged output and lookup unavailability. It cannot locate where that word originated.

## B3 • Positive comparison path

There is no qualified ordinary-UDP comparison NIC or second instrumented host in this inventory. A peer on this machine provides a transport control only. The [NDIS overview](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/overview-of-ndis-packet-timestamping) targets Ethernet with a PTPv2 focus. [Intel identifies E1R on I210/I211/I350 and ICEA on E810](https://www.intel.com/content/www/us/en/support/articles/000033862/ethernet-products.html) for Windows L4 PTPv2. This is a concrete **PTP-specific lab candidate**. It supplies no evidence of general unicast UDP TX and RX support on this tablet. Do not buy or qualify a device solely from a PTP claim.

For a Windows positive control, select an owned compatible host with one supported Ethernet adapter, driver and OS build recorded. Treat an independently instrumented second machine with a byte-exact, ID-logging peer as the other end. Neither endpoint was provisioned here.

1. Capture successful supported and active flags for the actual path, direction and class. Require AllReceive on ordinary RX and a matching tagged or all-transmit mode on TX. Keep hardware and software paths separate. Use the exact selected protocol for a PTP-only control and keep its result separate from general UDP.
2. Confirm nonzero advancing values in independent original records, a unique transmission attempt and matching direction, bytes, frame and retry. Include the inactive-socket contrast. Do not infer a missing RX timestamp without a successful matched receive.
3. Bind frequency, generation and the timestamp source. For hardware in this comparison, require successful cross support and a bounded mapping valid through use. Software QPC needs its own source proof. Enclose the event at both calibrated reference planes with independent uncertainty. A peer receive mark is only an upper bound on packet receipt.
4. Use a controlled lookup delay to falsify a lookup-time value, subject to mapping error. Check ties and freshness and retain failures. The generated checklist has a passing control per direction and rejects missing evidence. It never activates a device or asserts an actual positive.

## B4–B5 • What physical evidence would suffice?

[Physical event analysis](PHYSICAL-B14.19B.md) requires a one-use host challenge tied to one original station time word and one independently identified physical edge. Bind frame, direction, attempt, link, counter bank, epoch, signed path delay, calibration bias and availability. The generated intake rejects 15 bad cases. A new echo with an old stored word, an unresolved retry and repeated measurements with the same hidden bias illustrate why a fresh ID alone is inadequate.

With ±25 µs full placement uncertainty, J=25 µs and 800 ppm/s slew, the most favorable exact starting rate for this specified single-event interval is −200 ppm. At 2 Hz, even with no added delivery floor, guarded coverage is 98.990%. The unguarded midpoint misses 99.5% by 311 ticks, or 31.1 µs per period. This calculation waits for the latest possible edge. Exact nominal start gives only 73.995%. The archived roughly 1 Hz schedule and the hypothetical 2 Hz experiment are different. With nominal event rates and the same ±25 µs design, actual Q gives 34.337557% idle and 34.342123% loaded. No independent bracket was observed.

The loaded interval ending at admitted point 3,180 requires at least 459.200016 ppm/s when imposing nominal rate at every sample. Under that same hypothesis the guarded 2 Hz design would need less than 395.909965 ppm/s even at the earliest receipt. This contradiction rules out that conjunction. It does not assign a physical slew to the radio.

### Exploratory requirement at unchanged cadence

After the primary analysis we asked what would be sufficient across all measured frequency centers. At 23 ms from bracket center, a 500 ms period and no loss, the last tick needed for 99.5% has age 520.4999 ms. Both rate paths have reached their caps by then for the tested placements. For a rate interval of half-width e clipped to ±200 ppm, the largest interval occurs at center zero. In the saturated integral the two penalty squares have fixed or greater sum of arguments, minimized in sum of squares by equal arguments. Clipping can only narrow the range.

For t in seconds, half-placement P and residual phase allowance J in µs, the worst guarded radius in µs at these ages is

~~~text
P + J + 1 + 200t − (200−e)²/1600
~~~

The 1 µs includes half a count and the separate rounding guard. The width is nondecreasing for each interval, so the final required age is sufficient. [The generated study](../verification/design19.py) evaluates 160 combinations using exact fractions. With P=10 µs, J=5 µs and e=10 ppm, the worst radius is 98.0375 µs at 523 ms and first fails at 532.8125 ms. Maximum combined P+J for this rate uncertainty at 99.5% is 17,462 ns in whole ns. This is a design requirement, with **no measured qualification** of these inputs. A missed update exhausts that margin.

A post-hoc correction log cannot justify J=5 online. The unreported change between the last confirmed correction and the query must itself be bounded. A finite difference over 0.5 s can differ from the endpoint rate by 200 ppm under this slew law. Independent rate, placement and phase evidence is needed before reducing the guard. Keep the 2 Hz ceiling and both holds.
