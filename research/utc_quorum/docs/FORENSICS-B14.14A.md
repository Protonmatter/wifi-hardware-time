# B14.14A • Case reconstruction and placement mathematics

[Plan](EXPERIMENT-B14.14A.md) · [Exploratory extension](STABILITY-B14.14A.md) · [Results](FINDINGS-B14.14A.md) · [Event and verification design](PRODUCER-B14.14A.md)

## What the study consumes

[forensic_study.py](../verification/forensic_study.py) first reproduces the exact [B14.13A](CORRECTIONS-B14.13A.md) historical report. The pinned chain includes the complete five-session roster, upstream Git objects, native C++17 checks, stored requests and original observer records. The new reader checks the pins again, reconstructs each controller/diagnostic pair in receipt order and checks the delivery ledger separately. It rejects input drift, loss, unexpected cases and population changes. No device access or new acquisition.

L is the recorded submission mark, C the command log, I the observed terminal completion, K the controller receipt, U the TSF report log and H the following 100 ns tick. S is the SoC count. R is first reader receipt, D the final required diagnostic receipt. Q=max(K,D,H) is availability before application validation. P is the processing mark. First visibility and event time differ. Use only Q and earlier information for causal decisions. The full-timeline denominator is the original sampler lifetime. Late revocations, all startup, gaps, unsupported time and the tail remain in that denominator. No use of an observation before Q or after the previous three-second expiry. Five-word comparisons and constructed histories may use future observations and never improve an earlier estimate.

## A1 • Reconstruct, rank, then inspect context

[case_timeline.py](../clock_observer/case_timeline.py) retains the selected event and two timely neighbors on each side. The timeline contains signed tick offsets from each row's submission, each submission relative to the case, word increments, I/O marks, the three logs, reader stages, flush intervals, controller wait and P. The earliest neighbor's increments may refer to an earlier same-epoch observation. Retain both the chronological request position and the timely ordinal.

The four labels were already known from the [prior screen](DECIMATION-B14.13A.md). The comparison pool requires the same epoch and a five-word neighborhood. Each score uses six Q-available host features, C−L, U−C, I−L, U−L, Q−L and I−U. For each feature, compare with the lower median over the preceding 30 timely observations in that epoch. Divide absolute departure by the larger of its prior lower median absolute deviation and 10 ticks. Take the maximum. No target words, final P, future skip label or later callback enter the score.

Choose nine distinct comparison centers per case in the same session, epoch and preceding L-gap class. Exclude the selected centers and their two immediate neighbors on either side as comparison centers. Require 30 prior observations. The SHA-256 sort key covers the study label, purpose, attempt count, matched case and ordinal. Resolve score ties with a separate key. The design compares known cases against matched decoys. It is neither a blinded re-discovery nor an exchangeable trial population.

Count records within ten seconds of the center's L, showing the nearest signed displacement, counts by Q, and censoring outside observed health or cache support. An extra is known only once its complete group arrives. The skip marker is a retrospective processing-time proxy for an operation with skips. The cache mark is the end of a local cache query. No real-time exposure credit uses these fields. Callbacks are distinct from scan starts. A connected sample is not continuous link evidence. Idle or loaded is a session label. There is no per-event independent power, W32Time adjustment, hardware latch or firmware mapping-commit mark here.

A separate screen fixes the slope using the preceding pair and the latest same-epoch pair at least 60 seconds earlier in Q. On the next receipt flag |ΔT−slope·ΔS|>30 µs. A later pair confirms reversal only if the same rate yields the opposite sign, magnitude >30 and absolute sum ≤10. No selection on confirmation at the original receipt. The immediate opportunity metric counts unflagged anchors with a usable past rate until the next update or expiration. The delayed recheck requires two consecutive known, unflagged anchors in one epoch. It starts at the second receipt and ends by the next update or the first anchor's own deadline. Neither test authorizes publication.

## A2 • Different physical histories, identical reported words

[counter_worlds.py](../clock_observer/counter_worlds.py) fixes all other observations at bin centers. Subtract a half unit from both counters in the equations, so a stationary observed center is written as its integer word. For immediate neighbors a,b let

```text
m = (T_b−T_a)/(S_b−S_a)
T* = T_a + m(S−S_a)
S* = S_a + (T−T_a)/m
(T*−T) = −m(S*−S).
```

Insert both possible points in increasing SoC order. At the first the true pair is (T,S*), and at the second it is (T*,S) for the four observed negative residuals. Test all remaining pairs of the same epoch unchanged. Every latent knot must lie inside [L,H]. Test two alternative fences at the selected center alone, lower C in place of L, or upper min(H,I+one tick) in place of H. These are sensitivities, not evidence that either boundary fences a physical read.

For each increment intersect the continuous duration intervals in host picoseconds

```text
[AΔS,BΔS]  and  [10¹²ΔT/1,000,200, 10¹²ΔT/999,800],
A = 1,000,037 and B = 1,000,039 ps/count.
```

Propagate a closed reachable interval, reconstruct a trajectory backward and recheck every duration and bracket with fractions. Linear interpolation between knots realizes the two rates. A common two-knot trajectory supplies three alternatives. Read T first and S later, read both later with T reported low, or read both earlier with S reported high. A mapping error changing a word has the same numerical effect as an erroneous field. The observed residue is derived from the reported pair, so retaining identical words preserves it. This is a consistency witness, with no file edits. The [continuous path](CORRECTIONS-B14.13A.md) without a word displacement is another explanation.

The local envelope also accounts for bins. For slope m in the product-rate interval and each of four outside words, an intercept must lie in [T_j−m(S_j+1), T_j+1−m S_j]. Intersect their slope constraints. If the remaining intercept band is [b₋,b₊], a center-only vertical displacement lies in [T−m(S+1)−b₊, T+1−mS−b₋]. A horizontal-only shift is its negative divided by m. Evaluate interval endpoints and line switches exactly, then round the ranges outward for display. These are conditional on a single local line for the outside words. The independent trajectory test does not require an exactly affine five-word history. A failed construction alone cannot name a faulty word.

## A3 • State-dependent offsets

[placement_states.py](../clock_observer/placement_states.py) uses four H−L width classes ending at 225, 275, 400 µs and infinity. Each splits by I before H or otherwise. State 2 is 225 < H−L ≤275 µs and I≥H. Assume one offset c_g per epoch and state g for a specified host mark Z, and a placement residual |x−Z−c_g|≤p. The paired SoC read time y can differ from the TSF read x by at most s. For states g then h the necessary constraints are

```text
L_i−Z_i−p ≤ c_g ≤ H_i−Z_i+p
A(ΔS−1)−ΔZ−2(p+s) ≤ c_h−c_g ≤ B(ΔS+1)−ΔZ+2(p+s).
```

Use p=25 µs, s=0 or 10 µs. Take prior extrema of A·S−Z and B·S−Z by state. Close the directed constraints including the origin. A negative cycle excludes even hindsight constants. Compare with one offset and no states. For individual classes count all same-state conflicting pairs and peak discrepancy, inside 30 s of Q and across each full epoch. Test equality inclusively. Individual state counts and times are independent of any pass. Each selected observation contributes from Q to its original span end only. Do not extend across a refusal.

Alternate epochs in increasing session-attempt order, nine in each group. Only the even group is for the prespecified evaluation. Require ≥20% of timely observations, ≥200 positions and representation in at least five evaluation epochs. Every session was previously studied. This is a deterministic split, not independent validation.

### Exploratory range proof

[placement_range.py](../clock_observer/placement_range.py) fixes simultaneous centers and checks that all allowed SoC durations already satisfy the no-jump TSF limits. Include all observations even when testing just the chosen subset. Propagate [L,H] forward and backward to get sharp host marginals [l_i,h_i]. For i<j define a=AΔS, b=BΔS, z=Z_j−Z_i. For each selected pair the allowed elapsed interval is [max(a,l_j−h_i),min(b,h_j−l_i)]. It is sharp because projecting the path's difference constraints leaves only the direct path and paths through the host origin.

The smallest achievable offset span is the maximum of zero, max(l_i−Z_i)−min(h_i−Z_i), and all a−z or z−b. To see sufficiency, put every selected offset into [q,q+w] with q=min(h_i−Z_i) and w this maximum. Each possible new shortest-path cycle through q is covered by a directed pair inequality or the host-origin term. The largest span is the maximum of zero and min(b,h_j−l_i)−z or z−max(a,l_j−h_i) over the selected pairs. Reconstruct and verify full histories for both extrema. No actual phase tie is supplied.

With an exact first selected time at k, the worst remaining width at a later i over possible *common* calibrated first times is min(h_i−l_i,b−a), now using ΔS from k. The first time min(h_k,l_i−a) attains it. The clamp is necessary when the raw choice exceeds h_k. Reconstruct two complete paths sharing the same first instant for a maximum-width example per epoch. At width ≥50 µs a strict ±25 µs guarantee fails for at least one possible first calibration value. This does not say that every first value fails.

Separately test a hypothetical independent tie at the first selected observation and optional refresh at the next selected Q after 5, 10 or 20 s. For the same event use its independent uncertainty. At a later event add ΔS + 1,000,038 ps of transfer uncertainty, including a difference bin. Count strict ±25 µs support for the *sample position* under simultaneity. The exposure fractions describe selected sample opportunities, never continuous time accuracy. For local differences intersect the host and SoC elapsed ranges and subtract the midpoint difference. Take both extremes, the declared hash-split control and the [exploratory horizon and slope controls](STABILITY-B14.14A.md). Bounds on individual pairs may not be jointly attained. No regression coefficient is a causal estimate.

## Reproduction

Run offline from `research/utc_quorum` with Python 3.11+, an existing local output directory and fresh filenames. The historical command requires the same trusted Windows developer environment, C++17 compiler, complete Git history and [five private folders](CORRECTIONS-B14.13A.md#reproduction). An ordinary account is sufficient. No hardware requests are made.

```powershell
python -B -W error -m unittest tests.test_case_timeline tests.test_counter_worlds tests.test_placement_states tests.test_placement_range tests.test_short_protocol tests.test_forensic_study -q
python -B -m verification.forensic_study --simulate --output "$out/forensic-generated.json"
python -B -m verification.forensic_study --wht $repo --station $s1 $s2 $s3 $idle $load --output "$out/forensic-history.json"
```

Exit 0 means generated controls passed, 1 a numerical disagreement, 2 refusal or processing failure, 3 completed unqualified historical diagnostics. Check for a partial output after a failure. Remove only newly generated reports if needed. The native checker builds temporarily. There are no system changes to reverse.
