# B14.15A • Event intervals, timing budgets and reproduction

[Primary plan](EXPERIMENT-B14.15A.md) · [Exploratory tests](DEADLINE-B14.15A.md) · [Results](FINDINGS-B14.15A.md) · [Source audit](PRODUCER-B14.15A.md)

## What is assumed

For each observation let T be the TSF word, X its physical sample time, S the reported SoC count, L the submission mark, H the tick after report logging, and Z=(L+H)/2. All physical reads are conditionally inside [L,H]. Completion alone cannot establish this. At Q, all required original receipt marks are available before validation. As in [B14.14A](FORENSICS-B14.14A.md), the selected group satisfies 225 < H−L ≤275 µs and observed completion at or after H.

Assume one unbroken SoC clock, mapping a continuous counter coordinate z to host time g(z). Every increment of g is between A=1,000,037 and B=1,000,039 host ps per unit. These are assumed bounds over the relevant intervals. The archive cannot independently calibrate them. One host tick is 100,000 ps. Arithmetic uses integers. Endpoints are outward, count bins closed. A qualified result would require externally established timer identity, mapping, order, rate and calibration. None is inferred from the fit.

## A2 • Keep the count bin coupled to the reported word

If T was physically acquired between fresh S1 and S2 samples with observed spread at most d, the possible S coordinate of X is one of the following.

| Relation of the reported S to the bracket | [l,h] |
|---|---|
| Simultaneous with T | [S,S+1] |
| First | [S,S+d+1] |
| Last | [S−d,S+1] |
| Either endpoint, independently each time | [S−d,S+d+1] |

Use [S1,S2+1] if both counts are actually known. If the reported S is unrelated to either endpoint, this benefit disappears. Zero observed spread still permits a full bin. A maximum duration for d counts is (d+1)B. For disjoint coordinates i before j, the [elapsed interval](../clock_observer/ordered_edges.py) is

```text
D = [A(l_j−h_i), B(h_j−l_i)]
D_host = [L_j−H_i, H_j−L_i]
R = intersection(D, D_host) − (Z_j−Z_i)
```

R bounds the *change* of X−Z. Its two sides have different signs and may have different magnitudes. Reject an empty intersection. Support means R is contained in [−50,50] µs, exclusion means R is disjoint, and partial overlap is undecided. This does not certify ±25 µs absolute placement.

For independent time skew instead, first form the simultaneous count-difference interval. Add the interval for (X_j−time(S_j))−(X_i−time(S_i)). A common unknown fixed skew cancels. If each gap lies in [0,G], use [−G,G]. For a gap in [−G,G] use [−2G,2G]. Here G=(d+1)B. A shared count endpoint restricts the possible skew and counter rounding jointly, whereas a free time gap is independent of both bins.

For a sequence of actual triples, g(S1+1) must reach L and g(S2) cannot exceed H. Each prior record therefore imposes two bounds on later brackets. Store the largest L−A(S1+1) and smallest H−B·S2 for the entire prefix. Check each new S2 against its H and each S1+1 against its L. Check the internal minimum aperture too. Checking only neighbors can admit an impossible sequence. The generated gate exercises these restrictions. The historical budgets validate the corresponding single S constraints, with a reset per epoch. They cannot check the missing second reading.

## A3 • Independent phase

A tie to X_i of [u,v] gives the candidate [u+D_low,v+D_high] at X_j. Intersect with the independent host bracket and reject an empty result. A tie to the S read starts from [S_i,S_i+1]. When transferring at that same record use the direction and gap directly. For a one-sided spread G the optimal center shifts by G/2. The radius contribution is then G/2, or G if the sign is unknown. A radius about the exact midpoint satisfies strict ±25 µs only if width <50 µs. A reported integer estimate must satisfy *both* strict tail tests at its own position.

For two opposing edges, let h_a be a lower bound on host emission before a device stamps count a. Let h_b bound host receipt after a device stamps count b. Require the same identified clock, b>a, both association proofs, validation and bounded reference-plane delays. Then h_b−h_a ≥ A(b−a−1). For a later target [l,h] with l≥b+1,

```text
earliest ≥ h_a + A(l−a−1)
latest   ≤ h_b + B(h−b)
```

The first packet's own receipt is another upper bound. Intersect its propagated constraint and require both target S reads to fit as well. This is valid for different physical edges and time-varying rate in the band. It places no reliance on a minimum observed host delay or symmetry. A wide result cannot disqualify a better reference. Neither an earlier receipt nor a new echo makes a cached word fresh. A packet calibrated by the same unknown delay as the word cannot remove that bias.

The closure control uses 100 counts between two aligned edges at 1,000,038 ps/count and total path delay 200 µs. Swapping 30 and 170 µs path delays preserves the observed host endpoints and the words. The true phase at coordinate 300 changes by 140 µs. Applying the two inequalities including bin and rate uncertainty gives width 201.000337 µs in this example. A second control has a separate generated target bracket. The reported 6 µs width there is clipped by that target's host window. It is not evidence of a 6 µs physical tie.

## A4 • Causal opportunity and age

[The transfer evaluator](../clock_observer/ordered_transfer.py) uses no future fit. Its archived prefix calculation takes selected targets and all preceding timely host windows in that epoch within five seconds of Q. Each interval transferred to the target intersects the surviving interval. This is an optimistic conditional placement calculation, separate from a received calibration.

The calibration scenarios supply only a hypothetical width. They do not invent reference positions. At a T calibration use its declared radius. Otherwise add half the elapsed interval width rounded upward to whole ps. The hypothetical estimate is recentered. Reject upper elapsed times beyond five seconds. Refuse credit before Q plus validation. A tie scheduled at the first eligible Q and refreshed by Q after four or five seconds survives for five seconds from its own L only. A missing or too-late scheduled tie prevents transfer until the next refresh. Each observation stops at the earliest of its next receipt or revocation, L+3 s, calibration expiry or sampler end. Never extend a previous estimate to cover a validation interval. Epoch changes reset the model. All original lifetime ticks remain in the denominator.

For time with a recent observation placed within strict ±25 µs count the entire remaining valid sample interval if its placement radius p passes. This metric describes a previous event. For illustrative current TSF use, budget p + 0.5 µs bin + 25 µs jump + 200 ppm since L independently of that placement screen. At each 100 ns tick the drift allowance grows by 20 ps. The first failing tick for M=100 or 250 µs is

```text
L + max(0, ceil((M_ps − p_ps − 25,500,000) / 20)).
```

Stop before that tick. The limit is for this single-sample budget. Publication rounding, unmodeled faults and actual application use require their own tests.

The exploratory [follow-up](DEADLINE-B14.15A.md) computes the last constant validation lag giving 200 × credited ticks ≥199 × total ticks. Longer validation can only remove time under this fixed Q schedule. Bisection checks the last passing and first failing tick. The ideal sensitivity sets placement and validation costs to zero. Even at the latest possible sample time H, the ±100 µs budget lasts only 372.5 ms before accounting for receipt. The host-only age filter H_j−L_i ≤5 s is separate from the Q-based pairing and the S-derived upper elapsed test.

## Reproduction

Use Python 3.11+ in `research/utc_quorum`. Use an ordinary account and a fresh existing local output directory. All output filenames must be unused. The generated mode uses no original inputs. The native marker test uses a C++17 compiler when available.

```powershell
python -B -W error -m unittest tests.test_ordered_edges tests.test_ordered_transfer tests.test_ordered_study tests.test_producer_audit -q
python -B -W error -m verification.ordered_study --simulate --output "$out/ordered-generated.json"
```

Historical commands require the trusted Windows MSVC developer environment, complete Git history and the [five original folders](CORRECTIONS-B14.13A.md#reproduction). For the independent [file audit](CLOCKS-B14.8A.md#offline-runbook), use the reviewed driver file with its adjacent catalog, the separate archived copy, and the original primary, mirror and bound roots. Do not substitute a new device or package. The station and ETL modes are independent.

```powershell
python -B -W error -m verification.ordered_study --wht $repo --station $short1 $short2 $short3 $idle $loaded --output "$out/ordered-history.json"
python -B -W error -m verification.clock_archive --driver $driver --catalog-copy $catalog --roots $primary $mirror $bound --output "$out/archive.json"
python -B -W error -m verification.producer_audit --audit "$out/archive.json" --driver $driver --catalog-copy $catalog --roots $primary $mirror $bound --output "$out/producer.json"
```

Check each exit. 0 completes generated controls, 1 reports an internal disagreement, 2 refuses evidence or signals a processing error, and 3 completes an unqualified historical analysis. The two readers build temporary native workers. Keep local outputs private. Inspect any interrupted file before removing only the newly generated outputs. No device, service, clock or system configuration needs restoration.
