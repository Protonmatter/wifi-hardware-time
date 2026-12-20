# B14.21B • Can waiting resolve the station timestamp?

[Plan, B3.4](EXPERIMENT-B14.21.md) · [Previous rate construction](PHYSICAL-B14.20B.md) · [Pairwise phase law](JOINT-B14.12A.md) · [Model](../clock_observer/translation21.py) · [Replay](../verification/translation21.py) · [Tests](../tests/test_translation21.py)

**Even a reader given the whole epoch cannot certify the strict 199 µs width guard on the original inputs.** Two candidate clocks give the same archived words, host brackets and receipts at every observation. Their readings at a common target differ throughout that epoch. The construction works independently of reporting delay. It does not estimate the actual error.

| Pair of histories | Guaranteed separation at any supported instant | What fails |
|---|---:|---|
| Fixed 198.29 µs translation, TSF bin positions .99 and .01, no phase correction | 199.230342 to 199.309658 µs | Strict width below 199 µs. This pair alone leaves a 200 µs interval possible. |
| Same translation, both TSF bin positions .5, pairwise phase range 25 µs | 223.250342 to 248.329658 µs | Even an unrounded ±100 µs estimate cannot cover both. |

These bounds enclose the difference of the specified pair. The upper ends do not bound the full set of possible clocks. The 199 µs rule reserves a separate half microsecond on each side for rounding. Its failure alone does not exclude every integer-valued estimate.

## Reconstruct a complete epoch

The archive reader verifies the prior report digests, original five session manifests and native receipt joins. It reconstructs the 7,906 requests, 7,902 timely pairs and four revocations. The pinned roster includes 194 skipped slots and 14 unassigned groups. They supply no observations.

For each epoch place simultaneous TSF and SoC observations inside their own [L,H] host brackets. Assume a common fractional position for every SoC word and 1,000,037–1,000,039 host ps per SoC count. Advance the previous reachable interval by these two rates times the observed count increment and intersect with the next bracket. Reducing every H by a common shift reduces every propagated upper end by that shift while leaving the lower ends unchanged. Thus the minimum propagated width, less 1 ps to stay strictly below H, is a feasible rigid translation. Backtrack one trajectory and check both extremes and every increment. The smallest such shift was **198.299999 µs**.

For the continuous base rate use the [B14.20B assumptions](PHYSICAL-B14.20B.md) of ±200 ppm around nominal and at most 800 ppm/s rate change. Alternate the endpoint errors between +71 and −71 ppm. For each gap of d seconds, construct a ramp to the positive cap, a plateau and a ramp to the required final rate. Reflect the construction with inverted starting sign to get the lower path. Both ramps fit when d ≥ 0.5 s. The upper and lower excess areas in µs are

~~~text
±(200d − (200² + 71²)/800).
~~~

Mix the paths to reproduce the actual TSF increment. The independent replay integrates each linear segment using its initial rate and slope, then checks the integral, endpoints, cap and slew. Both starting signs passed all 7,884 gaps. The smallest slack was 0.0362477736 µs. For translation, copy **the same** trajectory into the later world. Opposite signs between worlds would invalidate the simple separation formula. Continue the final rate only to that epoch's end.

## Separate the guard from the unrounded target

Let F be the earlier base in µs with value equal to each observed TSF word at its own sampling time. For δ = 198.29 µs the readings without phase correction are F(t)+.99 and F(t−δ)+.01. Both stay in their respective bins at their own observations. Their difference is between 0.9998δ+.98 and 1.0002δ+.98 µs. Every supported target is at least as late as the first shifted sample.

As a separate sensitivity use the full available translation of each epoch instead of fixing δ. The lower bound then exceeds 200 µs in 17 of 18 epochs, covering 78,503,923,052 supported ticks. The exception is the loaded hour's second epoch with 243 observations and 2,430,545,001 supported ticks. This particular zero-correction construction leaves the unrounded guarantee unresolved there.

## A stronger pair under bounded phase variation

Keep the two base trajectories separated by 198.29 µs and give each the same .5 TSF bin position. In each world let z be distance in µs to its own nearest sample. Add the following correction to the early world and subtract it from the late world.

~~~text
h(z) = 25 min(1, z/40) µs
~~~

Each correction vanishes at all of its own samples. Its values stay in an interval of length 25 µs, so every within-world pairwise displacement is at most 25 µs. The two worlds' 40 µs neighborhoods never overlap. The verifier checks translation and neighboring event spacings. Consequently at least one magnitude is always 25 µs, even at a sample in the other world. The separation is between 0.9998δ+25 and 1.0002δ+50 µs. Any point estimate must miss one world by at least **111.625171 µs** at that target.

This construction is continuous and strictly increasing in total station time. The minimum speed ratio is at least 0.9998 − 25/40 = 0.3748. Only the underlying base obeys the ±200 ppm and 800 ppm/s limits. The correction can change much faster. The argument assumes a bound on displacement between any two instants, with no independent bound on total variation, correction speed or update cadence. It would need revision under stricter hardware laws. There is no evidence that these corrections occurred.

## Scope and replay

The five sessions contain 81,103,990,302 ticks. Support spans 80,934,468,053 ticks before deadline and availability checks. Count from the later of the first H and the preceding epoch's exclusive stop through this epoch's exclusive stop, excluding the stop itself. Clipping avoids double counting 153,482 ticks in the 146-request session when a late receipt starts a new epoch. Each epoch is a separate feasibility problem. No path crosses a reset, revocation or expiry. This is a limit on identifiable values, independent of the number of labels actually issued. A calibrated independent latch can remove this translation. These results establish no chipset limit, AP relationship or UTC qualification.

From `research/utc_quorum`, use fresh local output names in an existing directory. Generated controls need Python only. Historical replay requires the original five approved local folders, the pinned B14.17A and B14.18 reports and a Windows MSVC C++17 developer shell.

~~~powershell
python -B -W error -m unittest tests.test_translation21 tests.test_design20 -q
python -B -W error -m verification.translation21 --simulate --output "$out/translation-demo.json"
python -B -W error -m verification.translation21 --baseline $baseline --previous $previous --station @folders --output "$out/translation-history.json"
~~~

Exit 0 means generated controls passed, 1 a proof or roster disagreement, 2 a refused request, input or build, and 3 a completed unqualified historical report. Inspect `controls.contract`, `historical.totals` and `historical.sessions[].details[]` in schema `wht/translation21-v1`. The generated narrow bracket leaves only 19.999999 µs of translation. That removes this counterexample without proving an accuracy guarantee. No changes to settings or collection are required. Discard only the derived local reports to undo a replay.
