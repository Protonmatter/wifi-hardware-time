# B14.11A • Arrival stages, causal projection and replay

[Plan](EXPERIMENT-B14.11A.md) · [Supplement](COMMAND-B14.11A.md) · [Results](FINDINGS-B14.11A.md) · [Producer requirements](PRODUCER-B14.11A.md)

## A1 and A2 • Observable prefixes

Work in 10 MHz QPC ticks. A subscript 0 denotes a driver diagnostic log timestamp. C, R, S and D denote the corresponding reader receipts. The [observer reader](../../acquisition/run_acquisition_campaign.py) timestamps a line **before** enqueue. Receipt precedes subsequent parsing, validation and use. These times supply optimistic floors for availability.

| Receipt | New information | Permitted diagnostic action |
|---|---|---|
| C | Action 4 was logged for an interface | Retain a pending candidate. No TSF is present. |
| R | TSF words and interface. U = R₀. | Freeze absent, unique unused, multiple or reused command proximity from the already seen stream. |
| S | Global and SoC words, without an independent interface field | Compute a tentative difference check against the preceding complete command-near anchor if its reference is usable. |
| D | Interface and `(TSF − SoC) mod 2³²` | Verify the residue and report interface, then commit diagnostic command use and reference state. This word is not elapsed delay. |

The [Python reader](../clock_observer/evidence_stages.py) observes the existing [B14.10A gate](../clock_observer/arrival_screen.py). The [native C++17 worker](../verification/evidence_stages.cpp) independently processes the normalized stream. At each of R, S and D they compare sequence, stage, proximity, movement signal and elapsed ticks. Match the final fields against the unmodified full-group replay. Primary lookback is 20 ms in log time. Repeat at 2 and 100 ms. Commands must already have arrived. Never sort the reader stream by log time. Retain reader order on ties. Fail a corrupted, reversed, truncated or reset-interrupted group and discard the batch. The worker performs no publication or clock reads. Its output is for parity, without measuring time to execute a warning.

A provisional warning can cause quarantine. It cannot make the observation eligible. One stream may end just after a valid group. A second stream can have the same prefix plus a competing group inside the request interval. Both supply the same prefix decision. The [historical screen](../../clock_models/sample_screen.py) can examine later rows and the next request boundary. Its final disposition cannot be an input to the prefix computation.

## A3 • Which intervals are measurable?

Use [the earlier definitions](DELIVERY-B14.6B.md), [campaign writer](../../acquisition/run_bound_campaign.py), [wait logic](../../acquisition/report_wait.py) and [archived timeline binder](../verification/delivery_study.py). L is the request start stamp, I observed terminal completion, K the controller's validated receipt, B listen start, W wait finished and P a processing mark before schedule persistence. The request-side coordinates are supplied to the controller at K. There is no sampled application-use timestamp.

- G = max(I, D₀, U+1) is an optimistic cost floor with assumed evidence identity. Q = max(K, D, U+1) is complete receipt. A = max(P, Q) is the offline analysis boundary. Compare R and S joins with Q at those identical operations. Partial joins are timing sensitivities only.
- The controller partition is L→I, I→K, K→B, synchronous flush calls, other wait intervals, W→P and any remaining time to A. Each operation retains all its recorded calls and status. The sum equals A−L.
- On the observer path count L→U, U→min(R,D₀), max(0,R−D₀), R→S, S→D, D→Q and Q→A. This also sums to A−L. Track D₀ later than R separately. Controller and observer partitions describe the same elapsed interval. Never sum across them.
- Intersect [U,R) with half-open call brackets [start,end), before, between and after regions or no-flush time. A read exactly at flush return belongs outside that call. Check operation and aggregate conservation. Time inside a flush bracket is elapsed overlap. The record does not timestamp buffer release, process scheduling, pipe transfer or parsing separately. It cannot assign that overlap to a cause.
- Percentiles use nearest ranks on each population separately. The p95 of a lead uses paired differences. Never calculate that statistic by subtracting two p95 values.

## A4 • Estimate at the current tick, using only evidence already in hand

The [receipt join](../clock_observer/availability_replay.py) merges two ordered input streams by receipt. A terminal record wins a cross-channel tie. Require a single outstanding candidate, the same interface as its unique unused command and a command mark within [L,I]. Classify the completed candidate as timely if U−L ≤ 20,000 ticks. Only at Q can this projection scenario incorporate it. A late result clears the history at its own Q. A timing match cannot demonstrate trigger ownership. Archive digests, metadata and the retrospective ledger are separate verification gates. No future confirmation, later partner, scheduled classification or scan callback is used to form the candidate. The same-interface, one-source, fresh assignment and continuity premises are **assumptions** even when the ledgers agree.

The measurement interval is [L,U+1]. The query t is an integer QPC tick at or beyond U+1. For a reported TSF T in µs assume an inclusive bin [T,T+1]. With 99,980 and 100,020 ps per host tick and a 25 µs discrepancy allowed **over any interval** from anchor to query, use

```text
lo(t) = max_i [ T_i × 10^6 − 25 × 10^6 −  99980 × (U_i+1) ] +  99980 × t
hi(t) = min_i [(T_i+1) × 10^6 + 25 × 10^6 − 100020 × L_i ] + 100020 × t
```

A new anchor must be compatible with earlier constraints at a time inside its capture window. A contradiction latches until an observed reset. Recheck each primary span's first and last tick against the earlier pinned causal provider. [The new implementation](../clock_observer/current_projection.py) stores signed integers and exact fractions. It never calls the future-bracketing settlement routine.

For a single anchor with placement half-width p in µs and elapsed time d in µs from the center of the window, the exact midpoint radius is `25.5 + p + 0.0002 d` µs. A frozen intersection grows at the same slope. An added 10 ms of delivery increases radius by 2 µs while the clock advances approximately 10 ms. Charging the delivery interval again at full scale would double-count elapsed time. Assigning the old value to the receipt instant incurs a large phase bias. The reported naive lag lower limit compares the lower endpoint of the single-anchor projection at Q with the original TSF bin center.

### Time coverage and rounding

Use the complete recorded session [start,end). Count no estimate before the first usable anchor, after revocation or after the 3 s age limit from the latest accepted L. Include the startup, all skipped positions, rejected observations and tail in elapsed time. A recorded skipped slot observed later does not backdate a cut. Overlap is rejected even across a timeout. Also compare a 1 s cutoff and the case that revokes on receipt of each complete extra. The new sample starts a new history after expiry. The session endpoints and counters describe an offline population, never an instruction to poll faster.

Let w=hi−lo in ps. A threshold M in whole µs requires `w < 2M × 10^6` for the exact midpoint and `w + 10^6 < 2M × 10^6` for the uniform nearest-µs guard. Since w grows by 40 ps per tick the counts are closed-form. The rounded point is the nearest whole µs to the midpoint with half ties upward. Its exact radius can cross a threshold repeatedly. In the remaining one-µs strip, the count of integers in the open interval `(hi/10^6 − M, lo/10^6 + M)` is zero or one. Sum `ceil(lo/10^6) − floor(hi/10^6) + 2M − 1` over the strip by Euclidean floor sums. Include neither equality endpoint. Exhaustive small-window tests independently check all three counts.

### Lower witnesses

Consider only the retained host windows and integer TSF words, without constraints from the SoC trajectory, other sensors or future observations. Fix each true value at its bin center and assume no jumps in the past. Every attainable last-capture time belongs to a continuous interval. Starting at the first window, propagate its earliest and latest edges by the observed TSF increment divided by the fastest and slowest rates respectively. Intersect with the next window. The construction is exact for these continuous capture times because each in-range increment can be realized by a constant-rate piece between adjacent samples.

If this interval is [E,F], a slow continuation from F and a fast continuation from E are both possible. Their separation at t is exactly `w(t) − 51 × 10^6` ps for a feasible prefix. The code checks both endpoints against this identity. Half their separation lower-bounds the worst-case error of **every** estimate based only on the declared information. This remains a lower bound with quantization and allowed jumps because these histories are a subset. A lost witness is recorded and cannot prove impossibility. With permission for a single positive or negative full step in the future, a separate witness adds 50 µs of separation strictly after window closure. It assumes signed discontinuities are allowed. The headline 100 µs result requires neither step.

`impossible_no_jump` and `impossible_one_future_step` are nested counts. `unresolved` is the exposed remainder outside midpoint support and the stronger witness. Missing ticks are separate. The latest-only placement scenarios report only sufficient support, without applying the original lower witnesses to the altered windows.

### Sensitivities

Keep the same conditional observations, session boundaries and late revocation times for comparisons. Evaluate impossible-to-observe instant availability at U+1, G, partial R/S joins, actual Q, A, and Q plus 10 or 100 µs on the same time axis. The timing-only cases grant the later membership information in advance. They are counterfactual. The [exploratory command edge](COMMAND-B14.11A.md) assumes a stronger physical premise. Hypothetical latest-only placement uses an independently known interval centered at the recorded midpoint, restricted to lie inside the original window. It does not claim that a shortened interval contains the true sample. No missing tag is filled in and no new cadence is synthesized.

## Offline reproduction

Use Python 3.11+ in `research/utc_quorum` and a C++17 toolchain. On Windows use a matching MSVC developer shell with a trusted compiler, optionally selected by `WIFI_TIME_NATIVE_CC`. Use an ordinary account and an existing local output directory with unused filenames. The private modes require Windows, trusted local immutable files and, for the five sessions, the full repository and pinned Git objects. Use the original inputs described in the [B14.10A runbook](TRANSITIONS-B14.10A.md#offline-reproduction). The comparison mode reuses the saved-file scanner and its size, timeout, path, loss and hash checks. Generated controls require no originals.

```powershell
python -B -W error -m unittest tests.test_evidence_stages tests.test_current_projection -q
python -B -m verification.availability_study --simulate --output "$out/controls.json"
python -B -m verification.availability_study --wht $repo --station $s1 $s2 $s3 $idle $load --output "$out/station.json"
python -B -m verification.availability_study --controls $a $b $c --other $o1 $o2 $o3 $o4 $o5 $o6 $o7 $o8 --output "$out/archives.json"
```

Exit 0 means generated control success, 1 an internal cross-check failure, 2 an input, toolchain or processing refusal, and 3 unqualified historical diagnostics. Keep outputs private. A failed write can leave a partial file. Roll back only the new files. The native workers build temporarily. There is no session, setting or driver state to restore.
