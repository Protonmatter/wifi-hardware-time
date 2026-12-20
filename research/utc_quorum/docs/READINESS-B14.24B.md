# B14.24B • A bound on extra positive-validation time

[Plan](EXPERIMENT-B14.24.md) · [Paced results](FINDINGS-B14.24B.md) · [Calculation](../clock_observer/readiness24.py) · [Archive checks](../verification/readiness24.py) · [Reproduction](REPLAY-B14.24.md)

## Which clock and what changes?

Each target x uses host ticks of 100 ns. Freeze the evidence cutoff C = x + 4,800,000 and the delivery deadline D = x + 5,000,000. Reject D at or beyond the original session close. Keep expiration, epoch identity and every withdrawal through C fixed. In particular an unvalidated observation cannot prolong an earlier epoch or cause an earlier withdrawal to be ignored. The original support test evaluates when the first host bracket ends and which epoch is active. Positive selection controls only the interval intersection.

For an observation with represented receipt Q, nominal availability requires Q + 250,000 < C. The sensitivity study lets each positive independently take up to J additional ticks to validate. These delays are nonnegative. The calculation permits the common worst delay on every observation simultaneously. The worker has a separate 20 ms delivery allowance. Those budgets cannot be added to claim that the worker met a deadline.

## Why the all-slowest schedule is tight

Let A be the nominal positive constraints at one target and let G(J) contain the members satisfying Q + 250,000 + J < C. For any admissible pattern of extra delays the selected set S obeys G(J) ⊆ S ⊆ A. The middle set can have holes. Intersecting more closed intervals can only maintain or reduce width. If A has nonempty intersection, every subset with at least one member is also consistent. A guarded answer from G(J) is then sufficient for every such S, including non-prefix selections.

Conversely, all observations taking exactly J gives G(J) at **every** target at once. Thus the lower bound on eligible labels is attained jointly, under these assumptions. This conclusion can fail if the delays have a shared resource constraint that precludes the joint worst case. The bound also requires unchanged support and withdrawals, a fixed projection, identical target times and no authority inferred from a missing input. It does not cover a fitted centre, replacing the intersection by the newest word, extra dispatch delay or an unknown withdrawal.

If the full set contradicts itself, removing a constraint may create an apparent success. The independent audit excludes that position for every delay, counts possible masking and treats any nominal contradiction as a failure of the archive check. A worker cannot use an unavailable observation for this retrospective decision. The generated tests deliberately exercise that distinction.

## Exact computation

1. Partition target time at every eligibility and epoch change using the frozen B14.22 slices and clip at the B14.23 common tail. Keep the original inclusive TSF bin, original host brackets, ±200 ppm and the conditional 25 µs pairwise phase displacement. The integer guard requires nonnegative width strictly below 999,000,000 ps.
2. Within a slice, grow the intersection in Q order. The [B14.21 signed calculation](../clock_observer/labels21.py) returns disjoint spans of target ticks satisfying the width test. Subtract earlier spans and all full-set contradictions. Each newly covered x belongs to its first sufficient prefix, ending at Qₖ.
3. The largest permitted extra time for that x is x + 4,800,000 − 250,000 − Qₖ − 1. The final tick is necessary because equality at C is excluded. On one resulting half-open band [l,r) this limit is x + b for constant b. At cost J the served part is [max(l,J−b),r) if nonempty.
4. Sum those lengths and count 20 Hz grid positions by integer division on the original phase, including every missed position in the denominator. Include the session edges in the maximum gap. Find the first lost tick and event from the smallest tolerances. Determine the last inclusive cost meeting 199/200 for each population by a monotone search. A session that already fails at zero has no such cost.
5. Rebuild the earlier C++ kernel and independently verify its certificates and event results at zero and on both sides of the first losses and each passing boundary. Retain the original 500 ms tail even though the kernel is queried at the earlier cutoff. The checked kernel has no measured output delay in this calculation.

## Fixed-transcript comparison

Separately re-audit the 15 original B14.23 startup, withdrawal and pressure trials and eight interior trials. Rebuild the original worker and require its original image, source, request, reservation and manifest identities. Use the 20 ms trial population only for the changed selection. Warm history uses represented receipt. For paced inputs use the recorded local receipt. Preserve the candidate even if the sink dropped it or it arrived late. Compute signed endpoint changes and unavailable positives at the same cutoff. This cannot predict a different finish time under a new worker. Fresh paired trials measure that question separately.
