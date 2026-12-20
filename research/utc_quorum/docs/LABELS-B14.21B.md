# B14.21B • What can a late report say about an earlier event?

[Protocol](EXPERIMENT-B14.21.md) · [Estimator](../clock_observer/labels21.py) · [Replay](../verification/labels21.py) · [Independent point checks](../tests/test_labels21.py)

The output is a conditional interval for station time at a host tick. A narrow interval can support a label on a buffered event. It gives no permission to act in the past. There is no UTC reference, independent placement measurement or verified correction guarantee in this calculation.

## Clocks and evidence

Use every integer target tick x in the original half-open session. The report tick D = x + lag must precede the session end. Both ticks must fall in the same supported station epoch. Support starts at the high edge of its first original bracket, never before the previous epoch ends. A revocation closes support at its original Q. A gap ends it at the last original submission L plus three seconds. An ordinary timely receipt extends the epoch, while each earlier record still expires independently at its own L plus three seconds.

An available record must have Q + validation delay **strictly less** than D. In the confirmation case substitute the following timely Q in that epoch and then apply the delay. The final anchor has no confirmation. Ordinary arrivals leave older verified records usable until expiry. For a fixed set of available records, the target range follows by translating the issue range back by the lag and clipping it to epoch support. Future values never help or invalidate an earlier issue. The delay model starts at the recorded final required receipt. Zero added validation time is optimistic.

The original input uses each actual TSF word and closed host bracket including the report's extra high tick. For the nominal control only, define a synthetic station clock with unit slope from session start, sampled at each original bracket center and rounded down to whole microseconds. Retain the original bracket or narrow it about that same center to ±10 or ±25 µs. These are coherent generated words. The real capture positions are unknown. Each scenario keeps the original receipt schedule, skips, retention dates, revocations and support starts.

## Bounds at a given target

Assume a continuous base clock with rate error at most r = 200 µs/s. For interpolation also assume this rate is Lipschitz with constant K = 800 µs/s². A separate additive phase term has pairwise displacement at most J µs throughout the relevant interval, including temporary excursions. This term can jump. A bound on a single jump cannot supply the assumed pairwise guarantee.

For an eligible word y and possible capture times [a,b], express times here in seconds. The lower and upper station values in µs are

~~~text
L = y     − J + 10⁶(x−b) − r |x−b|
U = y + 1 + J + 10⁶(x−a) + r |x−a|.
~~~

Both limiting projections increase with signed age. This also covers targets inside the bracket. The single method chooses the narrowest such interval, breaking ties by oldest record. The intersection method takes the largest lower and smallest upper limits over **all** eligible records. The two interpolation methods retain that intersection. They add a chord only when consecutive eligible brackets surely enclose x. Otherwise they return the cone intersection. A negative width is a contradiction, never a successful narrow estimate. None of these tests proves that all latent inputs are jointly realizable.

For true endpoint times a and b around x, let u = x−a, v = b−x and d = u+v. The endpoint chord weights are v/d and u/d. The interpolation error of the continuous base equals uv/d times the difference of the mean rates on the two sides, up to sign. Pair the rates at x−su and x+sv for 0 ≤ s ≤ 1. Their difference has magnitude at most min(Kds, 2r). Integrating over s and dividing by d bounds the error by uv C(d), where

~~~text
ordinary    C(d) = K/2
capped      C(d) = K/2                      when Kd ≤ 2r
                   2r/d − 2r²/(K d²)       otherwise.
~~~

The second expression decreases above the transition at 0.5 s. At an endpoint use the continuous zero-product limit. The convex combination of the two bin errors is in [0,1] µs. The difference between the target phase and that same convex combination of endpoint phases is bounded by J. Each allowance is paid once in the chord.

Let the two capture brackets be [a₀,a₁] and [b₀,b₁], with a₁ ≤ x ≤ b₀. The right weight (x−a)/(b−a) is nonincreasing in each endpoint. Evaluate it at both latest times for its minimum and both earliest times for its maximum. Reverse the choice for a negative word increment. For either endpoint of the resulting chord interval allow curvature up to

~~~text
(x−a₀)(b₁−x) C(b₀−a₁).
~~~

This deliberately combines the maximum product, largest coefficient and most adverse weight independently. The arithmetic is exact for that enclosure. These extrema need not be jointly attainable, so a failed guard alone cannot exclude a better estimator.

## Counting without a sampled grid

The implementation uses 20 MHz half-ticks for placements, 10 MHz integer targets and rational picoseconds for bounds. In half-ticks one slope is 50,000 ± 10 ps per step. With minimum gap h in half-ticks the ordinary coefficient is 1/1,000,000 ps per squared half-tick. The capped coefficient above the transition is (20h − 100,000,000)/h² in the same units.

A guarded ±R µs label requires full width strictly below (2R−1) µs. This reserves 0.5 µs for rounding the midpoint independently of the observation bin. The intersection width is the minimum of all upper-minus-lower differences. Any difference below the threshold suffices provided **no** difference is negative. Each cone difference is a constant plus ten times a sum of two absolute half-tick distances. Its strict sublevel is one interval or empty. On a sure chord span each cone is affine, so every additional difference is concave quadratic or affine.

For a quadratic ax²+bx+c with a negative and the threshold already subtracted, the complementary nonnegative run satisfies (−2ax−b)² ≤ b²−4ac. Integer square root and directed division include a tie in that complementary run even at the vertex. Union the strict runs, subtract contradictions, then clip to each shifted issue slice. The longest miss includes both ends of the session. Each row balances

~~~text
ticks = tail + unsupported + unverified + exposed
exposed = contradiction + too_wide + credited.
~~~

Unsupported includes startup before the first high edge, gaps after expiry or revocation and reports crossing an epoch boundary. Unverified counts supported targets with no eligible verified record at issue. Evaluate 200 × credited ≥ 199 × ticks separately per recording with no contradiction. The sampled lags need not have monotone service because extra waiting consumes retention, crosses resets and loses the tail.

## Reproduce

Run from `research/utc_quorum` with Python 3.11 or later. For historical input use the [B14.20 offline prerequisites](REPLAY-B14.20.md) and local native compiler. Use fresh absolute output filenames outside the source and archive directories.

~~~powershell
python -B -W error -m unittest tests.test_labels21 -q
python -B -W error -m verification.labels21 --simulate --output "$out/label-controls.json"
$inputs = @('--baseline', $b17, '--previous', $b18, '--station') + $fiveDirectories
python -B -W error -m verification.labels21 @inputs --output "$out/labels.json"
~~~

The CLI checks the frozen B14.21 protocol, previous source and input pins, session identities, roster and post-run hashes. It reuses the native historical join. The skip and unassigned counts come from the digest-verified B14.17 roster for those same sessions. Generated controls include a one-tick deadline change. Exit 0 means generated agreement, 1 an arithmetic or roster disagreement, 2 a rejected invocation or build, and 3 completed unqualified historical replay. Preserve failures. Rollback only requires removing disposable outputs and reverting these research additions. No machine setting changes.

In `historical.sessions`, each recording has a `cases` map. The keys `observed`, `nominal`, `p10` and `p25` select the input families above. The default phase bound is 25 µs. The suffixes `_j5`, `_j0`, `_delay` and `_confirm` each change one condition on `p10`, respectively J = 5 µs, J = 0, 25 ms additional validation and one-successor confirmation. Read `methods[method][radius]` for the counts and longest lost run in 100 ns ticks. No actual station words, absolute times or private device identifiers appear in the output.
