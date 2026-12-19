# B14.12A • Two counters on one host timeline

[Plan](EXPERIMENT-B14.12A.md) · [Challenge](CHALLENGE-B14.12A.md) · [Retrospective supplement](RETROSPECTIVE-B14.12A.md) · [Results](FINDINGS-B14.12A.md) · [Design decision](DIRECTION-B14.12A.md)

## What enters each query

The [study](../verification/joint_study.py) first reproduces the byte-pinned [B14.11A station report](AVAILABILITY-B14.11A.md). This includes the pinned upstream admission, original five session digests, loss and timing checks, C++17 stage comparison and independent schedule audit. It then verifies the controller and observer inputs again, matches the two receipt streams, and forms the pairs without schedule labels. The extra report groups remain excluded by the existing receipt test. That test cannot prove ownership.

Let x and y be physical times on the QPC axis, one each for the station TSF and the SoC field. Assume both are in the same [L, U+1] window, where L is the recorded submission tick and U the original report log tick. Constrain y−x to the tested signed range, or omit that link. The upper tick is included once. The model depends on a stable clock generation, correct interface, actual capture within the window, no unobserved loss and valid words. None is established by feasibility.

The pair becomes usable at Q = max(controller receipt, last diagnostic receipt, U+1). This is an optimistic boundary before application validation. Revoke a late result only at its own Q. Expire at L+3 seconds, with the exact cutoff excluded. A gap through expiration clears history. This yields 18 epochs, distinct from the earlier 16 segments split by missing sequence numbers or inter-submission gaps. No new observation is generated for skipped slots. The one-second sensitivity changes expiration. The lower-cadence sensitivity omits every second timely pair in session order and preserves every explicit revocation. A contradiction invalidates the entire scenario. The [replay](../clock_observer/joint_replay.py) suppresses its coverage and reports the first conflicting timely ordinal.

## Exact pair constraints

Counter words C represent inclusive bins [C,C+1]. Denote the minimum and maximum host durations per word by a,b. For TSF these are 10¹²/(10⁶+r) and 10¹²/(10⁶−r) ps per µs, where r is the numerical ppm allowance. For SoC use 1,000,037 and 1,000,039 ps per count in the narrow sensitivity. No fitted affine slope or phase is carried in. A change of the SoC law changes the assumptions.

For every i < j in one epoch require

```text
a(Cj − Ci − δ) ≤ tj − ti ≤ b(Cj − Ci + δ).
```

Use δ=26 for TSF (a difference bin and one 25 µs allowance), and δ=1 for SoC. The 25 µs applies across **any** interval. Paying it separately at every hop would permit cumulative steps that violate the long interval. A simple counterexample uses unit rate and words 0, 10, 20 at host times 0, 11, 22. Each adjacent pair passes with a difference bin. The first and last cannot both be correct.

For the TSF premise with additive discrepancy J, consider a continuous auxiliary clock with values in [C−J,C+1] at the observed instants and with progression bounded by the two rates. At fixed times forward interval propagation intersects each widened bin with the preceding reachable interval advanced by the lower and upper rates. Expanding that recurrence yields exactly the all-pair tests above. For a compatible auxiliary clock, choose the true value in the original bin within [auxiliary,auxiliary+J]. An additive term in [0,J] enforces the pairwise limit everywhere. The construction assumes no further monotonicity, offset-update or total-variation constraint on this term. It does not identify a physical step. With J=0 the same argument works for SoC. Use the resulting outer endpoints for sufficient coverage. At a coincident query and measurement do not treat an independent jump there as physically established.

## Constant-size exact elimination

The [integer solver](../clock_observer/joint_fit.py) keeps four quantities, E and F for each counter, and the host origin. For a fixed history,

```text
E = max_i (ti − a Ci)           F = min_i (ti − b Ci)
E_old + a(Cnew−δ) ≤ tnew ≤ F_old + b(Cnew+δ)
E_new ≥ E_old, tnew−a Cnew     F_new ≤ F_old, tnew−b Cnew.
```

The last line encodes each inequality separately. Slack in E or F only restricts future choices, so the extremal equalities remain attainable. For a directed edge from u to v with cost w, the constraint is v−u ≤ w. The old constraints can be entered only at E or the origin and exited only at F or the origin. Keep the nine shortest distances between these port sets. Add the two new instants and their bracket and skew constraints. Eliminate them by two shortest-path steps, checking negative cycles before retaining the next nine distances. Paths through the old origin are included in the old distances. A contradiction latches. A new epoch creates a new fit. Storage for these constraints is constant. The offline report separately retains the input and aggregate tables.

Let q be a query at or after receipt. Use host time in common units. Projection in TSF units is

```text
lower = (q − max F_T) / b_T − J
upper = (q − min E_T) / a_T + 1 + J
max F_T = distance(0,F_T)       min E_T = −distance(E_T,0).
```

The host-only results are checked against the prior current-time report, including all count variants and the two minimum widths. The strongly coupled case has another independent check. In these recordings, each of the 7,884 consecutive within-epoch SoC duration intervals, including bin slack, lies inside the no-jump TSF duration interval for bin centers at 200 ppm. Consequently transferring the previous host windows by SoC alone and projecting the latest TSF reproduces both endpoints. The code requires this data-dependent prerequisite and checks both ends of all spans in both models. This simplification need not transfer to a different archive.

## What is ruled out

Use a second feasible set with both true words fixed at their bin centers, no jump and δ=0. These are physical-time histories conditional on the stipulated clocks. Interpolate each pair with a permitted constant rate and continue the last segment with the slow or fast rate. The most recent instants are attained at the two extremal solutions of the difference constraints. Half the resulting separation is a lower bound on worst-case error for any estimator with only the stated information. For the strict target M, separation ≥2M excludes a guarantee. This proof works separately per available prefix. The two histories can change with that prefix. If the inner set disappears, record the lost witness. A sufficient radius ≥M alone proves nothing about impossibility.

Report full-lifetime midpoint, rounded whole-µs and uniform half-unit guard counts. Endpoints use integer picoseconds scaled by a common denominator, including noninteger ppm conversions to duration. Each tick adds twice the rate error to the width. Count the initial strictly supported ticks directly. In the remaining one-unit strip sum the integer points strictly between upper−M and lower+M by signed Euclidean floor sums as in [B14.11A](AVAILABILITY-B14.11A.md). Longest miss is computed for the midpoint over [session start, session end), including startup, revocation, gaps and tail. Minima in the JSON are widths in ps rounded up for the outer test and down for witnesses. Only displayed summaries use decimal rounding.

## Independent challenges

The [transfer and sensitivity tests](../clock_observer/joint_challenge.py) are separate from the estimator. A monotone queue retains the strongest previous lower and upper constraints in each trailing Q interval. At the newest position j intersect its own host window with the propagated windows [Li+a(ΔC−δ), Hi+b(ΔC+δ)]. H is the tick following the log. Count widths on arrivals, with percentile rank rounded upward. Negative controls impose the narrow SoC law on TSF. An empty latest window contradicts that hypothesis. A nonempty latest window is only a necessary check.

For each trailing forecast the predicted rate is ΔT/ΔS divided by 1.000038 from the earlier pair through the preceding pair. At the next arrival compare that fixed number with [(ΔT−26)10⁶/((ΔS+1)1000039), (ΔT+26)10⁶/((ΔS−1)1000037)]. Accumulate the distance to that interval rounded up in ppb. This is a necessary one-step perturbation at zero skew. Zero means the test cannot reject the center. It says nothing about the physical prediction error. Half-session fits instead test all pair inequalities within each epoch. Their retrospective minima are never used to narrow the main estimate.

For a single altered SoC word, immediate screening copies the preceding state before the altered pair. The [exploratory backward pass](RETROSPECTIVE-B14.12A.md) uses all observations in the epoch. At fixed centers and zero skew, an edge duration must satisfy both counter intervals. Propagate reachable instants in both directions. At each modified position intersect the original bracket with the propagated predecessor and successor ranges using the two altered edges. A nonempty intersection constructs a full compatible history in that subset. An empty one is inconclusive about the full model. No future constraint is used in the causal result.

## Reproduction

Use Python 3.11+ from `research/utc_quorum`. Use a normal account, an existing local output directory and new filenames. Generated checks require no radio, originals or C++ compiler. The private command requires a Windows MSVC developer shell and the same verified [five folders and full Git history](AVAILABILITY-B14.11A.md#offline-reproduction) as before. The C++ stage checker builds temporarily. Keep private inputs and outputs local.

```powershell
python -B -W error -m unittest tests.test_joint_fit tests.test_joint_replay -q
python -B -m verification.joint_study --simulate --output "$out/joint-generated.json"
python -B -m verification.joint_study --wht $repo --station $s1 $s2 $s3 $idle $load --output "$out/joint-history.json"
```

Exit 0 means generated controls passed, 1 a numerical cross-check failed, 2 an input, build or processing refusal, 3 unqualified historical diagnostics. On failure check for an incomplete new output. Roll back only the files generated for this run. No device, application or operating system state is changed.
