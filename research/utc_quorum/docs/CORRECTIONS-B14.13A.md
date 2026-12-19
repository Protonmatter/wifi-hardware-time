# B14.13A • Motion and past-event mathematics

[Prespecified plan](EXPERIMENT-B14.13A.md) · [Converse](CONVERSE-B14.13A.md) · [Two spacings](DECIMATION-B14.13A.md) · [Localization](LOCALIZATION-B14.13A.md) · [Results](FINDINGS-B14.13A.md) · [Physical comparison](REFERENCE-B14.13A.md)

## Inputs and inference boundary

The [file-only study](../verification/correction_study.py) requires the exact B14.12A report before scoring. It rechecks pinned request, reader and session files, the native staged comparison, controller join, input roster, support time and epoch counts. It never invokes a device. L is submission, H the tick after the report log, and Q the later of H, controller receipt and final diagnostic receipt. Use the [prior lifecycle](JOINT-B14.12A.md) with a three-second cutoff from submission. A late observation revokes only at Q. Separate every expiration and reset. An event must have the same source, timer bank and generation as its anchors. This is a hypothesis. No hardware record proves that linkage.

Use closed bins [T,T+1] and [S,S+1]. Work on a 10 MHz QPC axis with 100,000 ps per tick. SoC duration per count is bounded by A=1,000,037 and B=1,000,039 host ps. For a skew cap s, the signed quantity is SoC time minus TSF time at one pair. A constant skew cancels from elapsed time. Variable skew in [−s,s] allows a 2s change. No narrowing based on a learned SoC rate. Require one source and fresh reads inside [L,H]. The host-only sensitivity drops the SoC duration constraints.

## A1 • What can be reconstructed?

**Translation.** Fix both counter values at their bin centers and use simultaneous reads. Within each epoch all possible SoC center increments fall inside the continuous ±200 ppm TSF duration constraints. [The solver](../clock_observer/correction_motion.py) checks this prerequisite. Starting at the first host bracket, translate the previous reachable interval by [AΔS,BΔS] and intersect with the next host bracket. Search for two compatible histories which move every event in that epoch by the same c≥0. This is equivalent to shortening every upper host edge by c. Until failure, each reachable lower edge is unchanged and each upper edge drops by exactly c. Thus the minimum **prefix reachable width** is the largest such c. Reconstruct both paths backward and verify incompatibility one ps beyond the limit. This direct construction avoids assuming that a list of marginal widths automatically gives a joint solution.

**Continuous alternative.** For host interval d seconds and the observed TSF increment, let m=ΔT/d−10⁶ in ppm. On that interval construct a trapezoidal departure from nominal, beginning and ending at zero. Ramp for fraction α=min(½,1−|m|/200) at either end and use height m/(1−α). The integral is m·d, the absolute height is at most 200 ppm and the Lipschitz bound required is |m|/[α(1−α)d]. Require |m|<200. This constructs a continuous rate over the whole epoch. It need not minimize the derivative. Translate the same trajectory in host time to realize the other endpoint. A separate bounded transient correction within a gap can preserve every observed value.

A generated illustration adds 25 µs in one second as a step, an offset remap or a triangular frequency excursion peaking at 50 ppm. A second pair of opposite trajectories uses rates 0, +200, 0, −200, 0 ppm at successive quarter seconds and their negatives. The sampled endpoints and endpoint rates agree, while the midpoints differ by 100 µs. A separate 20 µs skew pulse also has a mapping-pulse explanation. This illustration exceeds the small-skew sensitivities and is not evidence of an actual read delay.

**Signed diagnostic.** Freeze a TSF/SoC secant ending at the last available pair, starting at the latest same-epoch Q at least 60 seconds before that. Only at the next receipt score ΔT−slope·ΔS. Mark an absolute residual above 72 counts when the upper elapsed limit is at most 1.03 s. This is a proposed screen. The 60 s is the training duration, not the forecast horizon. The B14.12A extra spread already allowed for bins, discrepancy and SoC conversion. It cannot be substituted for a measured step.

## A2 • A falsification filter

The base rate departure f in ppm has |f|≤R=200. The tested derivative bound K in ppm/s requires |f(t)−f(u)|≤K|t−u|. A separate phase term can vary within a total range J of 0 or 25 µs. It is never a fresh independent allowance accumulated at every sample.

For each earlier and newer anchor, intersect the host elapsed band with the SoC band [A(ΔS−1)−2s, B(ΔS+1)+2s] after converting all values to the same units. Given elapsed bounds d₋ and d₊ in seconds, enclose the underlying mean rate by

```text
m_low  = (ΔT−1−J) / d₊ − 10⁶
m_high = (ΔT+1+J) / d₋ − 10⁶.
```

Two adjacent true means can be separated by at most K(d₁+d₂)/2. This follows by averaging the Lipschitz inequality over both intervals. Divide the distance between their allowed intervals by the upper bound on midpoint separation to obtain a necessary lower bound on K. Count nonoverlapping conflicting triples by earliest finishing time. A count bounds the number of disjoint places where the combined assumptions fail. It cannot identify the failed premise.

At receipt freeze the endpoint band [l,u]. On the next pair, the new mean must intersect [l−Kd₊/2,u+Kd₊/2] clipped to ±R. Only after that test propagate the endpoint band by Kd₊ and intersect with each secant ending at the new anchor widened by K times half its own maximum duration. Use lookbacks of 1,2,4,8,16,32,64 increments confined to an epoch. The first failing timely ordinal ends scoring of that law. The later SoC value indexes the previous prediction during evaluation, never during prediction. Necessary interval checks ignore some cross-correlations. Survival cannot certify a global trajectory. All rates round outward to a millionth of a ppm. Search [0,4096] for the first surviving integer K. Larger K can only enlarge the bands by induction.

At fixed age h seconds, integrate min(R,u+Kt) from 0 to h for the upper departure in µs. For the lower limit negate the same integral starting at −l. The formula includes the exact time of saturation. For the illustrative ±25 µs independent placement reserve 25 µs plus 0.005 µs of rate growth across placement, 0.5 µs for the TSF bin and J. The remaining half-width must fit strictly inside 100 µs. If K increases, this test cannot gain support once the law has survived. Counts describe a fresh hypothetical tie at each origin. They do not assume those anchors are available before Q or remain valid through loss, revocation or actual consumption.

## Delayed S-only events

An event carrying a genuine S word between consecutive anchor words can be translated after receipt of both anchors. This is a *different service* from the current station clock, and depends on an independently identified event and its counter. No such events were collected. Let N=S_b−S_a, n=S_event−S_a and restrict the census to integer 1≤n<N. Require positive progress, one generation, simultaneous anchor readings and compatible endpoints. Put c₋=0.9998×1.000037 and c₊=1.0002×1.000039. The direct anchor check is

```text
c₋(N−1)−J−1 ≤ T_b−T_a ≤ c₊(N+1)+J+1.
```

The [translation calculation](../clock_observer/lag_events.py) uses exact integers at 10¹² units per µs. For J=25 the valid forward interval F and backward interval B are

```text
F = [T_a + c₋(n−1) − J, T_a + 1 + c₊(n+1) + J]
B = [T_b − c₊(N−n+1) − J, T_b + 1 − c₋(N−n−1) + J].
```

The forward radius is 26.5000380002 + 0.0002010076 n µs. The last sufficient distance at a strict 100 µs radius is 365,657 counts. Both anchors cover all interior words by proximity up to N=731,315. Count min(N−1,731,314) positions by proximity alone. The intersection width is the minimum of four differences between upper and lower endpoints. The two cross differences are constant in n. If either is strictly small enough, the entire gap passes. Empty cross-checks are never accepted. Count only within-epoch gaps. This denominator does not measure event traffic, wall time or the chance of receiving a future pair.

**Converse, exploratory.** For duration D on a reconstructed center path, place the event at t=Dn/N by linear SoC interpolation. With units of µs and r=0.0002, the reachable TSF separation from the two slopes through both anchor centers is

```text
min(2rt, 2r(D−t), rD−|ΔT−D|).
```

Both extremes are attainable with one slope before the event and one after it. Add +J in one world and −J in the other at the event via separate phase pulses that vanish at all anchors. The discrepancy in each world has range J, even across the other gaps. With no additional slew or monotonicity constraint the separation increases by 2J. If that reaches twice the target, no single answer can guarantee the strict radius for that word. These histories may vary by event. This calculation uses later data for a lower bound only. The residual between the constructive and sufficient sets remains undecided.

**Masked diagnostic.** On the already admitted population hide the middle TSF from interpolation while retaining its S word. The neighboring pairs span *two* gaps. Compare the linearly interpolated bin center with the masked center. Score the interval midpoint separately, including width and actual added delay to the next receipt. No membership or disposition is learned from this mask. The word already participated in screening. Shared observations and known recordings preclude a binomial confidence bound.

**Two-spacing and localization supplements.** Compare absolute errors at the same center from ±1 and ±2 neighbors using the actual S spacings. For each interpolation the two T bins contribute at most 1 µs in total and the true fractional position can shift by at most 1/ΔS. The ratio uses unrounded errors. See [selection](DECIMATION-B14.13A.md) for the thresholds. The separate [localization test](LOCALIZATION-B14.13A.md) intersects within-group slope constraints [(ΔT−1−spread)/(ΔS+1), (ΔT+1+spread)/(ΔS−1)] with [c₋,c₊]. Each group has a free intercept, with common slope across groups. An isolated offset and a lasting change impose different equal-intercept constraints. No clock switch is inferred.

## Reproduction

From `research/utc_quorum` use Python 3.11+ and an existing local folder with fresh destinations. Generated controls need neither archives nor a compiler. Historical reproduction uses the trusted Windows ARM64 MSVC developer shell, original Git history and [five private inputs](JOINT-B14.12A.md#reproduction). It reuses the earlier temporary C++ checker without starting a live observer. No elevation.

```powershell
python -B -W error -m unittest tests.test_correction_motion tests.test_lag_events tests.test_phase_reference -q
python -B -m verification.correction_study --simulate --output "$out/motion-generated.json"
python -B -m verification.correction_study --wht $repo --station $s1 $s2 $s3 $idle $load --output "$out/motion-history.json"
```

Exit 0 indicates generated success, 1 numerical disagreement, 2 input, toolchain or processing refusal, 3 unqualified historical diagnostics. Retain incomplete input and error evidence. Remove only new outputs after checking for partial files. No system rollback. No event publication, acquisition, AP or UTC qualification.
