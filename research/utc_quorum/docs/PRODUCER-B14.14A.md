# B14.14A • Which observation would distinguish the histories?

[Findings](FINDINGS-B14.14A.md) · [Calculations](FORENSICS-B14.14A.md) · [Original export gate](../../../docs/evidence/raw-timestamp-export-gate.md)

## A4 • Source audit

A report for the two-counter question and a timestamp for a separate packet answer different questions. Identify the counter, its generation and the physical event in both cases. The published code implements generated controls only. No supported new export has been demonstrated for the archived FastConnect 7800 build.

| Candidate | Best evidence | Decision and missing link |
|---|---|---|
| Solicited station report | The archived [request/report review](../../../docs/tsf/action4-completion-and-report-contract.md) and [clock inventory](CLOCKS-B14.8A.md) establish observed T/S words. [The pinned public WMI definition](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/fw-api/fw/wmi_unified.h#L29780-L29833) includes timer selection, validity and report-class details. | Best starting point for an identified counter-pair record. No second independent S read, hardware ordering guarantee or unique trigger binding in the retained text. Public layout versions differ. Do not decode a validity field as a report class without verified versioning. |
| Fuller firmware diagnostic | The [archived catalog](../../../docs/tsf/firmware-trace-return-candidates.md) defines 25950 with QTimer, TQM, MAC and TSF labels. [B14.8A](FINDINGS-B14.8A.md) did not identify a delivered expanded record in its search. | A catalog definition cannot show which timer was used or the age of the supplied words. Two named timers do not constitute a before/after read of one timer. |
| Management-frame RX | The [archived producer assessment](../../../docs/adapters/qualcomm-management-timing-producer.md) connects a decoder and short-lived callback path. A [public management header](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/fw-api/fw/wmi_unified.h#L6263-L6296) describes a descriptor low word and later high word. Its [companion schema](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/fw-api/fw/wmi_unified.h#L6174-L6192) distinguishes MPDU end and a global timestamp. | Strong candidate for a specific past receive event if an approved complete record and clock mapping exist. Require wrap-safe reconstruction, actual frame and retry identity, reference point, field validity and owned original data. A counter-valid bit alone cannot attest every timestamp. HWMLO timing is not automatically S. |
| RX descriptor or TX completion | The [archived RX investigation](../../../docs/memory-ring/timing-boundary-investigation-2026-10-03.md) identifies separated timestamp words in a diagnostic layout. The [TX review](../../../docs/tsf/private-tsf-fast-paths.md) shows configured start/end ambiguity and downstream residue reduction. | A physical-layer transmission can include multiple frames. Require packet association, first/last scope, direction and retry, exact reference plane and original full words. A reduced uplink delay is unsuitable. |
| Windows native Wi-Fi RX context | Microsoft documents [an optional TSF indication for raw packets](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/windot11/ns-windot11-dot11_extsta_recv_context) in a deprecated interface. Ordinary ExtSTA operation requires zero receive flags there. | This is not evidence that the current Windows Wi-Fi driver exports an RX timestamp to this application. Even a genuine RX TSF needs a link to the relevant bank and event. No mode change is proposed. |
| Windows packet metadata | [NDIS timestamp storage](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/nbltimestamp/ns-nbltimestamp-net_buffer_list_timestamp) can represent a hardware or software timestamp. [Hardware and software eligibility](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/attaching-timestamps-to-packets) differ. [Winsock](https://learn.microsoft.com/en-us/windows/win32/winsock/winsock-timestamping) describes UDP timestamping. | Require negotiated support and actual source, scale, packet association and delivery. A QPC software timestamp cannot substitute for an independently identified radio event. |
| Hardware/QPC cross timestamp | [Microsoft's structure](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/ns-iphlpapi-interface_hardware_crosstimestamp) describes a NIC counter between QPC-related system readings. The [historical target attempt](../../../docs/windows-timestamps/ndis-refined-experiment.md) returned 23 with no usable readings. | A valid cross would constrain host placement only for the counter actually read. Mapping to S or T, transfer drift, reference-plane bias and generation still require evidence. The [original failure location](../../../docs/windows-timestamps/ndis-rejection-origin-analysis.md) is unresolved. |
| Beacon cache and observer | [WLAN BSS metadata](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_bss_entry) separates a frame timestamp and host receipt. Our archived cache marks bracket a query. | Useful context only. A peer advertisement, a local latch, a driver log and its reader receipt have distinct meanings. |

These primary sources describe interfaces and related implementations. The target-specific statements above come from the earlier exact-build records. No original frame producer or active timestamp capability was queried here.

## The minimum discrimination record

Ask first whether the platform can return an immutable, versioned record with an independently guaranteed acquisition order **S1, T, S2**. Both S reads must use the same counter, era and scale. The T value must actually be sampled between them, with an independently bounded acquisition and conversion aperture. Preserve original lengths and words, validity, report class, source, link, MAC, bank and clock generation, trigger ownership, monotone sequence, loss markers, producer commit, software receipt and validation. The consumer must bind the expected identity independently. An echoed token checks association. A stored sample returned with a fresh echo would still fail the freshness condition.

For d=S2−S1 with nonnegative ordered words, the possible duration in host ps is

```text
[max(0,d−1) × 1,000,037, (d+1) × 1,000,039].
```

A difference of zero can result from two genuine reads in one bin. A reversed count, unsupported wrap, absent identity or impossible host interval prevents use. A spread of three counts has a 4.000156 µs upper limit. At four counts it is 5.000195 µs. This is the S interval under the conversion premise. Do not silently spend the same budget on a different uncertainty.

A proven <5 µs aperture would exclude the 69–98 µs read separations constructed for a *new matching anomaly*, provided the original selected S value is the bounded reading and all other assumptions apply. A wide aperture would only permit the explanation. An independently timed T edge, raw-versus-derived words and effective mapping changes are still needed to distinguish word corruption, remapping and actual motion. A pair of S reads alone cannot establish atomic design or a QPC phase.

## A5 • Generated test and future decision

The [short protocol](../clock_observer/short_protocol.py) operates on synthetic versions of such records. Identifier integers, proof flags and the simulated trigger echo are deliberately generated. They cannot authenticate hardware. It binds the synthetic period on both the S and host axes, checks inter-record feasibility and independently checks every record's expiry. The retained sessions have no such records.

Let u and v be the first and second S words at one anchor. At the next anchor they are w and z. Require v<w. With c₋=0.9998×1.000037 and c₊=1.0002×1.000039, TSF progression is conservatively enclosed by [c₋(w−v−1)−25, c₊(z−u+1)+25] in µs. Include the width of the retained T bin. For equal spans d the one-sided full width at first-word separation n is 51+(c₊+c₋)(d+1)+(c₊−c₋)n µs. Require strictly less than 200. Neither signed skew nor quantization is free.

| S span, counts | Last sufficient spacing, counts | Last nominal spacing if one position is missing |
|---:|---:|---:|
| 0 | 365,657 | 182,828 |
| 1 | 360,682 | 180,341 |
| 2 | 355,707 | 177,853 |
| 3 | 350,732 | 175,366 |

The third column is budget arithmetic only. An actual missed anchor removes each dependent five-position test. A nominal period cannot guarantee actual distances. At d=0 count strictly interior S words. A gap of 731,315 counts is just fully covered from the two sides. A gap one count larger leaves a central word outside the proximity rule. A data-dependent intersection can still help.

### What would count in an independently authorized experiment

1. Obtain the supported record contract, applicable build, timer and event identity first. Demonstrate source stability, aperture and ownership with independent evidence. Preserve the original 2 Hz controller limit and both acquisition holds. The much faster generated sequences are not an instruction to run them.
2. Freeze a schedule, independent reference uncertainty and expected build, link, generation and slot roster. Preserve every missing and unexpected observation. Real implementation must bind actual schedule, permitted jitter and worst delivery independently. A queued or cached value, unobserved loss, wrong era or unsupported timer invalidates the affected evidence.
3. At center i keep its T out of the prediction. Intersect the forward interval from i−1 with the backward one from i+1. Test the full observed bin before quarantine, including when either outer point is missing. A disjoint bin falsifies the combined model. Touching or partial overlap is undecided. A contained bin shows compatibility under the assumptions only.
4. Check each anchor against its respective independent outer neighbor i−2 or i+2 and check the anchor pair. The center T cannot select its own anchors. Count a failed check without deciding which record is culpable. Require the two individual side budgets and validated times through the final outer observation. No earlier decision may use that evidence. Expire the oldest required sample at three seconds. No real-world availability claim follows from the trial design.
5. In the generated screen require at least 3,000 supported centers, at least 95% of all scheduled slots including edges, at most 0.2% outer-check quarantines, no raw disjoint bins, no invalid inputs other than explicit missing slots and p99 through validation within two declared periods plus 50 ms. Missing slots and every dependent refusal remain in the denominator. Measure p99 on the retained decisions separately from coverage. The scoring harness is a fixed generated fixture with a known schedule. Do not use it as a live admission policy.
6. A faster test can change the path. A matched ordinary-cadence arm with independent state and event evidence would still be needed to transfer any result. Keep short-gap relative agreement, continuous host placement, station-to-AP alignment and traceable UTC as separate verdicts.

The cheapest decisive observation is an *existing*, supported, ordered and freshness-bound bracket around one comparable anomaly, or a genuinely identified same-clock frame at a relevant short separation. No such record is established in this study. If neither is available, retain the evidence hold.
