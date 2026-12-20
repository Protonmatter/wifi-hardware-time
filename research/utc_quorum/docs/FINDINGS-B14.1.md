# B14.1 • Hardware feasibility and the next experiment

[Implementation plan](EXPERIMENT-B14.1.md) · [Equipment, primary sources and bench checklist](HARDWARE-B14.1.md) · [Earlier timing study](FINDINGS-B13.3.md)

**18 December 2026. Keep procurement on hold.** The first low-cost check is whether the previously enumerated Realtek USB 2.5GbE device is available. A GNSS-equipped Safran SecureSync 2400 is the first lab source to investigate. The closest match to the existing PPS reader is a NIC that latches the pulse on the same free-running timer that Windows samples. The Surface has a relevant native driver package. That makes the question testable. Access to the required pulse and counter records is still unproven.

## What the Surface actually exposed

Read-only enumeration identified a Surface Pro 11th Edition with a Snapdragon X Elite, Windows 11 ARM64 build 26300, a USB4 host router, 10 MHz QPC, one active Wi-Fi interface, zero current physical Ethernet adapters and zero matching local receiver hints. Windows Time was running. The reference inventory returned 3. A receiver elsewhere in a lab could be invisible to that inventory. No adapter capability query, timestamp request, driver installation or hardware capture was made.

Two runs of the final scoped package scan produced identical bytes. All three selected SYS images had the ARM64 PE machine field and valid Windows catalog signature status. In each case one published INF matched the staged bytes. Version numbers below use the INF spelling.

| Model pattern | Staged driver | Model field and matched PnP state | Directly referenced PTP hardware timestamp setting |
|---|---|---|---|
| Realtek RTL8156 family, revision 3111 | rtucx22arm64 11.19.0602.2025 | Hardware ID, one remembered binding, absent | No matching setting seen |
| ASIX AX88179A, revision 0200 | AxUsbEth 3.22.3.0 | Hardware ID, no matching binding | Removal directives only |
| Mellanox ConnectX-6 Dx family | mlx5 2.53.23539.0 | Compatible ID, no matching binding | Disabled default |

The remembered Realtek device might be a dock. Its retail identity and availability are unknown. The ASIX declaration cannot establish the binding for a retail StarTech product. The Mellanox match occupies the compatible-ID field after an empty hardware-ID field. A user interface string or a PTP keyword in a deletion section is insufficient. The [procedure and Microsoft INF references](HARDWARE-B14.1.md#reproduce-b141-without-an-instrument) explain the deliberately narrow parser.

## Which experiment is worth attempting

- **D2, wired connectivity.** Check the Realtek device first if available. The [StarTech US1GC30B2](https://media.startech.com/cms/pdfs/us1gc30b2_datasheet.pdf#page=3) is the documented ARM fallback. Check routing independently from timing. A dedicated wired network must remain active alongside the Wi-Fi test path.
- **D3, independent source.** Verify the [SecureSync 2400 stratum setting](https://safran-navigation-timing.com/online-manuals/2400/Content/_Global/Topics/NTP/NTP_Stratum1.htm), [PPS input](https://safran-navigation-timing.com/online-manuals/2400/Content/NC_and_SS/2400/INSTALL/Edit_InputRef.htm), output, reference selection, second labels and uncertainty statement on the proposed unit. The [SyncServer S650 GNSS](https://www.microchip.com/en-us/products/clock-and-timing/systems/gnss-timing-instruments/syncserver-s650) is an alternate pending the same checks. Neither model is qualified here.
- **D8, time transfer.** Prioritize a demonstration of the [NVIDIA MCX623106PN-CDAT](https://docs.nvidia.com/networking/display/nvidia-connectx-6-dx-ethernet-adapter-cards-user-manual.pdf#page=56) input path before considering a PCIe enclosure. Require an ARM64-supported host connection and readable PPS events on the Windows hardware counter. The dedicated-instrument fallback has its own bus, driver and fresh-read requirements. No route has sufficient physical evidence.

## What the arithmetic establishes

Three **synthetic examples** use identical placeholder radii of 20 µs source, 15 µs transfer and 5 µs calibration with zero residual bias. These illustrate the limits of the methods. They are not performance estimates for the devices above. The source allowance includes absolute residual bias and must stay within 50 µs. The complete reference must stay within 100 µs.

| Example | Full separation | Charged half-width | Additional tick and growth | Total radius |
|---|---:|---:|---:|---:|
| A · two separate wired transactions | 200.001 µs | 100.001 µs | Included in fixed and span assumptions | 140.001 µs, over |
| B · two hardware reads between pulses | 30 µs | 15 µs | 0.007 µs | 55.007 µs, within |
| C · two fresh device reads | 20 µs | 10 µs | Included in fixed and span assumptions | 50 µs, within |

In B the assumed 1 ns ticks occur 0.5 s and 0.500030 s after a labeled pulse. The next pulse is one second later. With a 10 ppb hardware rate allowance, the extra charge is `ceil(1 + 500030001 × 10 / 10^9) = 7 ns`. Rounding occurs after charging the late reading and one full tick. B and C fitting the arithmetic tells us which measurements to ask for. Each example would still be too wide to resolve a 2 ppm discrepancy at 5 s even with perfect midpoint agreement.

## The trade between resolution and available starts

At the hypothetical 2 ppm rate, growth consumes 2 µs per second. With two endpoint radii and a signed midpoint discrepancy, the entire movement interval must fit inside that growth allowance. Independently the starting guard plus growth must fit the 400 µs application allocation. Both are necessary. In each row below, the equal endpoint limit assumes zero midpoint discrepancy and includes the 100 µs route cap. A negative margin means that even perfect centering is insufficient at the route cap.

| Horizon | Growth | Equal endpoint limit | Margin at two ±100 µs endpoints | Maximum starting guard | Prior starts with budget |
|---|---:|---:|---:|---:|---:|
| 5 s | 10 µs | 5 µs | −190 µs | 390 µs | 324 / 324 |
| 30 s | 60 µs | 30 µs | −140 µs | 340 µs | 252 / 324 |
| 60 s | 120 µs | 60 µs | −80 µs | 280 µs | 180 / 324 |
| 100 s | 200 µs | 100 µs | 0 µs | 200 µs | 108 / 324 |
| 110 s | 220 µs | 100 µs | 20 µs | 180 µs | 72 / 324 |
| 120 s | 240 µs | 100 µs | 40 µs | 160 µs | 36 / 324 |

The saved B13.3 local schedule contained 780 Windows events over three separate 65 s periods. The **generated** application inputs yielded 324 releases and 456 stale reads. The starting guards ranged from 139.044 to 379.188 µs. Each period contributed 108 releases and 12 starts within the 120 s budget, one per successful publication. Counts use every released start, including those near a period end. They measure only initial headroom. No follow-up endpoint, surviving fit, physical comparison or independent trial is implied. There are zero observed 120 s pairs.

**Design consequence.** Include 110 s and 120 s diagnostics in a future long run if the reference is near its 100 µs ceiling. The former doubled the number of budget-compatible starting points in this replay at the cost of halving the allowed midpoint discrepancy. Record the actual elapsed duration and segment continuity. Do not cherry-pick the best horizon after scoring. For the original 5 s question, design for **less than 5 µs total uncertainty per equal endpoint** to leave any discrepancy margin. Even perfect hardware transfer cannot rescue a 20 µs source in that test.

## Reproduced review findings and verification

| Priority and location | Reproduction and consequence | Correction and test |
|---|---|---|
| P2 · `hardware_inventory.declaration` | A deletion, key-only operation or indirect value could be read as a disabled default | Accept the supported zero flag, check its named definition and refuse unsupported substitutions, competing actions and continuations. Mutation tests and the actual three packages agree. |
| P2 · `hardware._bracket` | An extra tuple member or integer-keyed dictionary could pass as a two-ended event | Require exactly two ordered integer endpoints in a tuple. Reject empty, truncated, extended and mapping inputs. |
| P2 · `hardware.latched` | A simulated pulse alone could leave a distant reading eligible at zero growth | Require both reads to precede the modeled following pulse and check its spacing. Test the next-edge boundary and a doubled period. |

Astra 6.3 High reviewed the design and the implementation. The corrected calculation was checked against independent integer arithmetic for 12,000 enclosures, 12,000 tick maps and 12,000 paired margins with no mismatch. The ARM64 timing suite passed 802 tests, including 17 B14.1 cases, and 58 frozen tests passed. The earlier local and synthetic reference reports replayed byte-for-byte. A modified guard failed the digest check. Recomputing the digests still failed application reconstruction. Both acquisition holds remained unchanged.

No new physical observations of UTC, Wi-Fi delay, station time, independent PPS capture or driver capability were made. Preserve the 100 ppm nominal envelope, absolute fitted-rate charge, expiry, application cap and current Windows clock owner. A new rate estimate, controller or procurement decision requires separate evidence.
