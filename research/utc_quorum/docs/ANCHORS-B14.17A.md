# B14.17A • Causal estimator and limits from indistinguishable histories

19 December 2026 · [Results](FINDINGS-B14.17A.md) · [Common plan](EXPERIMENT-B14.17.md) · [Validation supplement](DEADLINE-B14.17A.md) · [Terminal-rate supplement](TERMINAL-B14.17A.md)

## Estimator

[anchor_study.py](../verification/anchor_study.py) verifies the original [progression](PROGRESSION-B14.16A.md) reports and reconstructs each join from the immutable archives. Keep report and completion identities, raw words, reset decisions and the first unavailable tick. Windows are half open. L is submission, H the first QPC tick after the report mark and Q the latest mandatory receipt. The host admits the physical event inside [L,H]. The exposure uses [Q+d,stop) where d is validation delay. Stop is bounded by the next Q, revocation, L+3 seconds and session end. An empty exposure contributes nothing. All ticks outside supported intervals remain in the denominator.

[recent_anchors.py](../clock_observer/recent_anchors.py) checks each prefix using the prior [joint constraints](JOINT-B14.12A.md) and [rate law](../clock_observer/progression.py). The SoC conversion is 1,000,037–1,000,039 ps/count, the TSF bin is 1 µs and the base speed ratio lies in [0.9998,1.0002]. The net phase difference between any two instants is bounded by J. The host, simultaneous, either-endpoint relaxation and signed skew laws each apply their own constraints once. There is no second rate or skew charge.

- Use an independent fit for the newest point, a fresh fit on every surviving raw bracket, and a running fit over the epoch's admitted prefix. Start a new piece whenever a surviving observation expires. A contradiction invalidates the scenario. A fresh fit cannot erase a previously detected contradiction.
- The complete band must nest inside the recent band and that inside the newest band. In each piece lower and upper endpoints have identical respective slopes across the three estimators. Nesting at the first tick thus proves nesting to the last. Width grows linearly between expirations. Removing evidence cannot shrink it.
- Strict ±M requires width <2M at the exact midpoint. A separate sufficient guard for a midpoint rounded to whole microseconds requires width <2M−1 µs. Use scaled integers and exact fractions through all crossings. Accumulate whole ticks and merge adjoining successful spans, preserving initial and final gaps. The full-retention simultaneous J=25 comparison reproduces B14.12A.
- The [fixed delay analysis](DEADLINE-B14.17A.md) takes one unbroken prefix per receipt, clipping each once. The formula applies when every active observation is validated before its stop. The code flags the range where it is only an upper bound. All reported positive cutoffs were in range. A per-observation varying delay requires replay with those actual marks.

## Adding a slew constraint

Let r(t) be base rate error in ppm with |r| ≤ R=200 and |r(t)−r(u)| ≤ K|t−u| for seconds t,u. The derivative need only exist almost everywhere. Treat any additive phase step separately. For each surviving earlier anchor, intersect host elapsed-time bounds with the SoC increment interval including one count of relative uncertainty. Bound average rate using the TSF increment, one relative bin and one phase difference. Integration of K times time to the endpoint gives a maximum distance from the average to the final rate of K × duration / 2. Widen outward by that amount using the longest admissible duration. Intersect all these intervals and the hard cap. An empty intersection refuses the model.

For starting upper rate r, the maximum integrated excess in µs over t seconds is

~~~text
u = min(t, (R−r)/K)
I(r,t) = r u + K u²/2 + R(t−u)
~~~

The lower excess is −I(−r_low,t). Apply the fastest path from the earliest admissible last event to the top bin edge, and the slowest path from the latest event to the bottom edge. Include J on each side and intersect with the recent band. The joint upper slope bounds either lower slope and the joint lower slope bounds either upper slope. Smooth upper and lower slopes are ordered by construction. The intersection therefore has nondecreasing width within a piece, even if the active rate interval is asymmetric. [slew_limits.py](../clock_observer/slew_limits.py) uses integer picoseconds, micro-ppm and rational cross-products.

A different problem is interpolation between **known** endpoints. Pair the two derivatives at equal distances x from the midpoint. Their difference is at most twice min(Kx,R). Integrating half this difference over one half-gap gives the sharp base departure I(0,T/2). Opposite capped slopes attain it. A 1 s gap with K=800 gives 75 µs, before step and bin charges. Adding conservative allowances of 25 and 0.5 µs yields 100.5 µs. With these same charges K=784 passes and 785 fails. The right endpoint requires future data. This interpolation bound cannot be used for a live answer.

## A converse independent of estimator width

Use [backward realization](../clock_observer/correction_motion.py) through the center of each recorded counter bin. A common shift δ is the minimum width of the forward feasible time bands minus 1 ps. Shorten all upper limits by that shift and backtrack a feasible sequence. Verify both placements, each SoC increment and all TSF increments. For mean rate error m use two linear ramps of duration fraction α=min(1/2,1−|m|/R) joined by a plateau at m/(1−α). The result has the prescribed integral and returns to nominal. Check the attained speed and slope. The bounds are sufficient, without a claim of minimum feasible slew.

At query q truncate each possible history after the latest delivered observation. Set a to the earlier event's age and a−δ to the later one's. Both are positive. With zero rate error at those events, opposite ramps and an optional single positive step in the earlier history give

~~~text
separation = δ + J + I(0,a) + I(0,a−δ)
~~~

A single nonnegative step respects the whole-interval phase allowance. With no step it vanishes. A threshold of **at least** 2M suffices by the triangle inequality for the strict objective. Keep the same observation contents, time brackets and delivery schedule through q. Later observations used to find compatible historical paths never constrain a live estimate or the continuations. The two alternatives can vary from one query to the next. No assumption about a probability of either path is needed.

### The last observed interval can hide a different terminal rate

A review identified one narrow host window, observation 204 of 243 in the loaded hour's second epoch. Its width is 198.3 µs and receipt is 23.7934 ms after H. The next narrowest window across all five sessions is 203.6 µs. The first 203 observations of this epoch admit a 217.399999 µs translation. The first 204 and all 243 together admit 198.299999 µs. No observation is removed. Prefixes preceding that observation use their own wider translation.

For each remaining prefix independently, change only the rate in its final measured interval. The backtracked base rate there is triangular with values (0,b,0) at start, midpoint and end. Add (0,−25,50) ppm in the early path and subtract it in the late path, using linear segments. The average perturbation is (0−50+50)/4=0. Both integrated TSF increments stay exact and the SoC placements are unchanged. Test every knot and both slopes. Starting rate matches the previous interval. Continue at +50 and −50 ppm respectively. The separation at Q, in common units, is

~~~text
δ + 50 × (2a−δ) / 1,000,000
~~~

It increases after Q. This uses **no step** and no increased slew cap. The code accepts only verified triangles for this extension. A single narrow first sample without a preceding interval gets no credit from the perturbation. Controls include a valid history where the conclusion remains open. See the [supplement](TERMINAL-B14.17A.md) for its exploratory status. An independent source with a calibrated time mapping, measured instantaneous rate or another timing constraint could remove these alternatives.

## Fresh evidence budget

For a new independently placed event, take age from the earliest possible placement. In µs require P + 0.5 + J + I(r,t) < M with P the placement half-width and ±r a proven initial frequency limit. Search the last admissible 100 ns tick and subtract the whole delivery budget. Divide by two and round down to tolerate one lost update. For a gap G with known endpoints and positive spacing S, the additional interior count is ceil(G/S)−1. This is a conservative rule through handoff. It does not measure radio capability or assert an optimal strategy.

## Reproduction

Run in `research/utc_quorum` with Python 3.11+, existing dependencies, ordinary user rights and fresh local output names. Historical replay requires the five original station folders in a PowerShell array `$station`, a checked parent repository `$root` and the installed native toolchain in a Windows developer shell. No command here takes new samples.

~~~powershell
python -B -W error -m unittest tests.test_recent_anchors tests.test_slew_limits tests.test_anchor_study -q
python -B -W error -m verification.anchor_study --simulate --output "$env:TEMP\anchor-generated.json"
python -B -W error -m verification.anchor_study --wht $root --station @station --output "$env:TEMP\anchor-history.json"
~~~

Exit 0 denotes generated agreement, 1 an arithmetic disagreement, 2 a refusal and 3 completed unqualified historical replay. Inspect `sessions[].trials` for width support, `smooth` for conditional estimates and the original ramp witness, and `terminal` for the supplemental no-step counterexample. Use `controls.events` for the 432 generated budgets. Inputs are read-only. To roll back, remove only new derived outputs and revert the additive revision. The operational estimator, UTC vote, publication policy and both acquisition holds are unchanged.
