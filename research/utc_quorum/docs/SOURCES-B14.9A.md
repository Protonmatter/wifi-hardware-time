# B14.9A • Scan context, source models and offline reproduction

[Plan](EXPERIMENT-B14.9A.md) · [Findings](FINDINGS-B14.9A.md) · [Observation design](OBSERVABLES-B14.9A.md) · [Earlier clock map](CLOCKS-B14.8A.md)

## A1 • What can generate a pair?

The [previous scan study](../../../docs/acquisition/scan-tsf-results-2026-10-03.md) retained three actual scan calls on the studied build, with no private timing requests. A and B stopped without observed completion. C observed completion after its deadline. They supply a known timing comparison. All three remain failed experiments under their original four-second rule.

The [inspected Windows wrapper](../../../docs/tsf/private-tsf-fast-paths.md) distinguishes read-value, QTimer capture and automatic reporting. The auto-report path has a stateful per-interface gate and no recovered interval input in that wrapper. A separate [public Qualcomm WMI header](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8650/blob/38d50357db2728300a61b6f757f2d3a09651c155/vendor/qcom/opensource/wlan/fw-api/fw/wmi_unified.h#L29750-L29779) aliases automatic enable and periodic request at action 5 and describes a minimum period of 1,000 ms. It supplies no Windows firmware schedule. The [diagnostic inventory](CLOCKS-B14.8A.md) includes a separate automatic reporting definition. Action descriptions, scan-start transport text and lifecycle callbacks are different evidence. Never infer a half-second configuration, a trigger or a safe setting from a repeated spacing.

The [native file reader](../verification/scan_context.cpp) uses OpenTraceW in file mode, ProcessTrace and CloseTrace. The worker records only classes, raw QPC, ID and version on a private pipe. It counts every callback and WlanLogger event, retains the observed WlanLogger time span and reconciles it with the existing timing header and summary. The timing sidecar is hash-bound to the original [B14.8A byte audit](FINDINGS-B14.8A.md). Require exact ordered command/report marks, plus raw/live agreement and complete word groups including the difference residue. Never export an address, interface identity, payload or global QPC coordinate.

- The text grammar follows the [previous scan-context extraction](../../acquisition/Export-TsfContext.ps1). WlanLogger ID 1, version 0 supplies the anchored WMI scan-start command. ID 19, version 0 supplies the anchored scan callback family. A substring elsewhere, another ID, hidden tail or unsupported version cannot supply the marker. Callback family counts carry no completion status. The archived callback decoder remains the source for the earlier trial C status.
- Use the entire 0–650 ms interval after the transport mark. Require one candidate at 0–100 ms and one at 400–650 ms, gap 450–550 ms. Inclusive limits are in 10 MHz QPC ticks. The 20 ms prior-command exclusion needs its own lookback. A report at an endpoint counts once. A window with a third candidate cannot win. Every window including a clipped window competes for ownership of observed candidates.
- The primary ETL coverage is the intersection of observer lifetime and observed WlanLogger extent. For joint coverage further restrict the end to the last successful health query. Also record nominal observer lifetime and the 2, 100 ms and all-report alternatives. Repeat the original screen after shifting starts by ±1 and ±2 s. Each result retains separate counts for censoring, singletons, empty windows, incorrect patterns and shared candidates. Files with lost events or failed observer shutdown remain descriptive only. A time span and successful close cannot prove that every possible event was generated.
- The [archive CLI](../verification/scan_archive.py) checks the complete set of eleven files twice and binds all declared sidecars. Limits are 2 GiB per ETL, 60 million callbacks, 100,000 selected lines, 8 MiB pipe, 16 MiB per companion and 240 s per native file read. The existing controller and acquisition limits are unchanged.

## A2 • Joint feasibility

[The historical study](../verification/source_study.py) uses the existing B14.5 and B14.6A validators, station identity pins and 16 original segments. Only accepted scheduled observations have submission bounds. Preserve all late groups in the ledger, never use them to fill gaps. Insert an extra only inside a continuous accepted segment, retain the original order and give it no assigned lower host bound.

For observed tags T and S in µs, let h be the proposed common read time, an integer number of ps. The upper limit is the report log plus one tick. Use the pre-submission reading for a scheduled lower limit. For each adjacent pair constrain h by

```text
(ΔS − b) × 1,000,037 ≤ Δh ≤ (ΔS + b) × 1,000,039
```

For consecutive observations of the *same proposed TSF source* impose

```text
(ΔT − J − b) × 10^12 / (10^6 + r) ≤ Δh ≤ (ΔT + J + b) × 10^12 / (10^6 − r)
```

Take r at 100 and 200 ppm and J at 0 and 25 µs. Charge J per observed edge of that source. Use b=1 and round duration limits outward for a necessary screen with independent difference bins. Use b=0 and round inward for an explicit integer-time witness at the observed bin centers. Difference-bin feasibility need not supply consistent absolute bin errors. A center failure alone cannot eliminate other positions in the bins. No transition-rate restriction is assumed between admissible increments.

Each constraint is an interval on a difference. Store both directions. Eliminate one time k by projecting its neighbors. If `a ≤ i−k ≤ b` and `c ≤ j−k ≤ d` then `c−b ≤ j−i ≤ d−a`. Intersect each implied edge with the previous bounds. Restore in reverse order using the common intersection of the retained intervals. Integer endpoints and a fixed origin allow an integer restoration. Verify every original inequality. Oversize, disconnected or dense graphs fail closed. Generated fixtures compare against exhaustive enumeration.

Fix the scheduled observations to source zero. Enumerate every binary assignment of extras within a segment, testing the same SoC path for both TSF labels. Keep all feasible masks and compare with the control that removes all extras. The first-only hypothesis was informed by earlier inspection. The search includes every other binary assignment with the scheduled labels held fixed. Absolute source phase is free at the first use in each segment. There is no implied source count, association across gaps or firmware identity.

## A3 • Two histories and an independent inequality

For a center path, interpolate the ordinary TSF in time between the ordinary endpoints surrounding each alternate point. Retain the exact fractional difference from that baseline. Applying the difference just at that observation and undoing it reproduces every word. Verify the baseline against its rate and step budget on each subinterval. The extra offset changes are separate hypothetical events, outside that baseline budget. These constructed offsets were calculated using the tested observations. They are witnesses of ambiguity and are inadmissible as independent calibration.

For a test independent of the scheduling model, let H1,H2 be the report log ticks and d the TSF increment in µs. If the first reading existed by H1 plus one tick, the maximum same-clock duration at −200 ppm with a 25 µs step and a 1 µs difference bin is `(d+26)/0.9998` µs. The age of the second value at its own log then has the lower bound

```text
max(0, (H2 − H1 − 1)/10 − (d + 26)/0.9998) µs.
```

Round the lower endpoint down to ps. This calculation assumes a common ordered source and bounded progression. It has no scheduled submission or SoC term. The 25 µs step limit applies to the whole pair here. A2 instead charges each consecutive same-source edge. For one intervening ordinary event the single-source A2 model can allow 50 µs across that pair. To test this looser age bound replace 26 by 51 in the formula. A large necessary age can also indicate a wrong clock assumption. No observation of an actual cache write or a physical read follows from the inequality.

## A4 • Windows and BSS context

[The original observer](../../acquisition/live_observer.c) filters the selected interface and marks the lifecycle callback under its output lock. [Windows notification registration](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanregisternotification) delivers a source and code. The installed SDK 10.0.26100.0 and Microsoft's [source constants](https://raw.githubusercontent.com/microsoft/win32metadata/main/generation/WinSDK/RecompiledIdlHeaders/um/l2cmn.h) and [WLAN enumeration](https://raw.githubusercontent.com/microsoft/win32metadata/main/generation/WinSDK/RecompiledIdlHeaders/um/wlanapi.h#L849-L889) identify source 8 as ACM, code 7 as scan completion and 26 as scan-list refresh. These are callback observations. [WlanScan](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanscan) is asynchronous. Neither callback timestamps a physical sample or provides a scan token for the report.

Check all eligible windows including control anchors. A first member is compared with callbacks 5.75–6.35 s later and a second with callbacks 5.15–5.90 s later. Use the same reverse-uniqueness rule and the last health boundary. Evaluate earlier mirror windows, shifted windows and ordinary reports. The five-session controls are accepted scheduled reports. In the eight other archives the controls are reports near commands by the screen alone. Neither timing direction gives independent causal evidence. Multiple controls can compete for one target. Report each cohort separately.

[The cache reader](../../acquisition/bss_reader.py) checks the connected BSSID around the read and hashes the six bytes. Recompute that digest from the private connection record, require a unique observed association and match every retained cache row. Count nonadvancing advertisements, preceding and following observation distances and overlapping read brackets. A [BSS entry](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_bss_entry) contains a peer timestamp. Its [list retrieval](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlangetnetworkbsslist) is not a timestamped reception of the corresponding frame. The observer can miss an intervening state. Do not align bank changes to a beacon by proximity.

## Reproduce without acquisition

From `research/utc_quorum` use Python 3.11+ with a fresh destination. For native tests use a C++17 toolchain. For the private modes use a Windows MSVC developer shell and trusted local, immutable folders. No elevation, connectivity, adapter or new trace is required. Use the full repository with the earlier pinned Git objects. The first five variables below are the five original station folders. A, B and C identify the original scan trial folders containing `tsf.etl`. Each of the eight additional folders must contain its ETL and own archived sidecars. The input order is immaterial.

```powershell
python -B -W error -m unittest tests.test_source_discrimination tests.test_scan_archive -q
python -B -m verification.source_study --simulate --output "$out/generated.json"
python -B -m verification.source_study --wht $repo --station $s1 $s2 $s3 $idle $load --output "$out/station.json"
python -B -m verification.scan_archive --controls $a $b $c --other $o1 $o2 $o3 $o4 $o5 $o6 $o7 $o8 --output "$out/scans.json"
```

Generated success exits 0. Exit 1 signals failed internal checks. Exit 2 refuses invalid inputs, missing prerequisites or processing errors. Historical results exit 3 even when every calculation succeeds. Inspect `intact`, `loss`, `observer_close`, `shifts`, `joint` and `notification` before drawing conclusions. Review `anchor_outer` and `anchor_center` before attributing a rejection to extras. Generated labels do not qualify hardware. Keep raw and derived private files local. A failed write can leave a partial report. Remove only the new output and retry to a fresh name. The worker builds temporarily. There is no setting, running process or radio state to restore.
