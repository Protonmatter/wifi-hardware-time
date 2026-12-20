# B14.13A • Reference and experimental design

[Findings](FINDINGS-B14.13A.md) · [Math and commands](CORRECTIONS-B14.13A.md) · [Previous physical gates](VERIFICATION-B14.8A.md)

**Design only. Keep both acquisition holds.** No candidate below is a measured reference for the five recordings. Identity of a radio event, placement in host time, agreement between stations and synchronization to UTC are separate decisions. No procurement or deployment decision follows.

## A3 • Which part of a common view is identifiable?

Let the observed difference at one identified shared event, transported to a common comparison epoch, be

```text
z(u,v) = θ + f + u·b + v·p + error
```

θ is the desired receiver clock difference. The fixed component f includes any uncalibrated delay that stays attached to a host. A channel-specific delay b follows a demonstrably reversible channel assignment u. The path term p follows a verified geometric or electrical reversal v. Signs must actually change as specified. The radius for each row includes clock movement to the comparison epoch, calibration uncertainty, nonreciprocity, repeatability and readout. Do not assume simultaneous runs in two positions.

A position swap alone leaves θ+f+b in the average. For a concrete ambiguity set the two host phases to ±55 µs and the corresponding positive delays to 150 µs minus the phase. Flip both phase signs and recompute the delays. All four measured differences agree yet the desired offsets differ by 220 µs. Adding more events cannot resolve a constant hidden delay.

The [generated reference checks](../clock_observer/phase_reference.py) require matched event tokens within a row, distinct observations, the expected generation, all four sign combinations and an explicit reversal premise. Average each pair of opposite configurations. Intersect both intervals before rounding. A contradiction voids the model. Without an independent bound on f, even perfect four-way reversal cannot produce a clock bound. With a calibrated ±4 µs fixed component and ±2 µs per row, the synthetic example identifies 33±6 µs. A bound on relative phase still leaves an arbitrary common UTC epoch.

This is a conditional extension of the [common-view calibration principle described by NIST](https://tf.nist.gov/time/commonviewgps.htm). That source discusses GPS. The synthetic equations do not demonstrate availability of a Wi-Fi frame timestamp, switchable receive chain or stable delay. A common frame must have an independently defensible identity, including source, transmission instance, generation and evidence against retries or stale copies. Similar time or identical equipment alone cannot establish this.

## A4 • What could supply an independent event?

| Candidate | What it could support | Unresolved condition on this target |
|---|---|---|
| Identified frame and original receive timestamp | A single past device event for the delayed translator | Need original owned words, counter scale, event direction, latch reference plane, sequence, loss, same source and generation as the anchors, plus a bound between the actual event and its S word. |
| Hardware counter sampled within QPC marks | A host-phase tie for the specific counter being read | Need both QPC marks and a proven relationship from that hardware counter to S or TSF, including reset, generation and error. One tie does not determine later drift. |
| Beacon/probe and host timestamps or diagnostic receipt | Context and timing of a reported observation | Lacks the independent mapping to the two local sample instants, source ownership and calibrated cross-clock uncertainty. |
| Separately instrumented common physical edge | A direct placement or skew comparison | The reference must locate the same physical event in both domains with bounded path, instrument, trigger and mapping errors. A claim of an atomic design also requires applicable hardware semantics. |

Microsoft describes [the hardware cross timestamp](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_crosstimestamp) as a NIC reading surrounded by two system readings corresponding to QPC. [NDIS capability and configuration](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/querying-timestamping-capabilities-and-configuration) must be distinguished. [Winsock timestamps](https://learn.microsoft.com/en-us/windows/win32/winsock/winsock-timestamping) have different software and hardware clock sources. [WLAN BSS metadata](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_bss_entry) carries a received frame timestamp and a host timestamp. None of these descriptions equates the NIC clock with this diagnostic SoC field.

The earlier [target experiment](../../../docs/windows-timestamps/ndis-refined-experiment.md) recorded status 23 with null cross-timestamp values and invalid-OID diagnostics. The [follow-up](../../../docs/windows-timestamps/ndis-rejection-origin-analysis.md) left the rejecting component unresolved. No new query was made. Do not infer a CRC failure, absence on all builds or support for a common timer. Check the [original record gate](../../../docs/evidence/raw-timestamp-export-gate.md) and [exact-build event requirements](VERIFICATION-B14.8A.md) first.

## A5 • What would be decisive?

**Past event on the device clock.** First require an actual S-stamped event, a verified relationship to the anchors, common generation, counter quantization and a maximum delivery delay. A held-out true TSF reference for that event would be especially valuable. Before a future trial define the comparison points, permitted event wait, missing-event denominator, adverse states and stop rules. Keep separate evidence for fresh trigger, counter identity, and validation. The nominal single-sided limit of 365,657 counts assumes no additional event-placement cost. More uncertainty reduces it.

The most valuable falsification would put withheld observations inside that distance. Under an ideal 0.2 s spacing the one-sided radius for 200,000 counts is 66.702 µs. Test actual counts in each gap. If comparing a withheld T word, compare the *whole bin* to the predicted interval. A disjoint bin falsifies the combined assumptions. An overlap cannot prove physical timing. At the nominal conversion the gap limit corresponds to about 2.735 Hz for evenly spaced consecutive readings. With jitter, require the measured count limit, not a nominal rate. The current controller cap remains 2 Hz. **Do not increase it or initiate collection.** Look first for already supported, independently identified records at the appropriate spacing. A compact sequence of synthetic test values cannot provide these records.

**Continuous application time.** Let p be placement half-width, u a reserve for an independent comparison, both in µs. For the conservative single-sample illustration with age h seconds require

```text
p + 0.0002p + 0.5 + 25 + 200h + u < 100.
```

At ±25 µs placement and zero reserve the strict center-age boundary is 247.475 ms. With ±5 µs reference reserve it is 222.475 ms. These are first failing ticks. For missed positions m, nominal frequency f and worst actual service C through final application use, require (m+1)/f+C below that boundary, service no longer than the period for serial operation, and the separate expiration limit. Do not add unrelated marginal percentiles.

| Hypothetical cadence, ±25 µs placement | Zero reserve | ±5 µs comparison reserve |
|---|---:|---:|
| 1 or 2 Hz, no miss | No continuous budget | None |
| 5 Hz, no miss | C <47.475 ms | C <22.475 ms |
| 5 Hz, one miss | None | None |
| 10 Hz, no miss | C ≤100 ms by serial constraint | C ≤100 ms by serial constraint |
| 10 Hz, one miss | C <47.475 ms | C <22.475 ms |

**Capture-latency calibration.** A proposed alternative to recurring phase ties is to calibrate how far after submission a particular verified edge occurs. This requires an independent edge observation in the first place. Freeze a training center, spread, allowed state, hardware generation, freshness period and rollout rules before inspecting a different session. Train on measured intervals including instrument uncertainty. A 50 µs span leaves no strict margin at a ±25 µs target. A narrow training range cannot bound a new state. Require independently covered held-out data for each declared state. Quarantine missing records and revalidate after a reset or generation change. Track all such cases in the availability denominator.

For a measured residual e with independent worst-case error u and a strict target M, accept a comparison only if |e|+u < M. A result with |e|−u ≥ M falsifies it. Everything between those limits is unresolved. The instrument therefore needs u strictly below the remaining margin M−|e| to certify that comparison. For a 5 µs skew check and 3 µs observed absolute residual this requires u <2 µs. If two independent channels are each allotted the same worst-case budget with no other costs, each must be below 1 µs. Do not double count the reserve, or cancel shared uncertainty without proof.

**Relative and absolute time.** Calibrate residual receiver biases separately, require closure of the reversed pairs, and report both the relative interval and the unmeasured common phase. A UTC claim also needs a traceable independent epoch and a bound on every intervening transfer, including asymmetry, reference calibration, aging and validation. A 200 µs asymmetry bound alone exhausts the entire 100 µs allowance in a two-way estimate. No such claim is made here.

Separate held-out and exploratory cohorts. One out-of-bounds observation refutes the claimed universal model under the declared evidence conditions. Missing observations fail availability and cannot become positive accuracy evidence. Multiple correlated successes do not qualify an unobserved condition or justify an independent-trial confidence statement.
