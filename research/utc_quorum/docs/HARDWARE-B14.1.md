# B14.1 • Selecting an independent timing reference for the Surface

[Implementation plan](EXPERIMENT-B14.1.md) · [Measured and modeled findings](FINDINGS-B14.1.md) · [B13.3 intake](REFERENCE-B13.3.md) · [R12](SPEC.md#p12-an-independent-reference-l3)

## Decision on 18 December 2026

**Keep purchases on hold.** First check whether the remembered Realtek adapter or dock is available. For a lab loan, ask for a GNSS-equipped SecureSync 2400 with evidence of its PPS input configuration. This pair is a candidate for independent Ethernet connectivity and route A. The preferred B13.3 instrument path is B. Before reserving a PCIe card, obtain an ARM64 demonstration of **PPS input records and Windows hardware cross timestamps on the very same free-running timer**. No candidate clears all the gates today.

| Path | What reaches the Surface | First equipment to check | Main unresolved issue |
|---|---|---|---|
| A · wired server | Two separate server-stamped exchanges surrounding a QPC event | Remembered RTL8156 family, then StarTech US1GC30B2 if needed | Can the full transmit-to-next-receive span fit the budget? Needs its own intake. |
| B · latched pulse | Time-labeled PPS to a NIC input plus two counter reads enclosing the event | NVIDIA ConnectX-6 Dx **MCX623106PN-CDAT** in a supported lab setup | Host connection, readable PPS records and common timer on ARM64. Closest fit to B13.3. |
| C · dedicated instrument | Two fresh hardware time reads bracketing the event, verified against a pulse input | Microchip bc637PCIe for investigation, u-blox EVK-F9T-20 for timing marks | Causal association with this host, independent wired path and a different decoder. |

The research clock remains a client of independent evidence. Run the Wi-Fi test on the same Surface at the same time. Keep the wired reference and all its aliases outside the voters, fit and tuning. A second PC can log or audit an instrument. It cannot replace the Surface's local QPC observation. Never subtract a wired transit time measured on another computer.

## Source shared by the three paths

1. **First loan request.** Specify [Safran SecureSync 2400](https://safran-navigation-timing.com/product/securesync-time-and-frequency-reference-system/) with GNSS receiver, suitable antenna and feed, Ethernet and a known configuration. The vendor documents [stratum 1 operation](https://safran-navigation-timing.com/online-manuals/2400/Content/_Global/Topics/NTP/NTP_Stratum1.htm), [configurable connectors](https://safran-navigation-timing.com/online-manuals/2400/Content/NC_and_SS/2400/INSTALL/Conf_15pin_BNC.htm) and [1PPS input on Multi-I/O](https://safran-navigation-timing.com/online-manuals/2400/Content/NC_and_SS/2400/INSTALL/Edit_InputRef.htm). Ask for the installed pinout, breakout and active function. Where a dedicated connector is needed, [1204-01 and 1204-03](https://safran-navigation-timing.com/online-manuals/2400/Content/NC_and_SS/SS/Topics/OCs/OC_Id.htm) are different electrical options. Verify exactly how the GNSS reference, time of day and PPS input are related, which reference is selected and how the separately available output is aligned. Merely owning an option leaves that open.
2. **Alternate loan.** [Microchip SyncServer S650 GNSS](https://www.microchip.com/en-us/products/clock-and-timing/systems/gnss-timing-instruments/syncserver-s650) is another LAN candidate. Require the particular receiver, timing I/O module, firmware, input mode and simultaneous pulse output. Check the [S600/S650 guide](https://ww1.microchip.com/downloads/aemDocuments/documents/FTD/ProductDocuments/UserGuides/SyncServer-S600-S650-User-Guide-3865D.pdf) against the actual unit. A generic family name, an output connector or a data sheet RMS figure leaves the source bound open.
3. **Acceptance.** Obtain calibration records traceable to UTC, actual input source and lock history, UTC second labels, GNSS-to-UTC correction, leap status, antenna and cable delays, distribution delays, polarity, termination, environmental range, holdover and remaining bias. Check the pulse and the emitted server timestamps separately. Justify the worst-case source radius **including absolute bias ≤50 µs**. Any missing item remains unknown. Do not connect signals based solely on a matching connector. Verify voltage, impedance and edge requirements at both ends and calibrate any translator. Do not loop the server's own pulse back as an independent source.

## Host and hardware checks

The [Surface Pro 11th Edition](https://support.microsoft.com/en-us/surface/models/surface-pro-11th-edition-features) has USB-C ports. On this Snapdragon host a USB4 router was present. Windows documents [firmware control over PCIe tunneling](https://learn.microsoft.com/en-us/windows-hardware/design/component-guidelines/usb4-acpi-requirements). Obtain support for the exact enclosure, lane negotiation, power, cooling, card and hot-plug path. Never weaken platform security to make a card enumerate. Windows application [emulation does not cover kernel drivers](https://learn.microsoft.com/en-us/windows/arm/apps-on-arm-x86-emulation). Check the native driver and the user-mode API independently.

### A · Bound the event by causality on a dedicated wired LAN

Use the existing RTL8156-family device first if available. The fallback [StarTech US1GC30B2 data sheet, p. 3](https://media.startech.com/cms/pdfs/us1gc30b2_datasheet.pdf#page=3) lists USB-C, ASIX AX88179A and Windows 11 ARM. The [ASIX driver page](https://www.asix.com.tw/en/product/USBEthernet/High-Speed_USB_Ethernet/AX88179A) describes the chip family. The product binding and access to a pulse timer are both unverified here.

```text
GNSS → independent stratum-1 server ⇄ isolated wired LAN ⇄ USB Ethernet ⇄ Surface
Wi-Fi voters and path under test ──────────────────────────────────────→ Surface

server TX (i) → client receive complete < [event lo, event hi]
                                           < client send begins → server RX (j)
```

Require two distinct, authenticated or independently verified transactions in the same continuous epoch and bounds for the server's actual timestamp plane. The first packet must have been received before the whole local event. The second must have been launched afterwards. **One ordinary NTP exchange has the wrong ordering.** A server label applied early or late needs a charge or disqualifies the method. Preserve packet identity, interface, routing and causal order. Include client and network delays through the full server interval. Use the larger applicable endpoint error for each fixed term. Charge any unmodeled timestamp placement and quantization. No assumption of path symmetry or calibrated QPC rate is needed for this enclosure. A link without hardware timestamp support could still test basic routing. That alone supplies no valid time interval.

With fixed charges `F`, a necessary width limit is `server_rx_j − server_tx_i ≤ 2 × (target_radius − F)`. For F = 40 µs, the 100 µs route cap leaves 120 µs for **both** one-way paths and the intervening work. A negative right side rejects the design. This is an engineering screen, with no sustained packet rate or pacing assumption. Do not bypass existing network restrictions. A future A decoder must verify all those records before any physical scoring.

### B · Latch a UTC pulse on the cross timestamp timer

```text
GNSS server → labeled PPS OUT → verified electrical path → NIC PPS IN → latched ticks
wired LAN   ⇄ compatible port / optics / switch         ⇄ same NIC on this Surface
QPC         [first hardware read] < [target event] < [second hardware read]
NIC timer   pulse n ≤ first tick < second tick < pulse n+1
```

- The [NVIDIA ordering table](https://docs.nvidia.com/networking/display/nvidia-connectx-6-dx-ethernet-adapter-cards-user-manual.pdf#page=6) and [card specifications](https://docs.nvidia.com/networking/display/nvidia-connectx-6-dx-ethernet-adapter-cards-user-manual.pdf#page=56) identify MCX623106PN-CDAT with PPS input/output, dual QSFP56 and PCIe 4.0 x16. The [PPS description](https://docs.nvidia.com/networking/display/nvidia-connectx-6-dx-ethernet-adapter-cards-user-manual.pdf#page=18) describes sampling the PTP hardware clock (PHC) at an external edge. Require the exact ordering code, firmware and edge connector. An output-only model is unsuitable. Check media, speed and lab switch support between the server and this card. Ordinary RJ45 connectivity cannot be inferred from a QSFP56 socket.
- The [Windows installation guide](https://docs.nvidia.com/networking/display/ConnectX6DxEN/windows-driver-installation.pdf#page=4) gives a separate vendor driver path. The staged ARM64 package on this host is a family-level lead. Neither establishes the combination of firmware, ARM64 driver and accessible pulse event data required here. The [Intel E810-XXVDA4T guide, sections 4.3–4.4](https://cdrdv2-public.intel.com/646265/646265_E810-XXVDA4T%20User%20Guide_Rev1.2.pdf#page=16) describes input routing and timer ownership. Verify pin direction and the Windows implementation separately before considering that alternative.
- For a separately authorized demonstration on the selected **wired** interface, record [supported](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getinterfacesupportedtimestampcapabilities) and [active](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getinterfaceactivetimestampcapabilities) capabilities. Verify [cross timestamp support and frequency](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_timestamp_capabilities). Archive the result of [CaptureInterfaceHardwareCrossTimestamp](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-captureinterfacehardwarecrosstimestamp) and the complete [QPC/hardware/QPC triple](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_crosstimestamp) on each side. Retain the outer caller brackets, returned status and actual interface binding. These APIs do not supply evidence of a PPS edge by themselves.
- Require an identified external timestamp API, a documented time domain, tick width, wrap handling, reset counters, mode, polarity, queue overrun and missing-edge detection. Demonstrate simultaneous operation and a common counter using native logs, vendor documentation and an independent timed stimulus. Check phase steps, steering and frequency changes. Nominal frequency or two similar slopes cannot establish counter identity.
- Use the B13.3 PPS protocol for future physical data. Separate training and blind scoring, calibrate on at least three consecutive valid pulses, enforce next-second continuity and compare two full hardware reads between consecutive held-out edges. Budget the farther distance to the rounded center, one full tick and rate growth through the late sample plus that tick. In B14.1 a locked pulse pair is an assumption in a simulation. B13.3 checks sequence consistency, supplied NDIS cross records, declared source and alias separation and receipt integrity. Physical isolation and instrument provenance need separate evidence.

### C · Check a dedicated timing instrument

The [Microchip bc637PCIe](https://www.microchip.com/en-us/products/clock-and-timing/systems/gnss-timing-accessories/time-frequency-bus-cards) offers external events and a PPS input. Demonstrate a supported host bus, driver and true synchronous hardware time read. Require a device sample taken during each call with complete, non-overlapping caller brackets surrounding the target. Prove the read is fresh. Calibrate placement and bias against an independently timed input. Budget half the device-time separation rounded up, plus fixed charges. ARM64 support and the causal read API are open.

The [u-blox EVK-F9T-20, p. 8](https://content.u-blox.com/sites/default/files/documents/EVK-F9T_UserGuide_UBX-21040453.pdf#page=8) exposes EXTINT on pin 7 as an input and separate time pulse outputs. Its [ZED-F9T time-mark description](https://content.u-blox.com/sites/default/files/documents/ZED-F9T_IntegrationManual_UBX-21040375.pdf#page=49) retains only the last rising and falling edge per measurement epoch in UBX-TIM-TM2. It can investigate pulse association on a bench. A USB message arrival cannot locate a Surface event in receiver time, and additional edges can disappear. The C example requires synchronous time reads. USB message arrival does not meet that assumption. A future C decoder must verify read placement and the separate simultaneous wired R12 path.

## Questions to settle before arranging equipment

| Ask for the following evidence | Stop if |
|---|---|
| Exact receiver option, antenna/feed, selected GNSS and PPS input, second labeling, output delay, wired timestamp plane and calibration record | Lock, labeling or source error is unknown |
| Complete Surface model, OS build, bus or enclosure support, card code, firmware, cabling, signed ARM64 driver and application SDK | Only another host or another driver architecture is demonstrated |
| Native external-edge records and two enclosing cross records while PPS capture is active with common unslewed timer identity for B | Only PTP support, a pulse output, system clock or software arrival is shown |
| Per-event asymmetric bounds, losses, wraps, resets, latency tails and electrical delay budget | Only RMS, average latency, timer resolution or a few typical readings are supplied |
| Demonstration of independent Ethernet while the Wi-Fi path is active and unaffected | Routing, reference aliases or clock ownership are uncertain |

After a successful paper review, the next decision is whether to authorize a **loaned bench demonstration**. Require a baseline and an independently sealed held-out run long enough for 120 s windows with released starts, under idle and load. Plan explicit signal-loss, discontinuity and stale-data controls on a safe lab fixture. Do not concatenate separate 65 s periods. Preserve every scheduled slot, source change and missing interval. Withhold the affected segment on a time step, ambiguous second, stale sample, unknown charge or counter change. Any change to the hardware intake contract requires its own review.

## Reproduce B14.1 without an instrument

From `research/utc_quorum`, use Python 3.11+ as a standard user and fresh destinations in an existing private directory. Substitute your own private paths for the examples below. The first two commands are portable. The third needs the sealed historical B13.3 directory. The last two enumerate local Windows state only.

```powershell
python -B -W error -m unittest tests.test_hardware_math tests.test_hardware_inventory tests.test_hardware_study -q
python -B -m verification.hardware_study --output results/b141-design.json
python -B -m verification.hardware_study --local runs/b133-local --output results/b141-history.json
python -B -m verification.reference_inventory --output results/b141-host.json
python -B -m verification.hardware_inventory --output results/b141-packages.json
```

- `hardware_study` writes `wht/hardware-study-v1` with the plan hash, equipment, unresolved conditions, examples, independent margins and optional released-start counts. Historical inputs are replayed before reading guards and bound to the same receipt. Exit 0 means the requested calculation completed, 1 a numerical disagreement, 2 invalid input or output, 3 insufficient historical support.
- `reference_inventory` counts current adapters and receiver hints. Exit 3 is expected without an active wired candidate. `hardware_inventory` writes `wht/hardware-packages-v1`. It uses inbox Windows PowerShell in a child with a 30 s timeout. Exit 0 means all three static layouts were inspected, 3 means absent, ambiguous or unverified packages, 2 a scan or destination failure. A failed scan may leave no report. Neither command tests a physical signal.
- The scanner is deliberately limited to three exact model patterns and supported literal INF layouts. It checks a matching published copy, [model field position](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-models-section), install and service links, directly referenced [AddReg](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-addreg-directive) and [DelReg](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/inf-delreg-directive) rows, PE machine and Windows signature status of the SYS image. Counts refer only to matching published INF and model bindings. No SetupAPI ranking, device selection, proof of INF authenticity, installed feature state or timing capability is inferred. Some newer packages will be unverified by design.
- All reports are single-use. Keep partial outputs private, inspect errors and choose a new name. There is no driver, service or system state to roll back. The acquisition holds and live clock policy stay in force.
