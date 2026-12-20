# B14.23B • How much time can delivery use?

[Plan](EXPERIMENT-B14.23.md) · [Schedule sensitivity](PLACEMENT-B14.23B.md) · [Results](FINDINGS-B14.23B.md) · [Implementation](../clock_observer/cutoff23.py) · [Verification](../verification/cutoff23.py)

## Two contracts

Let x be the earlier event and D = x + 5,000,000 the deadline in 100 ns ticks. The original prospective rule incorporates every withdrawal through D. Suppose two histories agree strictly before D, one ends with a withdrawal at D and the other does not. Any early final answer must be the same for both. A label that survives in one can be wrong in the other. Conversely, a positive amount of serial processing after learning all the facts through D cannot finish before D. Computation speed does not supply knowledge of the final tick.

The alternative tested here describes station time at x using evidence through C = D − m. It keeps the same delivery deadline D. Its output must carry the cutoff. A new fact in (C,D] can change the original answer. A hypothetical source commitment through D, an amendment protocol or a later release deadline would require a separately specified contract. No such commitment was observed.

## Count every possible margin

A margin m ranges from 0 to 5,000,000 inclusive. Represent support as half-open rectangles. In each epoch, an observation joins the set of eligible words at Q + 250,001 and leaves at the earlier of L + 30,000,000 and the epoch stop. The final tick before either exclusion belongs to the preceding set. These changes partition C into ranges [u,v). New epoch support cannot start before its first upper host stamp or the end of previous support. Restrict x to that epoch and enforce D < session end for **every** m.

For constant eligibility the signed rate cones depend only on x. Use [the exact integer calculation](../clock_observer/labels21.py) to obtain the disjoint ranges [a,b) on which the intersection has nonnegative width strictly below 999 µs. Count contradictions independently. With L₀ = 5,000,000, set p = u − L₀ and q = v − L₀. At a particular margin a rectangle contributes

~~~text
length([a,b) intersect [p+m,q+m))
= pos(m+q−a) − pos(m+q−b) − pos(m+p−a) + pos(m+p−b)
pos(t) = max(0,t)
~~~

Each term changes the slope once. For a scheduled event x inside [a,b), the contribution is one for integer m in [x−q+1,x−p+1), clipped to the search domain. Sum the changes to the continuous tick count and the event count. Between changes, the first is affine, the second is constant. Intersect each piece with both integer thresholds N − floor(N / 200) and zero contradictory ticks. Join adjacent solutions. This detects disconnected ranges without assuming that moving a cutoff earlier always hurts service. At the same x a later positive can narrow the interval while expiry or revocation can remove support entirely.

## Independent checks

- Compare against direct enumeration for random small rectangles with a fixed seed. Include thresholds at equality, isolated solutions and contradictions. Translate a stream by more than 2⁵³ ticks and require identical aggregates.
- At the three frozen margins and the neighbors of the last qualifying margin, rerun the original [C++ interval kernel](../verification/label22.cpp) using lag L₀ − m. Independently verify the resulting certificates and event stream with [B14.22 Python](../clock_observer/labels22.py). Remove any labels in the additional tail the shorter lag would otherwise admit, including a partial final certificate. Check all resulting tick, gap, contradiction and event totals against the sweep.
- Keep narrower, wider, identical, partially overlapping, disjoint, newly available and lost labels separate. A changed interval between two different cutoffs is not itself evidence of timing error.
- The [placement extension](../clock_observer/placement23.py) works from those checked native intervals. A run contributes whole periods and an extra count on a residue range. Retain the true denominator of each phase. Independently perturbing target positions uses a different model from delaying delivery of a fixed event. Merge adjacent good runs before shrinking their edges and clip possible targets to the session. Check both the folded sums and maximal spacing-constrained miss count against small exhaustive examples.

These are conditional counts over five development recordings. The elapsed time measured in the output worker is separate. There is no independent physical reference or assertion about a production source's completeness.
