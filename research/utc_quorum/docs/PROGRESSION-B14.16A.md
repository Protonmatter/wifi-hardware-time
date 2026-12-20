# B14.16A • Progression and conditional holdover

[Results](FINDINGS-B14.16A.md) · [Common protocol](EXPERIMENT-B14.16.md) · [Rate blocks](BETWEEN-B14.16A.md) · [Witness relaxation](VERTICES-B14.16A.md) · [UDP evidence](FINDINGS-B14.16B.md)

## What is being tested

The [study](../verification/progression_study.py) first reproduces the exact B14.15A reports. It requires the five original sessions and prior receipt, native and ledger checks. It then reconstructs the join, verifies the cohort and confirms the previous ideal and tied 100 and 250 µs results. It never reads the B4 packet results. The counter words, their physical sample time and the time of availability are distinct.

Use host ticks at 10 MHz. L is submission, H is one tick after the report log and Q is the last required controller or diagnostic receipt. A window stops at the next receipt including a revocation, L + 3 s or sampler end, whichever comes first. An expiry or revocation resets the fit. A skip is still in the denominator. The start and end of each original sampler bound the full-time denominator. All sample instants are assumed inside their host windows.

## A1 • Pairwise constraints

Let r be the absolute rate allowance in ppm about nominal station time. Let J be the maximum difference between additive corrections over **any** interval within an epoch. A difference of reported TSF words D allows [D−1,D+1] µs after quantization. The rate and J constraint on a physical interval of length t µs is

```text
(1−r/10⁶)t − J ≤ actual TSF difference ≤ (1+r/10⁶)t + J
```

For the pair i,j the host elapsed range in ps is [(L_j−H_i)·100000,(H_j−L_i)·100000]. Let s be the reported SoC difference. The assumed narrow band is A=1,000,037 and B=1,000,039 ps/count. Intersect the host elapsed range with one of the following.

| Model key | Additional elapsed range in ps |
|---|---|
| host | None. Retain input ordering and epochs. |
| simultaneous | [A(s−1), B(s+1)] |
| either3 | [A(s−7), B(s+7)] |
| skew10 | [A(s−1)−20,000,000, B(s+1)+20,000,000] |

The third row uses the [three-count endpoint assumption](ORDERED-B14.15A.md) and relaxes the individual endpoint constraints. The fourth permits independent signed skew at each observation. The narrow conversion and physical sample semantics have no independent calibration.

For final elapsed bounds [a,b] in ps, the minimum necessary J, in units of 10⁻¹² µs, is

```text
max(0, (D−1)·10¹² − b(10⁶+r), a(10⁶−r) − (D+1)·10¹²).
```

[progression.py](../clock_observer/progression.py) evaluates this over every within-epoch pair. The tighter upper time is a minimum, so the rising residual is a maximum of host and counter residuals. The falling residual likewise splits over the two lower time bounds. Each term is a function of i plus a function of j. For each new j, binary searches on the ordered L and H arrays partition prior indices into guaranteed long (≥60 s), middle, short (≤2 s) and two boundary regions. Monotone queues retain each maximum. The code verifies total population and every positive maximum by direct substitution. Witnesses are [epoch, earlier ordinal, later ordinal], all one-based within the session and epoch.

## Joint feasibility and causal challenges

Pairwise intersections alone need not agree on a common clock history. The three-point test has host windows [10,12], [113,115], [213,216] µs, T=(0,100,200), S=(0,100,202), exact 1 µs/count and zero drift and J. Each pair is possible separately. The first two durations are forced to 101 µs, the last to 201 µs. The implied 202 µs violates the last constraint.

Use the [compressed difference graph](JOINT-B14.12A.md) with TSF slack 1+J and the corresponding S slack or skew. An independent S path with an effectively unbounded slack implements the host-only sensitivity. In the either-endpoint case the outer coordinate interval has width seven. The branch with variable skew retains separate physical times. Integral arithmetic scales both rate denominators exactly. A joint failure latches for the epoch. For fixed r begin at the pair bound rounded up to whole µs. If infeasible, double the additional allowance to bracket a pass and bisect. For J=0 or 25, search the first passing whole ppm up to 200. The [dense reference tests](../tests/test_progression.py) use rational all-pairs closure on small fixtures. These are fits of the constraints. They establish neither a particular physical cause nor a calibrated rate.

At the first Q at or beyond each hour's midpoint, freeze J fitted on the earlier Q prefix for each r and model. Before using T_j compare the next increment bin with the allowed interval from the last eligible observation. Report a host-only check and a second diagnosis using the new S. The latter is available only with that sample. The increment is contained, partial (including external contact) or disjoint. Then ingest the pair and check the whole history. A new epoch requires a warm-up. A failure retains the contradicting target and counts subsequent observations as withheld until reset. No earlier observation gains time from the target. This is retrospective reuse of known sessions.

## A2 • What the data cannot identify

If the additive correction has bounded total variation, it must spend at least the sum of pairwise necessities over any sequence of intervals with disjoint interiors. Let V_j be the greatest such lower bound up to j. Take the maximum of V_(j−1) and every V_i + need(i,j) for i<j. Each running earlier-end term now includes V_i. Add independent lower bounds over epochs. Total variation can exceed the range J. Neither quantity counts jumps.

The [midpoint test](../clock_observer/station_holdover.py) uses one [verified continuous center trajectory](CORRECTIONS-B14.13A.md) per epoch, preserving every actual reported word and interval. At fixed endpoints with duration t and TSF increment D in µs, the greatest separation between two feasible midpoint values for ±200 ppm is

```text
W = 0.0002 t − |D−t|.
```

The two linear half-gap increments are (D±W)/2 in opposite orders. Verify both rates. A separate additive correction taking values 0 and +25 in one history, 0 and −25 in the other, contributes a further 50 µs separation at the midpoint. It returns to zero at the samples. This allows phase changes under the stated discrepancy model, not a guarantee of monotonicity within the gap. At separation ≥200 µs no estimate at that midpoint can guarantee strict ±100 µs across those two histories. A constructed ambiguity is not an observation of the motion.

## A3 • Independent frames

[packet_reference.py](../clock_observer/packet_reference.py) tests two distinct generated frames with independent transmit timestamps expressed in host time intervals, signed path and insertion corrections, coherent link, bank, generation, source and availability proofs. Subtract interval endpoints in opposite directions and test the entire local receive TSF difference bin. A disjoint result falsifies at least one premise. The earlier peer reference, propagation variation, timestamp insertion plane and local latch all require their own bounds. A peer timestamp alone, a QPC software mark or a NIC counter of unknown provenance cannot serve this role.

## A4 • Sample age and the clock at use

- **Host** uses the submission/report bracket radius, immediate Q availability and age from L.
- **Tie** uses the previous all-timely hypothetical calibration. Assume an independent ±5 µs T reference every four seconds by Q, either endpoint within three counts, five-second lifetime from anchor L, upper physical transfer limit five seconds and 1 ms validation. Use the [original calibration calculation](ORDERED-B14.15A.md). This comparison fixes the placement budget across rate sensitivities. It supplies no new phase measurement.
- **Ideal** gives each record perfect placement and immediate validation at Q. Charge age from H, the latest permitted sample, as an optimistic limit. Keep revocations and expiry.

For each interval and target M, count integer QPC ticks satisfying p+0.5+J+r·age/10⁶ < M with all terms in µs. Age advances by 100 ns per tick. At positive rate the first failing tick is the ceiling of the remaining margin divided by drift per tick, measured from the chosen age origin. At zero rate the margin alone decides. Count equality as refusal. No application rounding is assumed. Greater precision targets and clock publication require separate tests. The generated cadence table gives the time left after one or two periods measured from this age origin. It excludes serial service constraints, actual delivery jitter and the three-second observation stop, which still apply. It changes no polling cadence.

The [block test](BETWEEN-B14.16A.md) charges the lowest rate and the lowest necessary J within each rate block. The stronger [vertex calculation](../clock_observer/rate_vertices.py) retains the two lines for every positive group witness on the grid. Each necessary line is J≥N−Dr with D>0. Add the zero line. At r=0 and at the feasible nonnegative intersections of the upper envelope evaluate the price J+r·age. Between corners the price is linear. Beyond the last corner it cannot decrease. For a given observation each corner contributes a strict time prefix. Their union is the longest prefix. Allowing different favorable corners at different observations can only enlarge support. The resulting ceiling applies to any one fixed compatible law for that whole session under this budget. A failure excludes the target for that scope. A pass is inconclusive. No implementable online decision uses those future constraints.

## Reproduction

From `research/utc_quorum` with Python 3.11+, use new filenames in an existing local folder. The generated mode needs no original data. Full replay requires a trusted Windows C++17 developer shell, full Git repository and the [five prior folders](ORDERED-B14.15A.md#reproduction).

```powershell
python -B -W error -m unittest tests.test_progression tests.test_station_holdover tests.test_rate_vertices tests.test_packet_reference tests.test_progression_study -q
python -B -W error -m verification.progression_study --simulate --output "$out/progression-demo.json"
python -B -W error -m verification.progression_study --wht $repo --station $short1 $short2 $short3 $idle $loaded --output "$out/progression-history.json"
```

Exit 0 completes generated checks, 1 signals an internal disagreement, 2 refuses evidence or reports a processing failure and 3 completes an unqualified historical replay. No adapter access. Inspect interrupted outputs and remove only newly generated files if needed. Prior code and measurement policy are unchanged. [Independent Windows work](FINDINGS-B14.16B.md) is a different experiment.
