# B14.8A • Clock map, public implementations and replay

[Plan](EXPERIMENT-B14.8A.md) · [Findings](FINDINGS-B14.8A.md) · [Supplement](CAUSAL-CONTROL-B14.8A.md) · [Physical verification](VERIFICATION-B14.8A.md)

## A1 • What is present in this package?

The [studied adapter](../../../docs/adapters/qualcomm.md) has PCI ID `17cb:1107` and an ARM64 package identified as 1.0.4374.1300. The paired driver image matched SHA-256 `ca884ce1a22113194f3c467f36abc39afb0c137e5a7a8e2697420438b21e4115`. The paired and archived catalog files matched byte for byte, version 268535144, length 1,510,137 and SHA-256 `44f472870771bb5022764e62e29c1f5625d53b47b0e0a79cd86849b5a446bbaa`. These identify files on disk. No firmware build stamp from an original report was available to match to them.

[The offline reader](../verification/clock_archive.py) checks all 20 definitions below. Its private manifest records each message number, ordinal in the file, format signature, source location and hash of the row excluding its line ending. Descriptions here are interpretations. A definition establishes which values could be formatted. It gives no execution count, call graph, ordering guarantee or bound on the age of a value.

| Catalog IDs | Attributed source lines | Interpretation and unresolved dependency |
|---|---|---|
| 68, 69, 70 | `wal_concurrency_patched.c` 541, 639, 885 | Assignment, reassignment and release of TSF resources. The virtual interface alone cannot establish one immutable hardware bank. |
| 20777–20774 | `wal_phy_dev_hw.c` 7271–7306 | Four storage prerequisites, covering two MAC contexts and two TSF banks. A failure message does not establish allocation or availability. |
| 20773 | Same file, 7324 | Both QTimer ticks and a microsecond representation. Request the original full words, conversion, epoch and sampling order. |
| 20772 | 7328 | Hardware scheduler global microseconds, PMM global and a TQM value. The other domains need independent definitions. |
| 20771, 20770 | 7332, 7336 | Current TSF1 and TSF2 and their respective offsets. A report needs the selected bank, MAC and generation. |
| 20769 | 7341 | Calculated PMM global and TQM words. Their origin and relationship to the preceding fields are unknown. |
| 20768, 20767 | 7346, 7350 | Calculated offsets and TSF1/2. A calculated value may share all its errors with an input. |
| 22349, 22439 | `wal_vdev.c` 2776, 5247 | Interface-up and last-beacon contexts reference offset updates. The schedules, commit times and old/new values are missing. |
| 25041 | `wlan_dev.c` 13616 | An automatic reporting context with partial counter information. Its presence cannot classify a particular unmatched report. |
| 25948, 25949, 25950 | `wlan_vdev.c` 10214, 10206, 10191 | Interface state, action, then a distinct definition for virtual interface, TSF, QTimer, TQM, MAC and TSF selector. No unique trigger echo or shared edge follows from these labels. |

The [earlier diagnostic inspection](../../../docs/tsf/firmware-trace-return-candidates.md) describes a version gate. Catalog 25950, the Windows firmware report `0x5005` and WlanLogger event 1 are three distinct identifiers. The [Windows path](../../../docs/tsf/action4-completion-and-report-contract.md) accepts action 4 in command `0x5012`. Outgoing completion and the later received report are distinct events.

## A2 • What public code actually does

| Layer | Evidence | Consequence |
|---|---|---|
| User API | [AOSP vendor interface, lines 2095–2123](https://android.googlesource.com/platform/external/wpa_supplicant_8/+/640215c4/src/common/qca-vendor.h#2095) describes an optional SoC timer associated with TSF capture. | User requests and firmware actions have different namespaces. There is no numeric skew guarantee here. |
| Early firmware interface | [WMI, lines 16740–16770](https://android.googlesource.com/kernel/msm/+/8158d57467c4332c1b144c5dc4cc21d5ade64ce6/drivers/staging/fw-api/fw/wmi_unified.h#16740) distinguishes read-value action 3 and TSF/QTimer action 4. The early structure ends after two QTimer words. [The host handler](https://android.googlesource.com/kernel/msm.git/+/c8dcd0686d07003b3f84e4a2ff8920b07daaf278/drivers/staging/qcacld-3.0/core/wma/src/wma_features.c) copies them into SoC fields and selects the action at compile time. | The name of a copied word does not fix its unit. |
| Extended firmware interface | [Coral header, lines 21414–21433](https://android.googlesource.com/kernel/msm-modules/wlan-fw-api/+/ce07fe6eb24d36dc76a7edf116e7c0229f992210/fw/wmi_unified.h#21414) includes separate MAC validity. In a [later header, lines 29754–29833](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/fw-api/fw/wmi_unified.h#L29754-L29833) offset `0x24` can denote report class. TSF ID validity governs the MAC and TSF selectors. Global and TQM words and a TQM selection field also occur. | The same word position admits incompatible interpretations. Demand version, original extent, validity and class. |
| Host logging | [WMA handler and capture, lines 337–425](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qcacld-3.0/core/wma/src/wma_features.c#L337-L425) copies the words and logs TSF, global and SoC diagnostics. A separate helper takes the selectors. The caller retains the legacy field name. | Matching text cannot recover omitted fields, resolve the union or demonstrate that the selector helper ran in the Windows build. |
| Units and delivery | [Conversion, lines 490–510](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qcacld-3.0/core/hdd/src/wlan_hdd_tsf.c#L490-L510) treats one build's value as microseconds and converts another. [The handler](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qcacld-3.0/core/hdd/src/wlan_hdd_tsf.c#L3039-L3049) joins halves, converts and scales. [The reply](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qcacld-3.0/core/hdd/src/wlan_hdd_tsf.c#L3180-L3191) exports a SoC value. | Exposed microseconds and an internal tick source can coexist. The branch is unknown here. |
| Separate calculated path | In the [Kiwi HAL](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qca-wifi-host-cmn/hal/wifi3.0/kiwi/hal_kiwi.c#L1842-L1928), the optional host path records a separate sync time, obtains firmware time and offsets, then forms a global value and a selected TSF. The [conversion constant](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/qca-wifi-host-cmn/hal/wifi3.0/kiwi/hal_kiwi.c#L133) is 192 cycles per 10 µs. | A real implementation can construct a pair without a physical two-counter snapshot. This is a different optional path from the WMI handler. |

The ordinary non-overflow arithmetic of that last example motivates this candidate map. The current catalog alone does not specify these arrows.

```text
firmware ticks n ─→ floor(5n / 96) µs ─→ + D ─→ global G ─→ + O[MAC, bank] ─→ T
host sync time ───────────────────────────────→ separately converted companion

Windows diagnostic S          unresolved origin, units tested by increments
HWSCH, PMM, TQM, global TSF    distinct labels until an applicable mapping is shown
```

Linux [ath12k PCI matching](https://codebrowser.dev/linux/linux/drivers/net/wireless/ath/ath12k/pci.c.html#42) associates device 1107 with WCN7850. A [22 October 2026 engineering report](https://lore-kernel.gnuweeb.org/ath12k/20261022060744.1385839-1-johannes.schneider%40leica-geosystems.com/) describes two WCN7850 hw2.0 cards on a different platform with firmware WLAN.HMT.1.1.c7-00108. It reports a 19.2 MHz timer, PMM offset mapping for packet times and an Ethernet PTP comparison. The author still asks about clock stability and timing points. This is a useful independent design lead. It cannot transfer packet accuracy, support status or a firmware latch contract to this host.

## A3 • What the file audit counts

[OpenTraceW](https://learn.microsoft.com/en-us/windows/win32/api/evntrace/nf-evntrace-opentracew) can operate on a file or a running session. [This worker](../verification/clock_trace_audit.cpp) supplies a filename only, requests raw timestamps and counts each callback before filtering. It has no session controller. The [log header](https://learn.microsoft.com/en-us/windows/win32/api/evntrace/ns-evntrace-trace_logfile_header) supplies loss and clock fields. A clean return establishes successful processing of the delivered stream only.

- Use all three pre-reviewed local folder trees. Bind roles, SHA-256, lengths and TSF companion hashes to the frozen rosters. Recheck the rosters afterward. Compare repeated content in blocks and reject an alias to the same file. Keep the private per-file manifest with sidecar disposition, digest, provider, ID, version, lengths, extensions, match counts, loss and both return statuses.
- Scan all delivered UserData, including bytes following NUL, for the 32 literal labels defined in the worker, in case-insensitive ASCII and either alignment of UTF-16LE. A match counts at most once per label per event. A match is a lead only. There is no arbitrary binary firmware decoder.
- Restrict numeric decoding to the WlanLogger GUID, ID 1, version 0 and four selected prefixes. Check full numeric grammar, signed widths, exactly one terminating NUL, no tail and no extensions. Use the same low/high order as [the earlier decoder](../../tsf/decode_tsf_etl.c). Compare ordered rows including ticks, reconstructed words, file header and summary. Treat a malformed candidate as unresolved. Count every event outside this strict decode as unsupported for these four families.
- The worker limits one trace to 2 GiB, 60 million records, 4,096 descriptor buckets, 50,000 candidates and 8 MiB of selected UserData. The private pipe is bounded and the per-file timeout is 240 seconds. No raw bytes, paths or individual timestamps enter the public results. These are trusted, immutable research files. The checks are not a sandbox for adversarial inputs.

## A4 and A5 • Interpretation

[Clock arithmetic](../clock_observer/clock_closure.py) uses integer picoseconds, exact fractions or integer attoseconds. Use the [study implementation](../verification/clock_closure_study.py) and [frozen equations](EXPERIMENT-B14.8A.md) together.

1. If S counts visible units, compare each interval of possible elapsed host time with the difference of S under the two stated unit scales. The ±200 ppm allowance is on duration per unit. A witness per edge does not fit a global frequency.
2. For a known, unwrapped origin, convert with `floor((5n+p)/96)`. Each known pair constrains p to `[96S−5n, 96S+95−5n]` intersected with 0–95. Without n there are many inverse solutions for either phase. Truncation gives 20 candidates exactly at residue zero modulo five and 19 elsewhere. An offset or a changed phase moves that pattern.
3. For a positive slope, each observed half-bin box supplies an interval of intercepts. Intersection of all pairs is necessary and sufficient for a common intercept on a line. At slope one the interval has radius 1 µs. If the centers span W, the least extra symmetric allowance **on the TSF side** is `max(0, W/2 − 1)` µs. The affine test permits any positive slope. It makes no allowance for changes of offset inside a segment.
4. With independently sourced values already on a common scale compute `T − G − O` or `T − Q − D − O`. Sum coefficients of the same bounded error with sign before taking its absolute value. Add independently bounded radii linearly. Reject mixed source, generation, event, circular role, unavailable, expired or missing bounds. Names are synthetic declarations. A caller cannot establish independence by labeling a field. Never substitute `(T−S) mod 2³²` for O.
5. For every extra, form the observed TSF increment minus the allowed increment on each neighboring edge. If x is removed from the extra, the incoming increment decreases by x and the outgoing increment increases by x. Intersect the incoming excess with the negative of the outgoing excess. This necessary screen allows independent edge errors. It need not realize one joint trajectory. The [additional one-sided check](CAUSAL-CONTROL-B14.8A.md) uses no SoC term in the inequality.

## Offline runbook

Use Python 3.11+ from `research/utc_quorum`. Set the variables below to the indicated **existing local** inputs and a new, writable output directory. The generated controls and historical analysis need no new packages. The five folders are original sampler folders with their archived companions. The Git checkout must contain the pinned B14.5 reader history. For ETLs use a Windows MSVC C++17 developer shell with the installed SDK. Use an ordinary account and the matching developer toolchain. The file roots are the primary artifact tree, private evidence tree and bound checkout. Use the exact local or archived driver with its adjacent catalog and a separate archived catalog copy.

```powershell
python -B -W error -m unittest tests.test_clock_closure tests.test_clock_archive -q
python -B -m verification.clock_closure_study --simulate --output "$out/controls.json"
python -B -m verification.clock_closure_study --wht $repo --station $short1 $short2 $short3 $idle $loaded --output "$out/history.json"
python -B -m verification.clock_archive --driver $driver --catalog-copy $catalog --roots $primary $mirror $bound --output "$out/archive.json"
```

Use a fresh filename each time. The generated arithmetic and parser controls run without Windows clock bindings. Both private historical modes use Windows. Git pins LF for the C++ file so the source digest survives a Windows archive export. Exit 0 covers generated controls only. Exit 1 means an internal control or witness failed. Exit 2 refuses inputs, unavailable toolchain, processing or output errors. Exit 3 returns an unqualified historical report. Examine missing, different, loss and unsupported counts even on exit 3. A failed write can leave a partial file. Discard it and use a new destination. The worker builds in a temporary directory. To undo the local replay remove only the newly created reports. Keep private results out of Git. No hardware session, service, setting or acquisition hold requires rollback.
