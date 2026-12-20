# B14.10A • Conditional clock projections and receipt-order replay

[Plan](EXPERIMENT-B14.10A.md) · [Active-loop supplement](COMPUTE-B14.10A.md) · [Results](FINDINGS-B14.10A.md) · [Physical evidence](DISCRIMINATION-B14.10A.md)

## Keep the two analyses separate

A1–A3 use the complete archive and the previous first-member labels to test physical hypotheses. A4 is a prefix computation on the timing channel alone. Its evaluator may inspect later data **after** the outputs are fixed. Historical scores refer to diagnostic labels and observed availability. No method identifies a physical trigger, measures actual use or authorizes an application timestamp.

The [runner](../verification/transition_study.py) uses the five original seals and Windows readers. It checks the station, request ledger, association, health and parity before reporting. It retains 16 continuity segments. The rate analysis uses the four containing the seven alternate candidates, with no bridging across gaps. The eleven comparison ETLs and sidecars use the [existing roster and scanner](SOURCES-B14.9A.md). Scan references require an unambiguous match to the frozen transport windows among **all** reports without command exclusion. The scanner never feeds the screen. Keep the all-report template, joint monitoring boundary, trial disposition and recorded loss separate.

## A1 • Elapsed-time projection

Use h in integer ps. The log upper endpoint is the recorded tick plus one 100 ns tick. Use the original lower bound only for admitted scheduled observations. Retain the B14.9A common-SoC interpretation with duration scales l=1,000,037 and u=1,000,039 ps/unit. Keep the ordinary TSF edges at ±200 ppm and a 25 µs jump allowance per observed ordinary edge. Use b=0 at bin centers, or b=1 for a conservative independent difference-bin screen. The latter is an outer relaxation for TSF. Integer-time feasibility at bin centers is constructive. Real clocks, actual quantizers and common sampling remain assumptions.

[The solver](../clock_observer/scan_envelopes.py) enforces every SoC pair inequality without constructing the dense matrix.

```text
l (S_j − S_i − b) ≤ h_j − h_i ≤ u (S_j − S_i + b)     for i < j
h_i ≤ x_i ≤ h_i + b l           x_i − l S_i is nondecreasing
h_i ≤ z_i ≤ h_i + b u           z_i − u S_i is nonincreasing
```

Subtract the inequalities at i and j to recover each pair bound. Conversely, choose `x_i − l S_i` as the running maximum of `h_k − l S_k` for k through i. Choose `z_i − u S_i` as the running minimum of `h_k + b u − u S_k`. These choices satisfy the auxiliary bounds whenever all original pair bounds hold. In particular, three intervening edges cannot claim three fresh difference bins between the same endpoints.

Withhold the proposed alternate TSF edge when estimating its rate. Use [sparse elimination](../clock_observer/source_discrimination.py) to find a feasible potential p on the remaining constraints. A bound `h_j − h_i ≤ w` gives the nonnegative cost `w + p_i − p_j`. Shortest paths from a chosen vertex give simultaneous tight upper differences to every vertex. Reverse edges give the lower differences. Restore the origin and verify each full extremal history against every constraint. Tests compare against direct dense all-pair closure and perturb endpoints by 1 ps. The implementation bounds the graph at 2,666 physical points per segment and the previous elimination limits still apply.

For an alternate TSF difference t in µs over projected duration [L,U] ps, the signed ppm hull for positive increments is

```text
lower = (t − J − b) × 10^12 / U − 10^6
upper = (t + J + b) × 10^12 / L − 10^6
```

J is 0 or 25 µs across that alternate interval. Only three intervals are available. A hull gives limits on an interval-average rate consistent with the chosen jump bound. It cannot reveal within-interval changes. No rate is computed for a lone observation.

Let a_i and b_i denote the lower and upper TSF differences after those allowances. A uniform extra difference allowance d permits an intersection of the rate hulls only if `(a_i−d)/U_i ≤ (b_j+d)/L_j` for every i,j. The least nonnegative d for the relaxed test is the maximum of zero and all `(a_i L_j − b_j U_i)/(L_j + U_i)`. A positive d excludes a common rate under the original assumptions even with independent phase origins. Zero would not establish a common integer-lattice realization. It would only pass this screen.

## A3 • One step shared between two pieces

Reinstate the alternate edge at ±200 ppm and 25 µs before projecting phase. Every first member here lies between two ordinary points. Propagate one ordinary baseline forward from the left and backward from the right to that same hypothetical time. Let the two no-step reachable bands, including their endpoint bin allowances, be [a,b] and [c,d] in attoseconds. Their shared allowance J is 25 µs **total absolute step variation** on the original ordinary edge. The distance of the intermediate value to each band is the least adjustment needed on that piece. Sum those distances and require at most J. Equivalently,

```text
lowest  = max(a − J, c − J, (a + c − J)/2)
highest = min(b + J, d + J, (b + d + J)/2)
```

This permits splitting the total allowance. The mixed terms prevent spending the full amount twice. For the lowest ordinary value, make the elapsed time from the preceding endpoint shortest and the time to the following endpoint longest. Both occur together in the upper-difference history from the inserted point. Reverse for the maximum. Subtract the resulting bounds from the alternate TSF band with signs reversed. Keep exact fractions. Individual extrema need not all occur in one history. Disjoint intervals still give a necessary lower bound on phase movement. Intersection cannot prove a fixed phase.

## A4 • Receipt-order screen

[Python](../clock_observer/arrival_screen.py) is the reference. [C++17](../verification/arrival_screen.cpp) is a standalone finite worker. It receives normalized integer tuples through a private pipe. Neither operates a driver, clock or tracing session. The public CLI never exposes the raw wire data. The worker is single-owner and has no publication interface.

- Keep order of arrival, including order within a tied QPC tick. Record the observed command action, interface context, report, joined words, SoC diagnostic, low-word difference and receipt tick. No sorting, future callback, raw trace look-ahead, accepted status, later partner or first-member label enters the decision. Require nondecreasing marks, valid words and complete groups. Reject malformed inputs, partial resets and incomplete tails. The synthetic reset clears history. No hardware-generation signal is invented for historical groups.
- At final companion receipt classify command proximity using the already seen same-interface command **log** interval, inclusive at both ends. There are four outcomes. No command in the window, one unused command, multiple commands, or one already used command. A recent command can be consumed at most once. Mark every contender used on ambiguity. A later command cannot reclassify a completed prefix. Use 20 ms primarily and 2/100 ms as sensitivity checks.
- A separate comparison uses the most recent previous complete group with a unique unused nearby command. This is a provisional reference even if the current rate test issues a warning. It expires after a 3 s log gap. Compare positive increments up to 10 million units using the earlier ±200 ppm, +37 to +39 ppm duration, 25 µs step and one difference bin. A missing or stale reference, nonpositive increment or unsupported scale is unresolved. The C++ products fit unsigned 64-bit integers within those limits. An excess or deficit contradicts the model only. No temporal match can prove exclusive ownership.
- The matrix rows in each result are absent, unique unused, multiple and reused. The columns are unresolved, compatible, excess and deficit. Compare all four integer decision fields on every group. Report final receipt latency from the report log at 10 MHz. The earliest possible completion under assumed extra work of 0, 10 or 100 µs is compared to log+100 µs, log+2 ms and, for assigned records only, the controller processing mark. None of these is a measured application-use deadline. The receiver recorded buffered diagnostic arrival.
- Each batch has a fixed count of at most 100,000 input rows. Discard the entire batch on nonzero exit. A successful comparison preserves the no-publication rule, including generated reset, alias and competing-command tests.

## Offline reproduction

Start in `research/utc_quorum` with Python 3.11+, an ordinary account and a C++17 toolchain. Use a matching Windows MSVC developer shell for private modes. Set `WIFI_TIME_NATIVE_CC` to the trusted compiler path if needed. Use an existing local output directory and a fresh filename for each command. No dependency installation or administrator access is required on a provisioned host.

```powershell
python -B -W error -m unittest tests.test_scan_envelopes tests.test_arrival_screen -q
python -B -m verification.transition_study --simulate --output "$out/controls.json"
python -B -m verification.transition_study --wht $repo --station $s1 $s2 $s3 $idle $load --output "$out/station.json"
python -B -m verification.transition_study --controls $a $b $c --other $o1 $o2 $o3 $o4 $o5 $o6 $o7 $o8 --output "$out/archives.json"
python -B -m verification.arrival_benchmark --output "$out/active.json"
```

Use the full Git checkout and five original folders, or the three known trial folders and eight comparison folders with all companions as specified in the [prior runbook](SOURCES-B14.9A.md#reproduce-without-acquisition). No capture fallback is available. Run the [optional active-loop comparison](COMPUTE-B14.10A.md) separately. Its timings can vary. Replay the deterministic reports from a clean export and compare exact hashes.

Exit 0 denotes generated controls or a completed benchmark, 1 a failed internal check, 2 invalid input or execution failure and 3 a historical report that remains unqualified. Remove only newly generated reports for local rollback. A failed write may leave a partial file. Temporary builds are discarded automatically. Preserve original input bytes, both holds and all other work.
