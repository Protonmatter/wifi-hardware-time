# Is Windows Time the limiting component?

18 December 2026 · [B11 measurements](FINDINGS-B11.md) · [Clock architecture](LOCAL-CLOCK.md#experiment-b11)

**Keep W32Time as the host controller for now.** It can influence Windows wall-clock accuracy and the residuals of a Windows prediction. Neither a service replacement nor a successful Precision Time Protocol (PTP) installation would repair the observed station sampling gaps, create a missing independent UTC vote or remove a declared uncertainty charge in our estimator.

## Where clock ownership matters

| Output needed | Relevant operations | What changing W32Time could change |
|---|---|---|
| Windows system time for the OS or another application | Reference reception, filtering, rate control, steps, readout | The service can steer this clock. Its accuracy against an independent reference has not been isolated. |
| A local Windows timestamp projected to a QPC instant | Read a Windows wall anchor and forecast its movement | A different controller can change the anchor, movement and timing of rate changes. A faster consumer can reduce readout latency. Neither on its own validates UTC. |
| QPC event ordering and station TSF mapped to QPC | Counter ticks, station sampling and delivery | QPC is independent of the system clock and UTC. Station association and the conditional oscillator model still need evidence. |
| Independent UTC minus QPC | Remote receive/transmit stamps and local QPC send/receive ticks, delay and root allowances, rate prior, independent operators | No Windows adjustment is an input to the bound. A backward Windows wall step can still cause exchange rejection at admission. System administration can also affect load and connectivity. |

Microsoft distinguishes [counter-based elapsed time from synchronized wall time](https://learn.microsoft.com/en-us/windows/win32/sysinfo/acquiring-high-resolution-time-stamps). The [precise adjustment getter](https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getsystemtimeadjustmentprecise) exposes system adjustment state. Its return has no writer identifier or historical effective-time trace. Timing the getter measures a call made by this observer. It does not measure the execution time of the W32Time servo.

## What the machine and recordings establish

- A read-only Windows ARM64 check found W32Time running with NTP selected, one configured NIST-family peer and a 64 s poll interval. The service reported synchronized at stratum 2. The NTP client input was enabled. There was no registered `PtpClient` under the inspected W32Time providers, although a PTP provider DLL was present. A file on disk cannot establish active PTP, adapter support, NIC timestamps or synchronization to a grandmaster. No network-time request was initiated for this check.
- The retained time-service operational log had no event 262 covering the B10 trial. Older events showed a reporting threshold. Absence of a log entry does not rule out smaller adjustments. See [Microsoft's time traceability documentation](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/windows-time-for-traceability). A displayed phase of zero also cannot establish zero error against a separate time reference.
- The NIST Internet Time Service [requests a minimum polling interval of 256 s](https://www.nist.gov/pml/time-and-frequency-division/time-distribution/internet-time-service-its). The observed 64 s setting warrants a separate configuration review. It is a setting and service-reported interval, not a packet count. The research client enforces its own spacing. It cannot govern an independent Windows service. Do not use this observation to justify faster public polling.
- Microsoft's [1 ms support conditions](https://learn.microsoft.com/en-us/troubleshoot/windows-server/active-directory/support-boundary-high-accuracy-time) include less than 0.1 ms network latency between the target and source and additional topology and load requirements. Neither a public peer over Wi-Fi nor our historical measurements established those conditions. The support statement is not a physical limit on all Wi-Fi designs.
- The [one-switch study](../verification/transition_bounds.py) rechecked the same 6,348 B10 matched observations. All 11 padded misses were among 793 reported-ratio changes. There were none among 5,555 unchanged cases. All 11 became compatible when the unknown effective time of a single switch was included. Their median **added full interval width** was about 3.92 µs. Increasing the interval can cover an observation without improving the estimate. The active rate prediction had a 35.8 ns median absolute one-step residual across all observations, compared with 8.6 µs for unit rate on those same timestamps. Holding the predictor at one does not reproduce a system running without W32Time.

## The same 40 replies admit materially different Windows errors

An additional [offline identifiability check](../verification/wall_identifiability.py) asks whether the saved QPC pilot could distinguish a Windows clock inside 1 ms from one outside 1 ms. This was an exploratory test prompted by the controller question, separate from the frozen decision criteria.

Take the midpoint of the first send-side Windows bracket as q₀ and its wall reading as w₀. Use the first-to-last send-side wall movement to choose a single illustrative rate rounded to the nearest ppm. Here it was −36 ppm relative to nominal, inside the existing ±100 ppm scenario. Define three possible UTC mappings U(q) = w₀ + (q−q₀) × 0.999964 + δ. The slope was chosen using these readings. It is neither independent oscillator calibration nor a measurement of the controller's correction.

Assume perfect remote timestamps for this demonstration. For each exchange compute the implied outbound and inbound durations t₂ − U(q₁) and U(q₄) − t₃. Both must be nonnegative. The following results use the actual recorded brackets for all 80 Windows wall readings, widened by one QPC tick and one wall unit on each side. Positive UTC minus Windows means the Windows reading is behind.

| Shift δ | Feasible exchanges | Smallest implied leg | Range of UTC minus Windows across the 80 readings |
|---|---:|---:|---:|
| −2 ms | 40 / 40 | 16.605 ms | −2.177 to −1.847 ms |
| 0 ms | 40 / 40 | 14.605 ms | −0.177 to +0.153 ms |
| +2 ms | 40 / 40 | 12.605 ms | +1.823 to +2.153 ms |

Here a leg runs from the client user-space q₁ to server t₂, or from server t₃ to client user-space q₄. Stack and scheduling time are included. No symmetry or minimum one-way delay beyond causality is imposed. The rate is UTC per nominal QPC interval. Its sign does not identify an oscillator defect.

All three scenarios preserve the recorded client and server timestamps. Only the unknown delay split changes. Even the most unfavorable of these examples retains over 12 ms of positive slack on every leg. The ranges describe the 80 bracketed reads only. They do not constrain every intervening instant. This proves ambiguity under the stated path assumptions. It does not assign probabilities, claim the errors occurred, attribute steering during the historical pilot or authorize changing the host. An independent witness is needed to separate common path bias from clock error.

## PTP and competing clock controllers

Use one active writer per system clock. Identify the receiver, time scale, actuator and timestamp location separately before evaluating a product.

| Design | Clock writer and implications |
|---|---|
| Microsoft provider architecture | Microsoft's [PTP client configuration example](https://github.com/microsoft/W32Time/blob/master/Precision%20Time%20Protocol/Windows%20Configuration%20Helpers/PTPClientConfig.txt) registers PTP inside W32Time and switches off its NTP input. The service remains part of the design. This example is not proof that the current host, driver or Wi-Fi path supports the required timestamps. |
| Standalone third-party NTP | Microsoft [documents a Windows Server requirement](https://learn.microsoft.com/en-us/windows-server/networking/windows-time-service/how-the-windows-time-service-works#disabling-the-windows-time-service) to disable W32Time for a separate NTP implementation because of UDP 123 ownership. Scope this guidance to the stated platform and transport. |
| FSMLabs TimeKeeper | [Vendor guidance](https://license.fsmlabs.com/docs/toolsspecs/tips.html) addresses both competing steering and port contention. It describes stopping W32Time or leaving the service running in `NoSync` where required. Port reservation can remain an issue. Its [Windows requirements](https://license.fsmlabs.com/docs/platforms/platforms.html) list x64. |
| Timebeat | The [agent documentation](https://timebeat.app/timebeat-agent) describes a sole controller, with Windows Time disabled during installation. The [download matrix](https://timebeat.app/downloads/software) lists Windows x86-64 packages. The Linux ARM64 entries do not establish support on Windows ARM64. |
| B11 read-only application time | W32Time continues to own the host wall clock. The experimental reader publishes a local mapping and a separate independent-network analysis. It installs no time service and exposes no clock-setting operation. |

Neither vendor matrix establishes native support on this particular Windows ARM64 machine. Confirm the OS, signed drivers, adapter timestamp path, application interfaces and vendor support first. Emulation of a user process alone would not verify kernel or hardware integration.

## Decisive comparison

1. Bind Windows wall timestamps, the application estimate and a separate calibrated witness to the **same physical event**, machine boot and clock epoch. Validate timestamp locations and signed biases on calibration events and reserve separate events for scoring. Enforce [SPEC R12](SPEC.md) and the 100 µs total reference-route allocation. A reference excluded from votes and fitting still needs demonstrated independent transport.
2. Retain the current controller and compare both outputs against the witness. Report signed error, absolute p50/p95/p99 and maximum, interval coverage, availability age, abstentions, rate transitions, steps, load, recovery and holdover. An uncertainty interval spanning both predictions cannot resolve which was closer.
3. Only if the Windows route remains deficient, propose a separately authorized isolated lab crossover. Match the upstream source, network, protocol, interface, timestamp layer and workload. Alternate one controller at a time in randomized blocks with an identical convergence rule. Confirm the previous owner is inactive, including alternate providers, before enabling another writer. Do not conflate a change from Wi-Fi NTP to wired PTP with the effect of a different controller.
4. Before any such experiment capture the exact policy, service dependencies and recovery configuration. Include a tested restoration of the original controller and post-restore checks of its source, state and error. No part of the B11 study authorizes that change.

A controller replacement would be justified by a reproducible improvement in **held-out event error and coverage** after accounting for witness uncertainty. A lower query-call latency, a smaller residual against the same clock or the presence of PTP software is insufficient evidence.
