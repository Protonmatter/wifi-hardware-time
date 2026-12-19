# B14.18B • Which independent observation would help?

[Plan](EXPERIMENT-B14.18.md) · [Exploratory supplement](NOMINAL-B14.18B.md) · [Prior terminal-rate pair](TERMINAL-B14.17A.md) · [Implementation](../clock_observer/event_evidence18.py) · [Tests](../tests/test_event_evidence18.py)

This study asks two different questions. Can an observation distinguish a specific pair of possible histories? Can the consumer guarantee strict ±100 µs for every history still possible? The answer to the second requires a bound over **all** surviving alternatives. All numerical results here are conditional on the specified clocks and observations. No independent calibration or radio measurement was obtained.

## B1 • Distinguishing two possible histories

If the two histories predict scalar values separated by D, a measurement with closed error ±e distinguishes them for every outcome exactly when 2e < D. At equality the midpoint belongs to both intervals. A particular outcome may also exclude both histories. For the original narrow-prefix pair, the exclusive thresholds are 99.1499995 µs of absolute placement error or 50 ppm of instantaneous rate error. In the other 7,862 prefixes both rates at the event are nominal, so even exact rate alone cannot distinguish that pair.

Use the same [simultaneous observation model](JOINT-B14.12A.md) as before, with J=0, |rate error| ≤ 200 ppm, Lipschitz rate constant K=800 ppm/s and one-count closed bins. Keep each observed SoC value at its bin center. Check each event's QPC position against the original host bracket and require a strictly positive age at receipt. Each interval of ΔS counts must have duration in [1,000,037 ΔS, 1,000,039 ΔS] ps. Adding consecutive inequalities also proves every longer interval. A common TSF offset within every bin of a history preserves all increments. Integrate each linear segment as its duration times its mean endpoint speed, including the nominal speed. Check all knots and slopes before extending the last interval.

For a final triangular rate profile (0, b, 0), the profiles (0, b−r/2, r) and (0, b+r/2, −r) have the same integral. Keep the prescribed rate after the sample for the original r=50 case. For r=36 and r=11 use opposite ramps at K until saturation. In the r=11 case move every early-history TSF to 1 ps below the upper bin edge and every late-history TSF to 1 ps above the lower edge. All earlier events still have nominal rate. The 40 affected prefixes each admit these alternatives. Their minimum separations at receipt are approximately 200.245804, 200.003879 and 200.030974 µs respectively. Separation cannot decrease during these continuations. Thus an observation of 0 ±11 ppm eliminates the original ±50 pair and still leaves an incompatible pair at every exposed tick.

The replay is pointwise. For each query use all observations through the latest receipt. A construction may use the rest of the archive to find feasible earlier positions, then truncate before changing the final interval. Later observations place no constraint on the continuation, and are unavailable to the consumer. The pair may differ between queries. The denominator is the 80,922,360,524 exposed ticks of the five sessions, excluding unavailable time.

### What if the rate is known exactly at every delivered event?

The exploratory supplement keeps the wider translated pairs for the first 7,862 prefixes. In 39 more prefixes, move just the latest event of the later history forward another 0.8 µs beyond the 198.299999 µs translation. Check the changed host position, SoC duration and a fresh zero-end-rate triangle over the longer last interval. The earlier trajectory remains valid unchanged. The largest absolute peak and slope of those new triangles round upward to 89.817905 ppm and 182.552972 ppm/s. With the interior bin offsets and nominal continuation, the gap is 198.299999 + 0.8 + 0.999998 = **200.099997 µs**.

Only observation 204 of the exceptional 243-observation epoch remains. Both host extremes are attainable with a translation of exactly 198.3 µs. The extra 1 ps still places every earlier translated sample inside its bracket and before receipt. Assign each history its own fixed TSF bin edge. The zero-area terminal perturbations reach ±r without violating any earlier event rate. The outer bound in B2 is now attained by these histories, including the distinct ages and subsequent extreme ramps. This equality uses the specified closed bins.

The early and late ages at Q are a=0.0239917 s and b=0.0237934 s. For an instantaneous interval centered on nominal and r ≤50 ppm, both ramps are unsaturated at Q. The diameter there in µs is

~~~text
199.3 + r(a+b) + 400(a²+b²).
~~~

Equality to 200 occurs at r=12,165,448,951 / 2,389,255,000 ppm, about 5.09173318 ppm. Equality fails the strict test. The code verifies feasibility at that exact rational rate and at every listed rate. The 100 ns crossing counts start at Q and stop before the next receipt or expiration.

| Initial rate radius, ppm | Ticks strictly below 200 µs | Last passing width, µs | Next width, µs | With 1 ps interior margins |
|---:|---:|---:|---:|---:|
| 0 | 56,877 | 199.999996083796 | 200.000000816628 | 56,878 |
| 5 | 908 | 199.999997389028 | 200.000002226356 | 909 |
| 6, 11, 36, 50 | 0 | None | Already ≥200 at Q | 0 |

The interior sensitivity reduces the lifetime of the *exclusion proof* by one tick in the first two rows. It shrinks the later placement by 1 ps and leaves 1 ps inside each TSF edge. A narrower pair alone cannot certify that extra tick. The separate conservative whole-microsecond guard requires width <199 µs and passes zero ticks here. The nominal-rate closed-bin result excludes the guarantee on 80,922,303,647 exposed ticks. The remaining 56,877 ticks cover 5.6877 ms at one observation under these assumptions.

## B2 • Certifying a fresh independently placed event

Require the actual event and generation, physical reference plane, timestamp mapping, measurement error, calibration lifetime and a bound on delivery plus validation. Include any common calibration bias once in the placement interval. A repeated measurement of the same biased source cannot eliminate the bias. The rate must describe the base frequency at the same instant. A step belongs to the separate J allowance.

For a closed calibrated event interval [l,h] and query q ≥ h, write a=q−l, b=q−h in seconds. Let [u,v] be the measured rate-error interval in ppm. Define the upper excess I in µs by

~~~text
s = min(t, (200−r)/800)
I(r,t) = r s + 400 s² + 200(t−s)
width = 10⁶(h−l) + 1 + 2J + I(v,a) + I(−u,b).
~~~

The earliest event maximizes forward travel. The latest minimizes it because the clock speed stays positive. The upper trajectory starts at the top of the TSF bin, and the lower starts at the bottom. Each admits one phase allowance. The functions compare both exact endpoints computed with scaled integer areas against an independent piecewise integration, including at saturation and next to each threshold. The upper rate never falls below the lower rate, so a monotone crossing search is sufficient. A nonzero rate center matters. For example shifting [−10,10] to [10,30] ppm at ±25 µs placement and 23 ms center age adds 1 ns to the width.

The 96 generated budgets use six placement half-widths, eight rate radii and two phase allowances. Each starts testing at h. Ages are measured from the **bracket center** in 100 ns ticks. A value of −1 means no usable tick. The maximum spacing charges the old answer through the handoff tick by subtracting 230,000 ticks for delivery and validation. Divide by two and round down to accommodate one missed event. Guarded columns separately reserve 0.5 µs on each side. These are hypothetical design budgets. No cadence changes follow.

### Measuring frequency over a finite interval

A backward difference over exactly known duration d seconds supplies an average. With endpoint phase errors bounded by p µs each, net phase allowance J and total difference-bin uncertainty B µs, one conservative radius about that average is

~~~text
(2p + J + B)/d + Kd/2 ppm.
~~~

The slew term integrates the maximum departure from the final rate. Include any additional meter error, uncertain baseline duration or physical offset between the end of the measurement and the event separately. Common offsets cancel only when demonstrably shared. Do not count an error in both p and B. For J=B=0 the optimum over d is 2√(pK) ppm. To beat the narrow observation's critical radius using this rule and a reading centered on nominal, p must be below about 8.101796 ns. The limiting baseline is about 6.364666 ms. With B=1 µs alone the best bound from this formula is 40 ppm at 50 ms. Different observations or stronger physics require a new calculation.

## Reproduction

From `research/utc_quorum` with Python 3.11+ and the repository dependencies, run the synthetic checks without opening a socket or reading hardware.

~~~powershell
python -B -W error -m unittest tests.test_event_evidence18 tests.test_slew_limits tests.test_recent_anchors -q
~~~

The pure `controls()` result contains the generated budgets. `session(rows)` consumes the verified historical windows and refuses unsatisfied witness premises. The tests include a generated three-window example, disjoint epochs, unattainable placements, malformed rates, exact equality, asymmetric endpoints, saturation and an independent overshoot formula for all 96 cutoffs. Fractional fields use exact rational strings. No historical capture identifiers or absolute QPC values are returned. No runtime policy, acquisition authorization or qualification changes.
