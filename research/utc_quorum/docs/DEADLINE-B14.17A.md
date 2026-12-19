# B14.17A • Validation time before the 500 µs opportunity falls below 99.5%

19 December 2026 · [Common protocol](EXPERIMENT-B14.17.md)

Supplement specified after the first replay. Under simultaneous sampling with J=25, the loaded hour passed at Q with the unexpired estimator and missed at Q+1 ms. Preserve every primary output. Before computing the cutoffs, define the following retrospective sensitivity.

At each receipt the no-delay recent-anchor interval can only widen until the next observation. Between expirations its radius grows. An expiry removes constraints and cannot shrink the interval. Reconstruct the single prefix of supported ticks n_i for each observation and separately for a half-µs rounding guard. Verify this property across every cut. For common nonnegative validation delay d in QPC ticks, truncate that prefix to max(0,n_i−d). This is exact while d is strictly less than every stop−Q, because every preceding observation becomes available before the next receipt. If an observation is missed, removing its influence can only reduce support further. Use the formula only as a ceiling beyond that boundary.

Search the last d for which 200 × credited ticks ≥ 199 × total ticks. Confirm the next tick fails. Do this for the unexpired estimator at 500 µs, all five sessions and the same five models as the primary plan. Leave the cutoff absent if zero already fails. When exact, confirm the 1 ms totals if in range. Report whether the formulas are exact at the passing cutoff, keep validation delay distinct from dispatch and late packet receipt, and do not infer future service deadlines from these recordings.
